"""Étape 13 : prépare les couches d'érosion pour GeoServer.
- rasters en EPSG:4326 (GeoTIFF tuilés, compressés, avec pyramides)
- couche vectorielle des sous-bassins (GeoPackage et Shapefile) avec rangs et indice de consensus."""
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import reproject, transform_bounds

RACINE = Path(__file__).resolve().parents[2]
FACT = RACINE / "data" / "processed" / "erosion" / "facteurs"
RUSLE = RACINE / "data" / "processed" / "erosion" / "rusle"
GAV = RACINE / "data" / "processed" / "erosion" / "gavrilovic"
MUSLE = RACINE / "data" / "processed" / "erosion" / "musle"
VEG = RACINE / "data" / "processed" / "vegetation"
OCC = RACINE / "data" / "processed" / "occupation_sol" / "sebou_worldcover_2021_30m.tif"
MNT = RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif"
SORTIE = RACINE / "data" / "processed" / "geoserver_pret"
SORTIE_R = SORTIE / "raster"
SORTIE_V = SORTIE / "vecteur"
TABLEAUX = RACINE / "docs" / "rapport" / "tableaux"
for dossier in (SORTIE_R, SORTIE_V, TABLEAUX):
    dossier.mkdir(parents=True, exist_ok=True)

PIXEL_DEG = 0.0003          # environ 33 m (nord-sud) et 28 m (est-ouest) à cette latitude
INCLURE_FACTEURS = True     # False : seulement les 4 cartes d'érosion (plus rapide)
NODATA = -9999.0
BORNES = [5, 10, 20, 50]

# (nom de la couche, fichier source, type, unité, description)
COUCHES = [
    ("erosion_rusle_t_ha_an", RUSLE / "erosion_rusle_C_table_central_30m.tif", "continu", "t/ha/an",
     "Perte de sol RUSLE (facteur C par table, variante centrale)"),
    ("erosion_rusle_classes", RUSLE / "erosion_rusle_C_table_central_classes_30m.tif", "classes",
     "classes 1 à 5 (<5, 5-10, 10-20, 20-50, >50 t/ha/an)", "Classes d'érosion RUSLE (variante centrale)"),
    ("erosion_gavrilovic_m3_km2_an", GAV / "gavrilovic_W_central_m3_km2_an_30m.tif", "continu", "m3/km2/an",
     "Production de sédiments par la méthode de Gavrilović (EPM, variante centrale)"),
    ("erosion_gavrilovic_classes", GAV / "gavrilovic_W_central_classes_30m.tif", "classes",
     "classes 1 à 6 (<=50, 50-500, 500-1500, 1500-5000, 5000-20000, >20000 m3/km2/an)",
     "Classes d'érosion de Gavrilović (variante centrale)"),
]
if INCLURE_FACTEURS:
    COUCHES += [
        ("facteur_R", FACT / "facteur_R_30m.tif", "continu", "MJ mm ha-1 h-1 an-1", "Facteur R, érosivité des pluies"),
        ("facteur_K", FACT / "facteur_K_30m.tif", "continu", "t ha h ha-1 MJ-1 mm-1", "Facteur K, érodibilité du sol"),
        ("facteur_LS", FACT / "facteur_LS_30m.tif", "continu", "sans unité", "Facteur LS, longueur et inclinaison de pente"),
        ("facteur_C_ndvi", FACT / "facteur_C_30m.tif", "continu", "sans unité (0 à 1)", "Facteur C déduit du NDVI"),
        ("ndvi_moyen_2025", VEG / "sebou_ndvi_moyen_2025_30m.tif", "continu", "sans unité", "NDVI moyen annuel 2025 (Sentinel-2)"),
        ("occupation_sol_2021", OCC, "classes", "codes ESA WorldCover (10, 20, 30, 40, 50, 60, 80, 90)",
         "Occupation du sol ESA WorldCover 2021"),
        ("mnt_altitude_m", MNT, "continu", "m", "Altitude (MNT Copernicus GLO-30)"),
    ]

# --- Grille de sortie en EPSG:4326 ---
with rasterio.open(MNT) as ref:
    ouest, sud, est, nord = transform_bounds(ref.crs, "EPSG:4326", *ref.bounds)
ouest = math.floor(ouest / PIXEL_DEG) * PIXEL_DEG
nord = math.ceil(nord / PIXEL_DEG) * PIXEL_DEG
largeur = math.ceil((est - ouest) / PIXEL_DEG)
hauteur = math.ceil((nord - sud) / PIXEL_DEG)
transformation = from_origin(ouest, nord, PIXEL_DEG, PIXEL_DEG)
print(f"Grille EPSG:4326 : {largeur} x {hauteur} pixels de {PIXEL_DEG} degré\n", flush=True)

