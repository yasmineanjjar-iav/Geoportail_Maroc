"""NDVI moyen annuel (Sentinel-2 L2A, Earth Search) sur le Sebou, sur la grille du MNT (30 m).
Version 4 : sauvegarde de reprise robuste sous Windows, scènes de remplacement en cas d'échec."""
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from pystac_client import Client
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window
from shapely.geometry import mapping, shape

# --- Paramètres ---
ANNEE = 2025
NUAGE_MAX = 40                 # % de nuages maximum par scène
PART_ZONE_MIN = 0.01           # une scène doit couvrir au moins 1 % de la zone
NB_CANDIDATES = 3              # scènes essayées pour un même (tuile, mois) en cas d'échec
CLASSES_SCL_VALIDES = [4, 5]   # 4 = végétation, 5 = sol non végétalisé
NB_OBS_MIN = 3                 # nombre minimal d'observations valides par pixel
TAILLE_BLOC = 1000             # lignes traitées à la fois (mettre 500 si la mémoire manque)
ACCEPTER_MANQUANTES = True     # terminer même s'il manque quelques (tuile, mois)
ECHELLE = 0.0001               # facteur de conversion des valeurs en réflectance
SEUIL_DECALAGE = 1000          # utilisé seulement si l'indicateur boa_offset_applied est absent
NODATA = -9999.0

RACINE = Path(__file__).resolve().parents[2]
ZONE = RACINE / "data" / "processed" / "zone_etude" / "zone_test_sebou.gpkg"
MNT = RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif"
OCCUPATION = RACINE / "data" / "processed" / "occupation_sol" / "sebou_worldcover_2021_30m.tif"
DOSSIER = RACINE / "data" / "processed" / "vegetation"
DOSSIER.mkdir(parents=True, exist_ok=True)

# --- Grille cible = grille du MNT ---
with rasterio.open(MNT) as ref:
    crs, transformation = ref.crs, ref.transform
    largeur, hauteur = ref.width, ref.height
zone = gpd.read_file(ZONE).to_crs(crs)
interieur = geometry_mask([mapping(zone.geometry.union_all())], out_shape=(hauteur, largeur),
                          transform=transformation, invert=True)
zone_4326 = zone.to_crs(4326).geometry.union_all()
lon_min, lat_min, lon_max, lat_max = zone_4326.bounds
print(f"Grille cible : {largeur} x {hauteur} pixels")

# --- Recherche des scènes dans le catalogue ---
catalogue = Client.open("https://earth-search.aws.element84.com/v1")
recherche = catalogue.search(
    collections=["sentinel-2-l2a"],
    bbox=[lon_min, lat_min, lon_max, lat_max],
    datetime=f"{ANNEE}-01-01/{ANNEE}-12-31",
    query={"eo:cloud_cover": {"lt": NUAGE_MAX}},
)
candidats = {}
for item in recherche.items():
    part = shape(item.geometry).buffer(0).intersection(zone_4326).area / zone_4326.area
    if part >= PART_ZONE_MIN:
        candidats.setdefault((item.id.split("_")[1], item.datetime.month), []).append(item)
for cle in candidats:
    candidats[cle].sort(key=lambda it: it.properties.get("eo:cloud_cover", 100))
    candidats[cle] = candidats[cle][:NB_CANDIDATES]
cles = sorted(candidats)
tuiles = sorted({cle[0] for cle in cles})
print(f"{len(cles)} couples (tuile, mois) à traiter, tuiles : {', '.join(tuiles)}")


def nom_cle(cle):
    return f"{cle[0]}-{cle[1]:02d}"


def cle_depuis_id(identifiant):
    """Anciennes sauvegardes : identifiant de scène (S2B_29SQT_20250102_0_L2A) -> '29SQT-01'."""
    parties = identifiant.split("_")
    return f"{parties[1]}-{int(parties[2][4:6]):02d}"


