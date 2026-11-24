"""Étape 17 (variante) : télécharge l'AGB ESA CCI Biomass v6.0 (100 m) et son incertitude depuis Google Earth Engine,
sur le rectangle englobant le Sebou, au format GeoTIFF (entiers, t/ha)."""
import io
import zipfile
from pathlib import Path

import ee
import numpy as np
import rasterio
import requests

ANNEE = 2022
OUEST, SUD, EST, NORD = -7.0, 32.8, -3.5, 35.3
RAW = Path(__file__).resolve().parents[2] / "data" / "raw" / "agb"
RAW.mkdir(parents=True, exist_ok=True)

projet = input("Identifiant de ton projet Earth Engine / Google Cloud (par exemple ee-prenom) : ").strip()
try:
    ee.Initialize(project=projet)
except Exception as erreur:
    raise SystemExit(f"Initialisation d'Earth Engine impossible : {erreur}\n"
                     "Vérifie l'identifiant du projet et refais python -c \"import ee; ee.Authenticate()\".")

region = ee.Geometry.Rectangle([OUEST, SUD, EST, NORD])
image = ee.Image(f"ESA/CCI/Above_Ground_Biomass/V6_0/{ANNEE}")
print(f"Image : ESA/CCI/Above_Ground_Biomass/V6_0/{ANNEE}, bandes {image.bandNames().getInfo()}", flush=True)

for bande, nom in (("agb", f"ESACCI_AGB_v6_{ANNEE}_sebou.tif"), ("agb_sd", f"ESACCI_AGB_SD_v6_{ANNEE}_sebou.tif")):
    print(f"Téléchargement de {nom}...", flush=True)
    url = image.select(bande).toInt16().getDownloadURL(
        {"region": region, "scale": 100, "crs": "EPSG:4326", "format": "GEO_TIFF"})
    reponse = requests.get(url, timeout=900)
    reponse.raise_for_status()
    contenu = reponse.content
    if contenu[:2] == b"PK":                     # archive zip : on en extrait le GeoTIFF
        with zipfile.ZipFile(io.BytesIO(contenu)) as z:
            contenu = z.read(next(n for n in z.namelist() if n.lower().endswith(".tif")))
    chemin = RAW / nom
    chemin.write_bytes(contenu)
    with rasterio.open(chemin) as src:
        a = src.read(1).astype("float64")
        valeurs = a[a > 0]
        print(f"   {chemin.stat().st_size / 1e6:.1f} Mo, {src.width} x {src.height} pixels, {src.crs}, "
              f"{100 * valeurs.size / a.size:.0f} % de pixels > 0, moyenne {valeurs.mean():.1f}, maximum {a.max():.0f} t/ha")
print(f"\nFichiers enregistrés dans {RAW}")