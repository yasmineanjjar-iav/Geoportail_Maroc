"""Récupère l'occupation du sol ESA WorldCover 2021 (10 m) sur la zone du Sebou,
alignée sur la grille du MNT (30 m, EPSG:26191)."""
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.errors import RasterioIOError
from rasterio.features import geometry_mask
from rasterio.vrt import WarpedVRT
from shapely.geometry import mapping

# --- Chemins ---
RACINE = Path(__file__).resolve().parents[2]
ZONE = RACINE / "data" / "processed" / "zone_etude" / "zone_test_sebou.gpkg"
MNT = RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif"
DOSSIER_SORTIE = RACINE / "data" / "processed" / "occupation_sol"
DOSSIER_SORTIE.mkdir(parents=True, exist_ok=True)
SORTIE = DOSSIER_SORTIE / "sebou_worldcover_2021_30m.tif"

URL = ("https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
       "ESA_WorldCover_10m_2021_v200_{tuile}_Map.tif")
NODATA = 0
CLASSES = {
    10: "Arbres", 20: "Arbustes", 30: "Prairies", 40: "Cultures", 50: "Zones batties",
    60: "Sol nu / vegetation clairsemee", 70: "Neige et glace", 80: "Eau permanente",
    90: "Zones humides herbacees", 95: "Mangroves", 100: "Mousses et lichens",
}

# --- Grille cible : celle du MNT ---
with rasterio.open(MNT) as ref:
    crs = ref.crs
    transformation = ref.transform
    largeur, hauteur = ref.width, ref.height
print(f"Grille cible : {largeur} x {hauteur} pixels")

zone = gpd.read_file(ZONE).to_crs(crs)
geometrie = [mapping(zone.geometry.union_all())]
lon_min, lat_min, lon_max, lat_max = zone.to_crs(4326).total_bounds

# --- Quelles tuiles de 3 x 3 degrés recouvrent la zone ? ---
def nom_tuile(lat, lon):
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"{ns}{abs(lat):02d}{ew}{abs(lon):03d}"

lats = range(math.floor(lat_min / 3) * 3, math.ceil(lat_max / 3) * 3, 3)
lons = range(math.floor(lon_min / 3) * 3, math.ceil(lon_max / 3) * 3, 3)

# --- Récupération et assemblage ---
options_reseau = {
    "GDAL_HTTP_MAX_RETRY": "5",
    "GDAL_HTTP_RETRY_DELAY": "3",
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
}
resultat = np.zeros((hauteur, largeur), dtype="uint8")
with rasterio.Env(**options_reseau):
    for lat in lats:
        for lon in lons:
            tuile = nom_tuile(lat, lon)
            print("Tuile", tuile, "...", flush=True)
            try:
                with rasterio.open("/vsicurl/" + URL.format(tuile=tuile)) as src:
                    with WarpedVRT(
                        src, crs=crs, transform=transformation, width=largeur, height=hauteur,
                        resampling=Resampling.mode, src_nodata=NODATA, nodata=NODATA,
                    ) as vrt:
                        bloc = vrt.read(1)
            except RasterioIOError:
                print("   tuile absente, ignorée")
                continue
            resultat = np.where(bloc != NODATA, bloc, resultat).astype("uint8")

# --- Masque : on ne garde que l'intérieur du bassin ---
interieur = geometry_mask(geometrie, out_shape=(hauteur, largeur), transform=transformation, invert=True)
resultat = np.where(interieur, resultat, NODATA).astype("uint8")

with rasterio.open(
    SORTIE, "w", driver="GTiff", height=hauteur, width=largeur, count=1,
    dtype="uint8", crs=crs, transform=transformation, nodata=NODATA, compress="lzw",
) as dst:
    dst.write(resultat, 1)
print("Fichier enregistré :", SORTIE.name)

# --- Contrôle : part de chaque classe ---
surface_pixel_km2 = abs(transformation.a * transformation.e) / 1e6
valeurs, comptes = np.unique(resultat[resultat != NODATA], return_counts=True)
total = comptes.sum()
print("\nCode  Classe                              Part      Surface")
for v, c in zip(valeurs, comptes):
    print(f"{int(v):>4}  {CLASSES.get(int(v), '?'):<34} {100 * c / total:5.1f} %  {c * surface_pixel_km2:8.0f} km2")
print(f"Total : {total * surface_pixel_km2:.0f} km2")