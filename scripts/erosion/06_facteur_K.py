"""Étape 7b : facteur K (érodibilité du sol, équation de Williams 1995) sur la grille du MNT (30 m)."""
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
SOL = RACINE / "data" / "processed" / "sol_soilgrids"
ZONE = RACINE / "data" / "processed" / "zone_etude" / "zone_test_sebou.gpkg"
MNT = RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif"
SORTIE = RACINE / "data" / "processed" / "erosion" / "facteurs"
SORTIE.mkdir(parents=True, exist_ok=True)
NODATA = -9999.0
POIDS = {"0-5cm": 5, "5-15cm": 10, "15-30cm": 15}   # épaisseurs des couches (cm)

# --- Grille cible = grille du MNT ---
with rasterio.open(MNT) as ref:
    crs, transformation = ref.crs, ref.transform
    largeur, hauteur = ref.width, ref.height
zone = gpd.read_file(ZONE).to_crs(crs)
geometrie = [mapping(zone.geometry.union_all())]
interieur = geometry_mask(geometrie, out_shape=(hauteur, largeur), transform=transformation, invert=True)


def moyenne_ponderee(variable):
    """Moyenne 0-30 cm d'une variable SoilGrids, pondérée par l'épaisseur des couches."""
    total = 0.0
    for profondeur, poids in POIDS.items():
        with rasterio.open(SOL / f"sebou_{variable}_{profondeur}.tif") as src:
            a = src.read(1).astype("float64")
            nodata, crs_src, transform_src = src.nodata, src.crs, src.transform
        a[a == nodata] = np.nan
        total = total + a * poids
    return total / sum(POIDS.values()), crs_src, transform_src


sable, crs_src, transform_src = moyenne_ponderee("sand")
limon, _, _ = moyenne_ponderee("silt")
argile, _, _ = moyenne_ponderee("clay")
carbone, _, _ = moyenne_ponderee("soc")
sable, limon, argile = sable / 10, limon / 10, argile / 10      # g/kg -> %
carbone = carbone / 100                                         # dg/kg -> %

# --- Équation de Williams (1995) ---
f_sable = 0.2 + 0.3 * np.exp(-0.256 * sable * (1 - limon / 100))
f_argile_limon = (limon / (argile + limon)) ** 0.3
f_carbone = 1 - 0.25 * carbone / (carbone + np.exp(3.72 - 2.95 * carbone))
f_sable_eleve = 1 - 0.7 * (1 - sable / 100) / ((1 - sable / 100) + np.exp(-5.51 + 22.9 * (1 - sable / 100)))
K = 0.1317 * f_sable * f_argile_limon * f_carbone * f_sable_eleve    # t ha h ha-1 MJ-1 mm-1

# --- Contrôles à 250 m ---
zone_grossiere = geometry_mask(geometrie, out_shape=K.shape, transform=transform_src, invert=True)
manquants = zone_grossiere & ~np.isfinite(K)
somme_textures = (sable + limon + argile)[zone_grossiere & np.isfinite(K)]
print(f"Somme sable + limon + argile : moyenne {somme_textures.mean():.1f} % (doit être proche de 100)")
print(f"Pixels du bassin sans valeur de sol, comblés par le plus proche voisin : "
      f"{100 * manquants.sum() / zone_grossiere.sum():.1f} %")


def remplir_proche(a):
    manque = ~np.isfinite(a)
    if not manque.any():
        return a
    indices = distance_transform_edt(manque, return_distances=False, return_indices=True)
    return a[tuple(indices)]


# --- Mise sur la grille du MNT ---
K = remplir_proche(K).astype("float32")
K30 = np.full((hauteur, largeur), np.nan, dtype="float32")
reproject(K, K30, src_transform=transform_src, src_crs=crs_src, dst_transform=transformation,
          dst_crs=crs, resampling=Resampling.bilinear, dst_nodata=np.nan)
manque = ~np.isfinite(K30)
if manque.any():
    secours = np.full((hauteur, largeur), np.nan, dtype="float32")
    reproject(K, secours, src_transform=transform_src, src_crs=crs_src, dst_transform=transformation,
              dst_crs=crs, resampling=Resampling.nearest, dst_nodata=np.nan)
    K30[manque] = secours[manque]
    del secours
K30[~interieur] = NODATA
K30[~np.isfinite(K30)] = NODATA

profil = dict(driver="GTiff", height=hauteur, width=largeur, count=1, dtype="float32", crs=crs,
              transform=transformation, nodata=NODATA, compress="lzw")
with rasterio.open(SORTIE / "facteur_K_30m.tif", "w", **profil) as dst:
    dst.write(K30, 1)

valeurs = K30[interieur & (K30 != NODATA)]
print(f"\nfacteur_K_30m.tif : min {valeurs.min():.4f}, moyenne {valeurs.mean():.4f}, max {valeurs.max():.4f}")