def detecter_decalage(item):
    """Décalage de réflectance à retirer (0 ou -0,1).
    Le champ 'offset' du catalogue est faux pour ces scènes : on se fie à 'earthsearch:boa_offset_applied'.
    Si cet indicateur manque, on regarde les valeurs de la bande rouge."""
    with rasterio.open(item.assets["red"].href) as src:
        echantillon = src.read(1, out_shape=(src.height // 20, src.width // 20), resampling=Resampling.nearest)
    valeurs = echantillon[echantillon > 0]
    if valeurs.size == 0:
        raise ValueError("bande rouge vide")
    p1 = float(np.percentile(valeurs, 1))
    if item.properties.get("earthsearch:boa_offset_applied") is True:
        return 0.0, p1
    return (-0.1 if p1 > SEUIL_DECALAGE else 0.0), p1


def lire_scene(item):
    """Calcule le NDVI de la scène par blocs de lignes (rien n'est ajouté aux totaux ici)."""
    decalage, p1 = detecter_decalage(item)
    p = dict(crs=crs, transform=transformation, width=largeur, height=hauteur, src_nodata=0, nodata=0)
    blocs = []
    with rasterio.open(item.assets["scl"].href) as s_scl, \
         rasterio.open(item.assets["red"].href, overview_level=0) as s_red, \
         rasterio.open(item.assets["nir"].href, overview_level=0) as s_nir:
        with WarpedVRT(s_scl, resampling=Resampling.nearest, **p) as v_scl, \
             WarpedVRT(s_red, resampling=Resampling.average, **p) as v_red, \
             WarpedVRT(s_nir, resampling=Resampling.average, **p) as v_nir:
            for debut in range(0, hauteur, TAILLE_BLOC):
                h = min(TAILLE_BLOC, hauteur - debut)
                if not interieur[debut:debut + h].any():
                    continue
                fenetre = Window(0, debut, largeur, h)
                scl = v_scl.read(1, window=fenetre)
                rouge_dn = v_red.read(1, window=fenetre)
                nir_dn = v_nir.read(1, window=fenetre)
                rouge = rouge_dn.astype("float32") * ECHELLE + decalage
                nir = nir_dn.astype("float32") * ECHELLE + decalage
                denominateur = nir + rouge
                ok = np.isin(scl, CLASSES_SCL_VALIDES) & (rouge_dn > 0) & (nir_dn > 0) & (denominateur > 0)
                ndvi = np.zeros_like(denominateur)
                np.divide(nir - rouge, denominateur, out=ndvi, where=ok)
                ok &= (ndvi >= -1) & (ndvi <= 1)
                ndvi = np.where(ok, ndvi, 0)
                blocs.append((debut, h, np.round(ndvi * 10000).astype("int16"), ok))
    return blocs, {"p1": p1, "decalage": decalage}


# --- Totaux (avec reprise éventuelle) ---
def charger_reprise():
    fichiers = sorted(DOSSIER.glob("reprise*.npz"), key=lambda f: f.stat().st_mtime, reverse=True)
    for fichier in fichiers:
        try:
            with np.load(fichier) as s:
                somme_, compte_ = s["somme"], s["compte"]
                ids = [str(i) for i in s["ids"].tolist()]
            faites = {cle_depuis_id(i) if i.count("_") >= 2 else i for i in ids}
            print(f"Reprise depuis {fichier.name} : {len(faites)} scènes déjà traitées")
            return somme_, compte_, faites
        except Exception as erreur:
            print(f"Sauvegarde {fichier.name} illisible ({erreur}), essai de la suivante")
    return None


somme = np.zeros((hauteur, largeur), dtype="float32")
compte = np.zeros((hauteur, largeur), dtype="uint8")
deja_traitees = set()
reprise = charger_reprise()
if reprise is not None:
    somme, compte, deja_traitees = reprise


def sauvegarder_reprise():
    """Sauvegarde sous un nom unique (pas de remplacement de fichier : évite les blocages Windows)."""
    nom = DOSSIER / f"reprise_{len(deja_traitees):03d}.npz"
    for tentative in range(5):
        try:
            np.savez(nom, somme=somme, compte=compte, ids=np.array(sorted(deja_traitees)))
            break
        except OSError as erreur:
            print(f"   sauvegarde impossible ({erreur}), nouvel essai dans 10 s", flush=True)
            time.sleep(10)
    else:
        print("   ATTENTION : sauvegarde de reprise impossible, le calcul continue sans.", flush=True)
        return
    for ancien in DOSSIER.glob("reprise*.npz"):
        if ancien != nom:
            try:
                ancien.unlink()
            except OSError:
                pass


def ajouter(blocs):
    for debut, h, ndvi_int, ok in blocs:
        somme[debut:debut + h] += ndvi_int.astype("float32") / 10000
        compte[debut:debut + h] += ok.astype("uint8")


# --- Traitement ---
options_reseau = {"GDAL_HTTP_MAX_RETRY": "10", "GDAL_HTTP_RETRY_DELAY": "5", "GDAL_HTTP_TIMEOUT": "120",
                  "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR"}
echecs_consecutifs = 0
with rasterio.Env(**options_reseau):
    for i, cle in enumerate(cles, start=1):
        if nom_cle(cle) in deja_traitees:
            continue
        reussi = False
        for item in candidats[cle]:
            print(f"[{i}/{len(cles)}] {item.id} (nuages {item.properties.get('eo:cloud_cover', 0):.0f} %)", flush=True)
            for tentative in range(1, 3):
                try:
                    blocs, info = lire_scene(item)
                    ajouter(blocs)
                    reussi = True
                    break
                except Exception as erreur:
                    print(f"   échec (tentative {tentative}/2) : {erreur}", flush=True)
                    time.sleep(20 * tentative)
            if reussi:
                break
            print("   scène abandonnée, essai avec la scène suivante du même mois", flush=True)
        if reussi:
            deja_traitees.add(nom_cle(cle))
            echecs_consecutifs = 0
            if len(deja_traitees) % 10 == 0:
                sauvegarder_reprise()
        else:
            echecs_consecutifs += 1
            if echecs_consecutifs >= 3:
                sauvegarder_reprise()
                print("\nConnexion perdue : 3 couples (tuile, mois) de suite en échec. Avancement sauvegardé.")
                print("Relance le script quand internet fonctionne : il reprendra ici.")
                raise SystemExit(1)

# --- Manquants ? ---
manquantes = [nom_cle(c) for c in cles if nom_cle(c) not in deja_traitees]
if manquantes and not ACCEPTER_MANQUANTES:
    sauvegarder_reprise()
    print(f"\n{len(manquantes)} couples (tuile, mois) non lus : {', '.join(manquantes)}")
    print("Relance le script pour les réessayer.")
    raise SystemExit(1)
if manquantes:
    print(f"\nATTENTION : {len(manquantes)} couples (tuile, mois) non lus : {', '.join(manquantes)}")
print(f"{len(deja_traitees)} couples (tuile, mois) utilisés sur {len(cles)}")

# --- NDVI moyen et nombre d'observations ---
valide = (compte >= NB_OBS_MIN) & interieur
somme /= np.maximum(compte, 1)
somme[~valide] = NODATA
ndvi_moyen = somme
compte = np.where(interieur, compte, 0).astype("uint8")

profil = dict(driver="GTiff", height=hauteur, width=largeur, count=1, crs=crs,
              transform=transformation, compress="lzw")
fichier_ndvi = DOSSIER / f"sebou_ndvi_moyen_{ANNEE}_30m.tif"
fichier_obs = DOSSIER / f"sebou_ndvi_nb_obs_{ANNEE}_30m.tif"
with rasterio.open(fichier_ndvi, "w", dtype="float32", nodata=NODATA, **profil) as dst:
    dst.write(ndvi_moyen, 1)
with rasterio.open(fichier_obs, "w", dtype="uint8", **profil) as dst:
    dst.write(compte, 1)
print("Fichiers enregistrés :", fichier_ndvi.name, "et", fichier_obs.name)
for fichier in DOSSIER.glob("reprise*.npz"):
    try:
        fichier.unlink()
    except OSError:
        pass

# --- Contrôles ---
print(f"\nPixels de la zone avec un NDVI valide : {100 * valide.sum() / interieur.sum():.1f} %")
v = ndvi_moyen[valide]
print(f"NDVI moyen annuel : min {v.min():.2f}, moyenne {v.mean():.2f}, max {v.max():.2f}")
print(f"Nombre d'observations par pixel : médiane {np.median(compte[valide]):.0f}")
with rasterio.open(OCCUPATION) as src:
    occupation = src.read(1)
print("\nNDVI moyen par classe d'occupation du sol :")
for code, nom in [(10, "Arbres"), (20, "Arbustes"), (30, "Prairies"), (40, "Cultures"), (60, "Sol nu")]:
    masque = valide & (occupation == code)
    if masque.any():
        print(f"  {code:>3} {nom:<10} {ndvi_moyen[masque].mean():.2f}")