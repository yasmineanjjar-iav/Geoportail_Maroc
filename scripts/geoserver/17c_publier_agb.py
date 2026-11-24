"""Étape 17c : prépare les cartes d'AGB en EPSG:4326 (GeoTIFF compatibles GeoServer 2.8) et les publie dans GeoServer
(espace de travail geoportail) avec deux styles SLD ; teste ensuite WMS, légende et information au clic.
Le mot de passe de l'administrateur est demandé à l'exécution."""
import getpass
import math
import sys
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import pandas as pd
import rasterio
import requests
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import reproject, transform_bounds

BASE = "http://localhost:8080/geoserver"
WS = "geoportail"
RACINE = Path(__file__).resolve().parents[2]
AGB = RACINE / "data" / "processed" / "agb"
MNT = RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif"
PRET = RACINE / "data" / "processed" / "geoserver_pret" / "raster"
SLD_DIR = RACINE / "geoserver" / "sld"
TAB = RACINE / "docs" / "rapport" / "tableaux"
FIG = RACINE / "docs" / "rapport" / "figures"
for dossier in (PRET, SLD_DIR, TAB, FIG):
    dossier.mkdir(parents=True, exist_ok=True)
PIXEL_DEG = 0.0003
NODATA = -9999.0
BORNES = [10, 30, 60, 100]
BBOX = "-6.7755,33.0144,-3.7731,35.1483"

SOURCE = ("Source : ESA Biomass CCI v6.0, année 2022 (Santoro et Cartus, 2025, "
          "doi:10.5285/95913ffb6467447ca72c4e9d8cf30501), via Google Earth Engine.")
COUCHES = [
    dict(nom="agb_methode2_rf", source=AGB / "agb_methode2_rf_30m.tif", type="continu", unite="t/ha", style="gp_agb_continu",
         titre="Biomasse aérienne (AGB), méthode 2 : forêt aléatoire",
         resume="AGB (t/ha) des arbres et arbustes du bassin du Sebou, estimée à 30 m par une forêt aléatoire (NDVI 2025, "
                "altitude, pente, pluie, température, occupation du sol) calibrée sur ESA CCI Biomass ; validation croisée "
                "spatiale : R2 = 0,41 et RMSE = 21 t/ha. " + SOURCE),
    dict(nom="agb_methode1_ndvi", source=AGB / "agb_methode1_ndvi_30m.tif", type="continu", unite="t/ha", style="gp_agb_continu",
         titre="Biomasse aérienne (AGB), méthode 1 : relation NDVI",
         resume="AGB (t/ha) des arbres et arbustes du bassin du Sebou, estimée à 30 m par une relation entre le NDVI 2025 et "
                "l'AGB, ajustée par classe et calibrée sur ESA CCI Biomass ; validation croisée spatiale : R2 = 0,22 et RMSE = 24 "
                "t/ha. " + SOURCE),
    dict(nom="agb_cci_reference", source=AGB / "agb_cci_30m.tif", type="continu", unite="t/ha", style="gp_agb_continu",
         titre="Biomasse aérienne (AGB), référence ESA CCI Biomass v6.0 (2022)",
         resume="AGB (t/ha) du produit ESA CCI Biomass v6.0 pour 2022, ré-échantillonnée de 100 m à 30 m (bilinéaire) sur le "
                "rectangle englobant le bassin du Sebou ; sert de référence de calibration et d'évaluation. " + SOURCE),
    dict(nom="agb_methode2_classes", source=None, type="classes", unite="classes 1 à 5", style="gp_agb_classes",
         titre="Classes de biomasse aérienne (méthode 2)",
         resume="Classes d'AGB de la méthode 2 : 1 moins de 10 t/ha, 2 de 10 à 30, 3 de 30 à 60, 4 de 60 à 100, 5 plus de 100. "
                + SOURCE),
]

# ------------------------------------------------------------------ styles SLD
EN_TETE = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<StyledLayerDescriptor version="1.0.0" '
           'xsi:schemaLocation="http://www.opengis.net/sld http://schemas.opengis.net/sld/1.0.0/StyledLayerDescriptor.xsd" '
           'xmlns="http://www.opengis.net/sld" xmlns:ogc="http://www.opengis.net/ogc" '
           'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n')