# --- Conversion des rasters ---
lignes = []
for nom, source, type_, unite, description in COUCHES:
    if not source.exists():
        print(f"{nom} : fichier source absent, ignoré ({source.name})")
        continue
    with rasterio.open(source) as src:
        dtype = src.dtypes[0]
        nodata = src.nodata if src.nodata is not None else (0 if type_ == "classes" else NODATA)
        cible = np.full((hauteur, largeur), nodata, dtype=dtype)
        reproject(rasterio.band(src, 1), cible, src_transform=src.transform, src_crs=src.crs, src_nodata=src.nodata,
                  dst_transform=transformation, dst_crs="EPSG:4326", dst_nodata=nodata,
                  resampling=Resampling.nearest if type_ == "classes" else Resampling.bilinear)
    chemin = SORTIE_R / f"{nom}.tif"
    options = dict(driver="GTiff", height=hauteur, width=largeur, count=1, dtype=dtype, crs="EPSG:4326",
                   transform=transformation, nodata=nodata, tiled=True, blockxsize=256, blockysize=256,
                   compress="deflate", predictor=3 if dtype.startswith("float") else 2)
    with rasterio.open(chemin, "w", **options) as dst:
        dst.write(cible, 1)
    methode = Resampling.nearest if type_ == "classes" else Resampling.average
    with rasterio.open(chemin, "r+") as dst:
        dst.build_overviews([2, 4, 8, 16, 32], methode)
        dst.update_tags(ns="rio_overview", resampling=methode.name)
    valide = cible != nodata
    if type_ == "classes":
        valeurs, comptes = np.unique(cible[valide], return_counts=True)
        resume = "classes " + ", ".join(f"{int(v)} ({100 * c / valide.sum():.0f} %)" for v, c in zip(valeurs, comptes))
    else:
        v = cible[valide]
        resume = f"min {v.min():.4g}, moyenne {v.mean():.4g}, max {v.max():.4g}"
    taille = chemin.stat().st_size / 1e6
    print(f"{nom:<32}{taille:8.0f} Mo   {resume}", flush=True)
    lignes.append(dict(nom_couche=nom, fichier=f"raster/{nom}.tif", type=type_, unite=unite, description=description,
                       crs="EPSG:4326", resolution_degres=PIXEL_DEG, valeur_nodata=nodata))
    del cible

pd.DataFrame(lignes).to_csv(TABLEAUX / "couches_pretes_geoserver.csv", index=False, sep=";", decimal=",")

# --- Couche vectorielle des sous-bassins ---
b = gpd.read_file(MUSLE / "erosion_musle_sousbassins.gpkg")
METHODES = {"rusle": "rusle_t_ha_an", "gav": "gav_t_ha_an", "musle": "musle_t_ha_an"}
b = b[b[list(METHODES.values())].notna().all(axis=1)].copy()
for nom, col in METHODES.items():
    b["rang_" + nom] = b[col].rank(ascending=False, method="min").astype(int)      # 1 = le plus érodé
    b["cl_" + nom] = np.digitize(b[col], BORNES) + 1
b["rang_moy"] = b[["rang_rusle", "rang_gav", "rang_musle"]].mean(axis=1).round(1)
b["nb_top10"] = sum((b["rang_" + nom] <= 10).astype(int) for nom in METHODES)      # nombre de méthodes (0 à 3)

noms_courts = {"id": "id", "HYBAS_ID": "hybas_id", "PFAF_ID": "pfaf_id", "surface_km2": "surf_km2", "relief_m": "relief_m",
               "pluie_mm": "pluie_mm", "K_moy": "k_moy", "LS_moy": "ls_moy", "C_moy": "c_moy", "CN_moy": "cn_moy",
               "q_annuel_mm": "q_an_mm", "rusle_t_ha_an": "rusle_tha", "gav_t_ha_an": "gav_tha",
               "musle_t_ha_an": "musle_tha", "musle_ia005_t_ha_an": "musle_ia05", "musle_alpha04_t_ha_an": "musle_a04"}
export = b[[c for c in noms_courts if c in b.columns]].rename(columns=noms_courts)
for nom in ("rang_rusle", "rang_gav", "rang_musle", "rang_moy", "nb_top10", "cl_rusle", "cl_gav", "cl_musle"):
    export[nom] = b[nom].values
export["geometry"] = b.geometry.values
export = gpd.GeoDataFrame(export, geometry="geometry", crs=b.crs).to_crs(4326)
for col in export.columns:
    if export[col].dtype.kind == "f":
        export[col] = export[col].round(3)
export.to_file(SORTIE_V / "erosion_sousbassins.gpkg", driver="GPKG", layer="erosion_sousbassins")
export.to_file(SORTIE_V / "erosion_sousbassins.shp", encoding="UTF-8")
export.drop(columns="geometry").to_csv(TABLEAUX / "erosion_sousbassins_attributs.csv", index=False, sep=";", decimal=",")

print(f"\nCouche vectorielle : {len(export)} sous-bassins, {len(export.columns) - 1} attributs")
print("\nLes 5 sous-bassins les plus érodés, par méthode (id : t/ha/an) :")
for nom, col in (("RUSLE", "rusle_tha"), ("Gavrilović", "gav_tha"), ("MUSLE", "musle_tha")):
    top = export.nlargest(5, col)
    print(f"  {nom:<11}" + ", ".join(f"{int(i)} : {v:.1f}" for i, v in zip(top["id"], top[col])))
cons = export[export["nb_top10"] >= 2].sort_values("rang_moy")
print(f"\n{len(cons)} sous-bassins sont parmi les 10 plus érodés d'au moins deux méthodes "
      f"({cons['surf_km2'].sum():.0f} km2) :")
print(cons[["id", "surf_km2", "rang_rusle", "rang_gav", "rang_musle", "nb_top10"]].to_string(index=False))
print(f"\nSorties : {SORTIE}")