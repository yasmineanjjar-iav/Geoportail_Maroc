"""Récupère les cartes SoilGrids 2.0 (sable, limon, argile, carbone organique) sur la zone test du Sebou."""
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from shapely.geometry import mapping

# --- Paramètres ---
RACINE = Path(__file__).resolve().parents[2]
ZONE = RACINE / "data" / "processed" / "zone_etude" / "zone_test_sebou.gpkg"
SORTIE = RACINE / "data" / "processed" / "sol_soilgrids"
SORTIE.mkdir(parents=True, exist_ok=True)

URL_BASE = "https://files.isric.org/soilgrids/latest/data"
VARIABLES = ["sand", "silt", "clay", "soc"]
PROFONDEURS = ["0-5cm", "5-15cm", "15-30cm"]
CRS = "EPSG:26191"
PIXEL = 250          # mètres (résolution native de SoilGrids)
NODATA = -32768

# --- Grille de sortie : l'étendue de la zone, alignée sur des pixels de 250 m ---
zone = gpd.read_file(ZONE).to_crs(CRS)
xmin, ymin, xmax, ymax = zone.total_bounds
xmin = np.floor(xmin / PIXEL) * PIXEL
ymin = np.floor(ymin / PIXEL) * PIXEL
xmax = np.ceil(xmax / PIXEL) * PIXEL
ymax = np.ceil(ymax / PIXEL) * PIXEL
largeur = int((xmax - xmin) / PIXEL)
hauteur = int((ymax - ymin) / PIXEL)
transformation = from_origin(xmin, ymax, PIXEL, PIXEL)
geometrie = [mapping(zone.geometry.union_all())]
interieur = geometry_mask(geometrie, out_shape=(hauteur, largeur), transform=transformation, invert=True)
print(f"Grille de sortie : {largeur} x {hauteur} pixels de {PIXEL} m")

# --- Téléchargement et reprojection de chaque couche ---
options_reseau = {
    "GDAL_HTTP_MAX_RETRY": "5",
    "GDAL_HTTP_RETRY_DELAY": "3",
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
}
with rasterio.Env(**options_reseau):
    for variable in VARIABLES:
        for profondeur in PROFONDEURS:
            adresse = f"/vsicurl/{URL_BASE}/{variable}/{variable}_{profondeur}_mean.vrt"
            fichier = SORTIE / f"sebou_{variable}_{profondeur}.tif"
            print("Récupération :", fichier.name, "...", flush=True)
            with rasterio.open(adresse) as src:
                with WarpedVRT(
                    src,
                    crs=CRS,
                    transform=transformation,
                    width=largeur,
                    height=hauteur,
                    resampling=Resampling.bilinear,
                    src_nodata=NODATA,
                    nodata=NODATA,
                ) as vrt:
                    donnees = vrt.read(1)
            donnees = np.where(interieur, donnees, NODATA).astype("int16")
            with rasterio.open(
                fichier, "w", driver="GTiff", height=hauteur, width=largeur, count=1,
                dtype="int16", crs=CRS, transform=transformation, nodata=NODATA, compress="lzw",
            ) as dst:
                dst.write(donnees, 1)
            valides = donnees[donnees != NODATA]
            print(f"   min {valides.min()}, moyenne {valides.mean():.0f}, max {valides.max()}")

print("Terminé.")