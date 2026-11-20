"""Étape 7a : facteur R (Renard et Freimund 1994), indice de Fournier modifié, pluie et température
annuelles, sur la grille du MNT (30 m)."""
import warnings
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.warp import reproject
from scipy.ndimage import distance_transform_edt
from shapely.geometry import mapping

warnings.simplefilter("ignore", RuntimeWarning)

RACINE = Path(__file__).resolve().parents[2]
CLIMAT = RACINE / "data" / "processed" / "climat_worldclim"
ZONE = RACINE / "data" / "processed" / "zone_etude" / "zone_test_sebou.gpkg"
MNT = RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif"
SORTIE = RACINE / "data" / "processed" / "erosion" / "facteurs"
SORTIE.mkdir(parents=True, exist_ok=True)
NODATA = -9999.0

# --- Grille cible = grille du MNT ---
with rasterio.open(MNT) as ref:
    crs, transformation = ref.crs, ref.transform
    largeur, hauteur = ref.width, ref.height
zone = gpd.read_file(ZONE).to_crs(crs)
interieur = geometry_mask([mapping(zone.geometry.union_all())], out_shape=(hauteur, largeur),
                          transform=transformation, invert=True)


def lire_douze_mois(variable):
    fichiers = sorted(CLIMAT.glob(f"sebou_wc2.1_30s_{variable}_*.tif"))
    if len(fichiers) != 12:
        raise SystemExit(f"{len(fichiers)} fichiers '{variable}' trouvés dans {CLIMAT} (12 attendus)")
    mois = []
    for fichier in fichiers:
        with rasterio.open(fichier) as src:
            a = src.read(1).astype("float64")
            crs_src, transform_src = src.crs, src.transform
        a[a < -9000] = np.nan
        mois.append(a)
    return np.stack(mois), crs_src, transform_src


prec, crs_src, transform_src = lire_douze_mois("prec")
tavg, _, _ = lire_douze_mois("tavg")

# --- Calculs à la résolution native de WorldClim (environ 1 km) ---
P = prec.sum(axis=0)                       # pluie annuelle (mm)
MFI = (prec ** 2).sum(axis=0) / P          # indice de Fournier modifié (mm)
T = tavg.mean(axis=0)                      # température moyenne annuelle (°C)
R = np.where(P < 850, 0.0483 * P ** 1.61, 587.8 - 1.219 * P + 0.004105 * P ** 2)
R = np.where(np.isfinite(P), R, np.nan)    # MJ mm ha-1 h-1 an-1


def remplir_proche(a):
    """Remplace les pixels sans valeur par celle du plus proche voisin valide."""
    manque = ~np.isfinite(a)
    if not manque.any():
        return a
    indices = distance_transform_edt(manque, return_distances=False, return_indices=True)
    return a[tuple(indices)]


def vers_grille_mnt(a):
    """Ramène un raster WorldClim sur la grille du MNT (bilinéaire, plus proche voisin en secours)."""
    a = remplir_proche(a).astype("float32")
    resultat = np.full((hauteur, largeur), np.nan, dtype="float32")
    reproject(a, resultat, src_transform=transform_src, src_crs=crs_src, dst_transform=transformation,
              dst_crs=crs, resampling=Resampling.bilinear, dst_nodata=np.nan)
    manque = ~np.isfinite(resultat)
    if manque.any():
        secours = np.full((hauteur, largeur), np.nan, dtype="float32")
        reproject(a, secours, src_transform=transform_src, src_crs=crs_src, dst_transform=transformation,
                  dst_crs=crs, resampling=Resampling.nearest, dst_nodata=np.nan)
        resultat[manque] = secours[manque]
        del secours
    resultat[~interieur] = NODATA
    resultat[~np.isfinite(resultat)] = NODATA
    return resultat


def ecrire(nom, tableau):
    profil = dict(driver="GTiff", height=hauteur, width=largeur, count=1, dtype="float32", crs=crs,
                  transform=transformation, nodata=NODATA, compress="lzw")
    with rasterio.open(SORTIE / nom, "w", **profil) as dst:
        dst.write(tableau, 1)
    valeurs = tableau[interieur & (tableau != NODATA)]
    print(f"{nom:<32} min {valeurs.min():8.2f}   moyenne {valeurs.mean():8.2f}   max {valeurs.max():8.2f}")
    return tableau


print("Fichier                          statistiques sur le bassin")
p30 = ecrire("precip_annuelle_mm_30m.tif", vers_grille_mnt(P))
ecrire("temperature_moyenne_c_30m.tif", vers_grille_mnt(T))
mfi30 = ecrire("mfi_30m.tif", vers_grille_mnt(MFI))
ecrire("facteur_R_30m.tif", vers_grille_mnt(R))

# --- Classes d'agressivité des pluies selon l'indice de Fournier modifié ---
valeurs = mfi30[interieur & (mfi30 != NODATA)]
classes = [("très faible (< 60)", valeurs < 60), ("faible (60 à 90)", (valeurs >= 60) & (valeurs < 90)),
           ("modérée (90 à 120)", (valeurs >= 90) & (valeurs < 120)),
           ("forte (120 à 160)", (valeurs >= 120) & (valeurs < 160)), ("très forte (>= 160)", valeurs >= 160)]
print("\nAgressivité des pluies (indice de Fournier modifié) :")
for nom, masque in classes:
    print(f"  {nom:<22} {100 * masque.sum() / valeurs.size:5.1f} % du bassin")