def attr(texte):
    return escape(texte, {'"': "&quot;"})


def sld_raster(nom, titre, entrees, type_):
    lignes = "".join(f'<ColorMapEntry color="{c}" quantity="{q}" label="{attr(l)}"/>' for q, c, l in entrees)
    return (EN_TETE + f"<NamedLayer><Name>{nom}</Name><UserStyle><Name>{nom}</Name><Title>{escape(titre)}</Title>"
            f'<FeatureTypeStyle><Rule><RasterSymbolizer><Opacity>1.0</Opacity><ColorMap type="{type_}">{lignes}</ColorMap>'
            "</RasterSymbolizer></Rule></FeatureTypeStyle></UserStyle></NamedLayer></StyledLayerDescriptor>\n")


STYLES = {
    "gp_agb_continu": sld_raster("gp_agb_continu", "Biomasse aérienne (t/ha)",
                                 [(0, "#ffffe5", "0"), (10, "#d9f0a3", "10"), (30, "#addd8e", "30"), (60, "#41ab5d", "60"),
                                  (100, "#006837", "100"), (150, "#00441b", "150 t/ha et plus"), (1000, "#00441b", "")], "ramp"),
    "gp_agb_classes": sld_raster("gp_agb_classes", "Classes de biomasse aérienne",
                                 [(1, "#ffffcc", "Moins de 10 t/ha"), (2, "#c2e699", "10 à 30"), (3, "#78c679", "30 à 60"),
                                  (4, "#31a354", "60 à 100"), (5, "#006837", "Plus de 100 t/ha")], "values"),
}

# ------------------------------------------------------------------ connexion
mot_de_passe = getpass.getpass("Mot de passe de l'utilisateur 'admin' de GeoServer : ")
session = requests.Session()
session.auth = ("admin", mot_de_passe)


def api(methode, chemin, **kw):
    kw.setdefault("timeout", 600)
    return session.request(methode, f"{BASE}/rest{chemin}", **kw)


try:
    r = api("GET", "/about/version.xml")
except requests.ConnectionError:
    sys.exit("GeoServer ne répond pas sur localhost:8080 : lance-le puis relance le script.")
if r.status_code == 401:
    sys.exit("Mot de passe refusé.")

# ------------------------------------------------------------------ préparation des rasters (EPSG:4326)
with rasterio.open(MNT) as ref:
    ouest, sud, est, nord = transform_bounds(ref.crs, "EPSG:4326", *ref.bounds)
ouest = math.floor(ouest / PIXEL_DEG) * PIXEL_DEG
nord = math.ceil(nord / PIXEL_DEG) * PIXEL_DEG
largeur = math.ceil((est - ouest) / PIXEL_DEG)
hauteur = math.ceil((nord - sud) / PIXEL_DEG)
transformation = from_origin(ouest, nord, PIXEL_DEG, PIXEL_DEG)
print(f"Grille EPSG:4326 : {largeur} x {hauteur} pixels de {PIXEL_DEG} degré\n", flush=True)


def ecrire(nom, tableau, dtype, nodata, methode_pyramide):
    chemin = PRET / f"{nom}.tif"
    options = dict(driver="GTiff", height=hauteur, width=largeur, count=1, dtype=dtype, crs="EPSG:4326",
                   transform=transformation, nodata=nodata, tiled=True, blockxsize=256, blockysize=256,
                   compress="deflate", predictor=1, zlevel=6)
    with rasterio.open(chemin, "w", **options) as dst:
        dst.write(tableau, 1)
    with rasterio.Env(COMPRESS_OVERVIEW="DEFLATE", PREDICTOR_OVERVIEW="1"):
        with rasterio.open(chemin, "r+") as dst:
            dst.build_overviews([2, 4, 8, 16, 32], methode_pyramide)
    return chemin


