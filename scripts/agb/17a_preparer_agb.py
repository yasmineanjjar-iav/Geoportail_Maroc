"""Étape 17a : prépare l'AGB de référence (ESA CCI Biomass, 100 m) et la pente sur la grille du MNT (30 m)."""
import re
import warnings
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window

warnings.simplefilter("ignore", RuntimeWarning)

RACINE = Path(__file__).resolve().parents[2]
RAW = RACINE / "data" / "raw" / "agb"
MNT = RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif"
OCC = RACINE / "data" / "processed" / "occupation_sol" / "sebou_worldcover_2021_30m.tif"
SORTIE = RACINE / "data" / "processed" / "agb"
SORTIE.mkdir(parents=True, exist_ok=True)
NODATA = -9999.0
TAILLE_BLOC = 1000
SURFACE_HA = 0.09
CLASSES = {10: "Arbres", 20: "Arbustes", 30: "Prairies", 40: "Cultures", 60: "Sol nu"}

# --- Fichiers CCI téléchargés ---
fichiers = sorted(RAW.rglob("*.tif"))
if not fichiers:
    raise SystemExit(f"Aucun fichier .tif dans {RAW} : télécharge la tuile N40W010 d'ESA CCI Biomass (voir les consignes).")
fichiers_sd = [f for f in fichiers if re.search(r"SD|STANDARD", f.name.upper())]
fichiers_agb = [f for f in fichiers if f not in fichiers_sd]
if not fichiers_agb:
    raise SystemExit("Seuls des fichiers d'incertitude (SD) sont présents : il manque le fichier d'AGB.")


def annee(f):
    m = re.search(r"(?<!\d)(20\d\d)(?!\d)", f.name)
    return int(m.group(1)) if m else 0


agb_source = sorted(fichiers_agb, key=lambda f: (annee(f), f.name))[-1]
sd_source = next((f for f in fichiers_sd if annee(f) == annee(agb_source)), fichiers_sd[0] if fichiers_sd else None)
print(f"AGB de référence : {agb_source.name}")
print(f"Incertitude      : {sd_source.name if sd_source else 'aucune'}")

with rasterio.open(MNT) as ref:
    crs, transformation = ref.crs, ref.transform
    largeur, hauteur = ref.width, ref.height
    pas = abs(ref.transform.a)
    nd_dem = ref.nodata
profil = dict(driver="GTiff", height=hauteur, width=largeur, count=1, dtype="float32", crs=crs,
              transform=transformation, nodata=NODATA, compress="lzw")


def reechantillonner(source, sortie):
    with rasterio.open(source) as src:
        nd = src.nodata if src.nodata not in (None, 0) else None
        with WarpedVRT(src, crs=crs, transform=transformation, width=largeur, height=hauteur,
                       resampling=Resampling.bilinear, src_nodata=nd, nodata=NODATA) as vrt:
            with rasterio.open(sortie, "w", **profil) as dst:
                for debut in range(0, hauteur, TAILLE_BLOC):
                    h = min(TAILLE_BLOC, hauteur - debut)
                    a = vrt.read(1, window=Window(0, debut, largeur, h)).astype("float32")
                    a[~np.isfinite(a)] = NODATA
                    a[(a < 0) & (a != NODATA)] = 0.0
                    dst.write(a, 1, window=Window(0, debut, largeur, h))


print("\nRéférence CCI ramenée à 30 m...", flush=True)
agb_f = SORTIE / "agb_cci_30m.tif"
reechantillonner(agb_source, agb_f)
sd_f = None
if sd_source is not None:
    sd_f = SORTIE / "agb_cci_sd_30m.tif"
    reechantillonner(sd_source, sd_f)

# --- Pente (méthode de Horn), en % ---
print("Calcul de la pente...", flush=True)
pente_f = SORTIE / "pente_pct_30m.tif"
with rasterio.open(MNT) as dem, rasterio.open(pente_f, "w", **profil) as dst:
    for debut in range(0, hauteur, TAILLE_BLOC):
        h = min(TAILLE_BLOC, hauteur - debut)
        haut, bas = max(debut - 1, 0), min(debut + h + 1, hauteur)
        z = dem.read(1, window=Window(0, haut, largeur, bas - haut)).astype("float64")
        valide = np.isfinite(z)
        if nd_dem is not None:
            valide &= z != nd_dem
        z[~valide] = np.nan
        zp = np.pad(z, 1, mode="edge")
        z1, z2, z3 = zp[:-2, :-2], zp[:-2, 1:-1], zp[:-2, 2:]
        z4, z6 = zp[1:-1, :-2], zp[1:-1, 2:]
        z7, z8, z9 = zp[2:, :-2], zp[2:, 1:-1], zp[2:, 2:]
        dzdx = ((z3 + 2 * z6 + z9) - (z1 + 2 * z4 + z7)) / (8 * pas)
        dzdy = ((z7 + 2 * z8 + z9) - (z1 + 2 * z2 + z3)) / (8 * pas)
        decal = debut - haut
        pente = (np.hypot(dzdx, dzdy) * 100.0)[decal:decal + h]
        pente[~np.isfinite(pente) | ~valide[decal:decal + h]] = NODATA
        dst.write(pente.astype("float32"), 1, window=Window(0, debut, largeur, h))

# --- Tableau de référence par classe d'occupation du sol ---
somme, somme_sd = np.zeros(256), np.zeros(256)
compte, compte_valide, sup10 = np.zeros(256), np.zeros(256), np.zeros(256)
with rasterio.open(agb_f) as a_src, rasterio.open(OCC) as o_src:
    sd_src = rasterio.open(sd_f) if sd_f else None
    for debut in range(0, hauteur, TAILLE_BLOC):
        h = min(TAILLE_BLOC, hauteur - debut)
        fen = Window(0, debut, largeur, h)
        a = a_src.read(1, window=fen).astype("float64")
        occ = o_src.read(1, window=fen)
        sd = sd_src.read(1, window=fen).astype("float64") if sd_src else None
        valide = a != NODATA
        compte += np.bincount(occ.ravel(), minlength=256)
        compte_valide += np.bincount(occ[valide], minlength=256)
        somme += np.bincount(occ[valide], weights=a[valide], minlength=256)
        sup10 += np.bincount(occ[valide & (a > 10)], minlength=256)
        if sd is not None:
            vs = valide & (sd != NODATA)
            somme_sd += np.bincount(occ[vs], weights=sd[vs], minlength=256)
    if sd_src:
        sd_src.close()

print("\nAGB de référence (ESA CCI) par occupation du sol :")
print(f"{'Classe':<10}{'Surface km2':>13}{'AGB valide':>12}{'AGB moyenne':>14}{'Part > 10 t/ha':>16}{'Incert. moy.':>14}{'Total Mt':>10}")
for code, nom in CLASSES.items():
    if compte_valide[code] == 0:
        continue
    print(f"{nom:<10}{compte[code] * SURFACE_HA / 100:>13.0f}{100 * compte_valide[code] / compte[code]:>11.0f} %"
          f"{somme[code] / compte_valide[code]:>12.1f} t/ha{100 * sup10[code] / compte_valide[code]:>14.0f} %"
          f"{somme_sd[code] / compte_valide[code] if sd_f else float('nan'):>12.1f} t/ha{somme[code] * SURFACE_HA / 1e6:>10.1f}")
print(f"\nFichiers écrits dans {SORTIE} : agb_cci_30m.tif, agb_cci_sd_30m.tif, pente_pct_30m.tif")