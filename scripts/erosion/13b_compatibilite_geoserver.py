"""Étape 14.1 : réécrit les GeoTIFF de geoserver_pret avec une compression compatible avec le GeoServer 2.8
(Deflate sans prédicteur, tuiles de 256 pixels, pyramides internes)."""
import os
import time
from pathlib import Path

import rasterio
from rasterio.enums import Resampling

DOSSIER = Path(__file__).resolve().parents[2] / "data" / "processed" / "geoserver_pret" / "raster"
fichiers = sorted(DOSSIER.glob("*.tif"))
if not fichiers:
    raise SystemExit(f"Aucun GeoTIFF dans {DOSSIER}")

for chemin in fichiers:
    taille_avant = chemin.stat().st_size / 1e6
    with rasterio.open(chemin) as src:
        profil = src.profile.copy()
        donnees = src.read(1)
        classes = src.dtypes[0] == "uint8"
    profil.update(driver="GTiff", tiled=True, blockxsize=256, blockysize=256, compress="deflate",
                  predictor=1, zlevel=6)
    temporaire = chemin.with_name(chemin.stem + "_tmp.tif")
    with rasterio.open(temporaire, "w", **profil) as dst:
        dst.write(donnees, 1)
    del donnees
    with rasterio.Env(COMPRESS_OVERVIEW="DEFLATE", PREDICTOR_OVERVIEW="1"):
        with rasterio.open(temporaire, "r+") as dst:
            dst.build_overviews([2, 4, 8, 16, 32], Resampling.nearest if classes else Resampling.average)
    for tentative in range(6):          # l'antivirus peut verrouiller brièvement le fichier
        try:
            os.replace(temporaire, chemin)
            break
        except PermissionError:
            time.sleep(5)
    else:
        raise SystemExit(f"Impossible de remplacer {chemin.name} (fichier verrouillé).")
    print(f"{chemin.name:<40}{taille_avant:7.0f} Mo -> {chemin.stat().st_size / 1e6:7.0f} Mo", flush=True)
print("Terminé.")