m2 = None
for c in COUCHES:
    if c["type"] == "classes":
        cl = np.zeros(m2.shape, dtype="uint8")
        v = m2 != NODATA
        cl[v] = np.digitize(m2[v], BORNES) + 1
        chemin = ecrire(c["nom"], cl, "uint8", 0, Resampling.nearest)
        parts = np.bincount(cl[v], minlength=6)[1:] / v.sum()
        resume = "classes " + ", ".join(f"{i + 1} ({100 * p:.0f} %)" for i, p in enumerate(parts))
    else:
        with rasterio.open(c["source"]) as src:
            cible = np.full((hauteur, largeur), NODATA, dtype="float32")
            reproject(rasterio.band(src, 1), cible, src_transform=src.transform, src_crs=src.crs, src_nodata=src.nodata,
                      dst_transform=transformation, dst_crs="EPSG:4326", dst_nodata=NODATA, resampling=Resampling.bilinear)
        chemin = ecrire(c["nom"], cible, "float32", NODATA, Resampling.average)
        v = cible[cible != NODATA]
        resume = f"min {v.min():.1f}, moyenne {v.mean():.1f}, max {v.max():.1f} t/ha"
        if c["nom"] == "agb_methode2_rf":
            m2 = cible
        else:
            del cible
    print(f"{c['nom']:<26}{chemin.stat().st_size / 1e6:6.0f} Mo   {resume}", flush=True)

csv = TAB / "couches_pretes_geoserver.csv"
nouvelles = pd.DataFrame([dict(nom_couche=c["nom"], fichier=f"raster/{c['nom']}.tif", type=c["type"], unite=c["unite"],
                               description=c["titre"], crs="EPSG:4326", resolution_degres=PIXEL_DEG,
                               valeur_nodata=0 if c["type"] == "classes" else NODATA) for c in COUCHES])
ancien = pd.read_csv(csv, sep=";", decimal=",") if csv.exists() else pd.DataFrame()
if len(ancien):
    ancien = ancien[~ancien["nom_couche"].isin(nouvelles["nom_couche"])]
pd.concat([ancien, nouvelles]).to_csv(csv, sep=";", index=False, decimal=",")

# ------------------------------------------------------------------ styles
echecs = []
print("\nStyles SLD :")
for nom, contenu in STYLES.items():
    (SLD_DIR / f"{nom}.sld").write_text(contenu, encoding="utf-8")
    corps = contenu.encode("utf-8")
    entete = {"Content-Type": "application/vnd.ogc.sld+xml"}
    if api("GET", f"/styles/{nom}.json").status_code == 200:
        r = api("PUT", f"/styles/{nom}", data=corps, headers=entete)
    else:
        r = api("POST", "/styles", params={"name": nom}, data=corps, headers=entete)
        if r.status_code not in (200, 201):
            api("POST", "/styles", data=f"<style><name>{nom}</name><filename>{nom}.sld</filename></style>".encode(),
                headers={"Content-Type": "text/xml"})
            r = api("PUT", f"/styles/{nom}", data=corps, headers=entete)
    ok = r.status_code in (200, 201)
    print(f"  {nom:<22}{'OK' if ok else 'ÉCHEC ' + str(r.status_code) + ' ' + r.text[:200]}")
    if not ok:
        echecs.append(f"style {nom}")

# ------------------------------------------------------------------ publication
print("\nPublication des couches :")
if api("GET", f"/workspaces/{WS}.json").status_code != 200:
    sys.exit(f"L'espace de travail '{WS}' n'existe pas dans ce GeoServer.")
