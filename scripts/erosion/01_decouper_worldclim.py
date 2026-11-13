"""Découpe les rasters WorldClim (précipitations et température) sur la zone test du Sebou."""
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.mask import mask
from shapely.geometry import mapping

# --- Chemins (relatifs à la racine du projet) ---
RACINE = Path(__file__).resolve().parents[2]
ZONE = RACINE / "data" / "processed" / "zone_etude" / "zone_test_sebou.gpkg"
ENTREES = {
    "prec": RACINE / "data" / "raw" / "climat" / "worldclim" / "prec",
    "tavg": RACINE / "data" / "raw" / "climat" / "worldclim" / "tavg",
}
SORTIE = RACINE / "data" / "processed" / "climat_worldclim"
SORTIE.mkdir(parents=True, exist_ok=True)
NODATA = -9999

# --- La zone est en EPSG:26191 : on la passe en EPSG:4326 comme les rasters WorldClim ---
zone = gpd.read_file(ZONE).to_crs(4326)
geometrie = [mapping(zone.geometry.union_all())]

# --- Découpage des 12 mois pour chaque variable ---
for variable, dossier in ENTREES.items():
    fichiers = sorted(dossier.glob("*.tif"))
    if len(fichiers) != 12:
        print(f"ATTENTION : {len(fichiers)} fichiers trouvés dans {dossier} (12 attendus)")
    for fichier in fichiers:
        with rasterio.open(fichier) as src:
            donnees, transformation = mask(src, geometrie, crop=True, nodata=NODATA)
            meta = src.meta.copy()
        meta.update(
            height=donnees.shape[1],
            width=donnees.shape[2],
            transform=transformation,
            nodata=NODATA,
            compress="lzw",
        )
        chemin_sortie = SORTIE / f"sebou_{fichier.name}"
        with rasterio.open(chemin_sortie, "w", **meta) as dst:
            dst.write(donnees)
        print("OK :", chemin_sortie.name)

# --- Contrôle rapide : cumul annuel de pluie et température moyenne annuelle ---
def lire_mois(prefixe):
    tableaux = []
    for chemin in sorted(SORTIE.glob(f"sebou_*_{prefixe}_*.tif")):
        with rasterio.open(chemin) as src:
            tableaux.append(src.read(1).astype("float64"))
    pile = np.stack(tableaux)
    pile[pile == NODATA] = np.nan
    return pile

pluie_annuelle = np.nansum(lire_mois("prec"), axis=0)
pluie_annuelle[pluie_annuelle == 0] = np.nan
temperature = np.nanmean(lire_mois("tavg"), axis=0)
print(f"Pluie annuelle (mm) : min {np.nanmin(pluie_annuelle):.0f}, moyenne {np.nanmean(pluie_annuelle):.0f}, max {np.nanmax(pluie_annuelle):.0f}")
print(f"Température moyenne annuelle (°C) : min {np.nanmin(temperature):.1f}, moyenne {np.nanmean(temperature):.1f}, max {np.nanmax(temperature):.1f}")