publiees = []
for c in COUCHES:
    nom = c["nom"]
    chemin = PRET / f"{nom}.tif"
    if api("GET", f"/workspaces/{WS}/coveragestores/{nom}.json").status_code != 200:
        with open(chemin, "rb") as f:
            r = api("PUT", f"/workspaces/{WS}/coveragestores/{nom}/file.geotiff", data=f,
                    headers={"Content-Type": "image/tiff"}, params={"configure": "first", "coverageName": nom}, timeout=3600)
        if r.status_code not in (200, 201):
            print(f"  {nom:<26}ÉCHEC du téléversement {r.status_code} {r.text[:200]}")
            echecs.append(f"couche {nom}")
            continue
    try:
        cov = api("GET", f"/workspaces/{WS}/coveragestores/{nom}/coverages.json").json()["coverages"]["coverage"][0]["name"]
    except Exception:
        print(f"  {nom:<26}couche introuvable après le téléversement")
        echecs.append(f"couche {nom}")
        continue
    xml = (f"<coverage><title>{escape(c['titre'])}</title><abstract>{escape(c['resume'])}</abstract>"
           "<enabled>true</enabled><advertised>true</advertised></coverage>")
    api("PUT", f"/workspaces/{WS}/coveragestores/{nom}/coverages/{cov}", data=xml.encode("utf-8"),
        headers={"Content-Type": "text/xml"})
    r = api("PUT", f"/layers/{WS}:{cov}", headers={"Content-Type": "text/xml"},
            data=(f"<layer><defaultStyle><name>{c['style']}</name></defaultStyle><enabled>true</enabled></layer>").encode("utf-8"))
    print(f"  {nom:<26}{'OK, style ' + c['style'] if r.status_code == 200 else 'style non appliqué (' + str(r.status_code) + ') ' + r.text[:150]}")
    if r.status_code != 200:
        echecs.append(f"style de {nom}")
    publiees.append(cov)

# ------------------------------------------------------------------ tests
print("\nCartes WMS :")
for c in COUCHES:
    r = requests.get(f"{BASE}/{WS}/wms", params=dict(service="WMS", version="1.1.0", request="GetMap", srs="EPSG:4326",
                                                      bbox=BBOX, width=800, height=569, layers=f"{WS}:{c['nom']}",
                                                      styles="", format="image/png"), timeout=300)
    if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image/png"):
        (FIG / f"test_wms_{c['nom']}.png").write_bytes(r.content)
        print(f"  {c['nom']:<26}OK ({len(r.content) / 1000:.0f} Ko) -> docs/rapport/figures/test_wms_{c['nom']}.png")
    else:
        print(f"  {c['nom']:<26}ÉCHEC : {r.text[-200:]!r}")
        echecs.append(f"carte {c['nom']}")
for nom in ("agb_methode2_rf", "agb_methode2_classes"):
    r = requests.get(f"{BASE}/{WS}/wms", params=dict(REQUEST="GetLegendGraphic", VERSION="1.0.0", FORMAT="image/png",
                                                      LAYER=f"{WS}:{nom}"), timeout=120)
    ok = r.headers.get("Content-Type", "").startswith("image/png")
    print(f"  Légende {nom:<22}{'OK' if ok else 'ÉCHEC'} ({r.headers.get('Content-Type')}, {len(r.content)} octets)")
    if not ok:
        echecs.append(f"légende {nom}")

if m2 is not None and (m2 > 60).any():
    ys, xs = np.where(m2 > 60)
    i = len(ys) // 2
    lon, lat = ouest + (xs[i] + 0.5) * PIXEL_DEG, nord - (ys[i] + 0.5) * PIXEL_DEG
    print(f"\nInformation au clic en un pixel de forte biomasse (longitude {lon:.4f}, latitude {lat:.4f}) :")
    d = 0.01
    for c in COUCHES:
        r = requests.get(f"{BASE}/{WS}/wms", params=dict(
            service="WMS", version="1.1.1", request="GetFeatureInfo", layers=f"{WS}:{c['nom']}",
            query_layers=f"{WS}:{c['nom']}", styles="", bbox=f"{lon - d},{lat - d},{lon + d},{lat + d}", width=101, height=101,
            srs="EPSG:4326", x=50, y=50, info_format="application/json", feature_count=1), timeout=120)
        try:
            valeur = r.json()["features"][0]["properties"]
        except Exception:
            valeur = f"réponse {r.status_code}"
        print(f"  {c['nom']:<26}{valeur}")

print("\nPublication terminée sans erreur." if not echecs else "\nÉléments en échec : " + ", ".join(echecs))
print(f"Carte interactive : {BASE}/{WS}/wms?service=WMS&version=1.1.0&request=GetMap&srs=EPSG:4326&bbox={BBOX}"
      f"&width=1000&height=711&layers={WS}:agb_methode2_rf,{WS}:erosion_sousbassins&styles=&format=application/openlayers")