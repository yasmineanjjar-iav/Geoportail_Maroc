"""Étape 19 : ImageMosaic et dimension temporelle (TIME) pour les cartes de projections climatiques.
Prépare 6 mosaïques (3 indicateurs x 2 scénarios, 13 dates chacune), les publie dans GeoServer par l'API REST,
active la dimension TIME, crée trois styles SLD et teste WMS (dates, cartes, valeur au clic)."""
import getpass
import re
import shutil
import sys
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
import requests

BASE = "http://localhost:8080/geoserver"
WS = "geoportail"
RACINE = Path(__file__).resolve().parents[2]
SOURCE = RACINE / "data" / "processed" / "climat_projections"
MOSAIQUES = RACINE / "data" / "processed" / "geoserver_pret" / "mosaics"
SLD_DIR = RACINE / "geoserver" / "sld"
TAB = RACINE / "docs" / "rapport" / "tableaux"
FIG = RACINE / "docs" / "rapport" / "figures"
for d in (MOSAIQUES, SLD_DIR, TAB, FIG):
    d.mkdir(parents=True, exist_ok=True)

BBOX = "-7.0,32.75,-3.5,35.5"
POINT = (-5.0, 34.2)                     # longitude, latitude (région de Fès)
VARIABLES = {
    "dT": ("Variation de la température moyenne annuelle", "°C", "gp_proj_dT"),
    "dP": ("Variation de la pluie annuelle", "%", "gp_proj_dP"),
    "secheresse": ("Fréquence des années sèches (SPI annuel <= -1)", "% des années", "gp_proj_secheresse"),
}
SCENARIOS = {"ssp245": "SSP2-4.5", "ssp585": "SSP5-8.5"}
SOURCE_TXT = ("Source : NEX-GDDP-CMIP6 (NASA), moyenne de 3 modèles climatiques, via Google Earth Engine ; "
              "Thrasher et al. (2022), doi:10.1038/s41597-022-01393-4.")

# ------------------------------------------------------------------ styles SLD
EN_TETE = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<StyledLayerDescriptor version="1.0.0" '
           'xsi:schemaLocation="http://www.opengis.net/sld http://schemas.opengis.net/sld/1.0.0/StyledLayerDescriptor.xsd" '
           'xmlns="http://www.opengis.net/sld" xmlns:ogc="http://www.opengis.net/ogc" '
           'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n')


def attr(texte):
    return escape(texte, {'"': "&quot;"})


def sld_rampe(nom, titre, entrees):
    lignes = "".join(f'<ColorMapEntry color="{c}" quantity="{q}" label="{attr(l)}"/>' for q, c, l in entrees)
    return (EN_TETE + f"<NamedLayer><Name>{nom}</Name><UserStyle><Name>{nom}</Name><Title>{escape(titre)}</Title>"
            f'<FeatureTypeStyle><Rule><RasterSymbolizer><Opacity>1.0</Opacity><ColorMap type="ramp">{lignes}</ColorMap>'
            "</RasterSymbolizer></Rule></FeatureTypeStyle></UserStyle></NamedLayer></StyledLayerDescriptor>\n")


STYLES = {
    "gp_proj_dT": sld_rampe("gp_proj_dT", "Variation de température (°C)",
                            [(0, "#ffffb2", "0"), (1, "#fed976", "1"), (2, "#feb24c", "2"), (3, "#fd8d3c", "3"),
                             (4, "#f03b20", "4"), (5, "#bd0026", "5"), (6, "#800026", "6 °C et plus")]),
    "gp_proj_dP": sld_rampe("gp_proj_dP", "Variation de pluie annuelle (%)",
                            [(-50, "#8c510a", "-50 %"), (-30, "#bf812d", "-30"), (-15, "#dfc27d", "-15"),
                             (-5, "#f6e8c3", "-5"), (0, "#f5f5f5", "0"), (10, "#80cdc1", "+10"),
                             (25, "#01665e", "+25 % et plus")]),
    "gp_proj_secheresse": sld_rampe("gp_proj_secheresse", "Années sèches (% des années)",
                                    [(0, "#ffffff", "0 %"), (16, "#fee0d2", "16 % (référence)"), (30, "#fc9272", "30"),
                                     (50, "#de2d26", "50"), (75, "#a50f15", "75"), (100, "#67000d", "100 %")]),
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
echecs = []

# ------------------------------------------------------------------ styles
print("Styles SLD :")
for nom, contenu in STYLES.items():
    (SLD_DIR / f"{nom}.sld").write_text(contenu, encoding="utf-8")
    corps, entete = contenu.encode("utf-8"), {"Content-Type": "application/vnd.ogc.sld+xml"}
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

# ------------------------------------------------------------------ mosaïques
print("\nMosaïques :")
noms = []
for var, (nom_var, unite, style) in VARIABLES.items():
    for scen, nom_scen in SCENARIOS.items():
        nom = f"proj_{var}_{scen}"
        dossier = MOSAIQUES / nom
        dossier.mkdir(exist_ok=True)
        fichiers = sorted(SOURCE.glob(f"{nom}_*.tif"))
        if len(fichiers) != 13:
            sys.exit(f"{len(fichiers)} fichiers {nom}_*.tif trouvés dans {SOURCE} (13 attendus) : relance 18b.")
        for f in fichiers:
            if not (dossier / f.name).exists():
                shutil.copy2(f, dossier / f.name)
        (dossier / "indexer.properties").write_text(
            f"Name={nom}\nTimeAttribute=time\nSchema=*the_geom:Polygon,location:String,time:java.util.Date\n"
            "PropertyCollectors=TimestampFileNameExtractorSPI[timeregex](time)\n", encoding="ascii")
        (dossier / "timeregex.properties").write_text("regex=[0-9]{8}\n", encoding="ascii")

        if api("GET", f"/workspaces/{WS}/coveragestores/{nom}.json").status_code != 200:
            r = api("PUT", f"/workspaces/{WS}/coveragestores/{nom}/external.imagemosaic",
                    data=dossier.resolve().as_uri().encode("utf-8"), headers={"Content-Type": "text/plain"})
            if r.status_code not in (200, 201):
                print(f"  {nom:<26}ÉCHEC de la création {r.status_code} {r.text[:250]}")
                echecs.append(f"mosaïque {nom}")
                continue
        liste = api("GET", f"/workspaces/{WS}/coveragestores/{nom}/coverages.json")
        try:
            cov = liste.json()["coverages"]["coverage"][0]["name"]
        except Exception:
            api("POST", f"/workspaces/{WS}/coveragestores/{nom}/coverages", headers={"Content-Type": "text/xml"},
                data=f"<coverage><name>{nom}</name><nativeName>{nom}</nativeName><enabled>true</enabled></coverage>".encode())
            try:
                cov = api("GET", f"/workspaces/{WS}/coveragestores/{nom}/coverages.json").json()["coverages"]["coverage"][0]["name"]
            except Exception:
                print(f"  {nom:<26}aucune couche créée dans la mosaïque")
                echecs.append(f"mosaïque {nom}")
                continue
        titre = f"Projections climatiques : {nom_var}, {nom_scen} (dimension TIME)"
        resume = (f"{nom_var} ({unite}) du bassin du Sebou, {nom_scen}, moyenne de 3 modèles ; fenêtres de 30 ans par rapport à "
                  "1985-2014. Paramètre TIME = 1er juillet de l'année centrale (2000-07-01 : période de référence 1985-2014 ; "
                  "2035-07-01 : 2021-2050 ; 2055-07-01 : 2041-2070 ; 2085-07-01 : 2071-2100). " + SOURCE_TXT)
        xml = (f"<coverage><title>{escape(titre)}</title><abstract>{escape(resume)}</abstract><enabled>true</enabled>"
               "<advertised>true</advertised><metadata><entry key=\"time\"><dimensionInfo><enabled>true</enabled>"
               "<presentation>LIST</presentation><units>ISO8601</units><defaultValue><strategy>MAXIMUM</strategy>"
               "</defaultValue></dimensionInfo></entry></metadata></coverage>")
        r1 = api("PUT", f"/workspaces/{WS}/coveragestores/{nom}/coverages/{cov}", data=xml.encode("utf-8"),
                 headers={"Content-Type": "text/xml"})
        r2 = api("PUT", f"/layers/{WS}:{cov}", headers={"Content-Type": "text/xml"},
                 data=f"<layer><defaultStyle><name>{style}</name></defaultStyle><enabled>true</enabled></layer>".encode())
        etat = "OK" if r1.status_code == 200 and r2.status_code == 200 else f"codes {r1.status_code}/{r2.status_code} {r1.text[:120]}"
        print(f"  {nom:<26}{etat}")
        if r1.status_code != 200 or r2.status_code != 200:
            echecs.append(f"configuration {nom}")
        noms.append(nom)

# ------------------------------------------------------------------ tests
print("\nDates annoncées par le WMS (dimension TIME) :")
caps = requests.get(f"{BASE}/{WS}/wms", params=dict(service="WMS", version="1.1.1", request="GetCapabilities"),
                    timeout=300).text
blocs = re.split(r"<Layer[ >]", caps)
tableau = []
for nom in noms:
    m = re.search(rf'<Name>{WS}:{nom}</Name>(?:(?!<Name>{WS}:).)*?<Extent name="time"[^>]*>([^<]+)</Extent>', caps, re.S)
    dates = [d.strip()[:10] for d in m.group(1).split(",")] if m else []
    print(f"  {nom:<26}{len(dates)} dates" + (f" : {dates[0]} ... {dates[-1]}" if dates else " : AUCUNE dimension TIME détectée"))
    if len(dates) != 13:
        echecs.append(f"dimension TIME de {nom}")
    tableau.append(dict(couche=nom, nb_dates=len(dates), premiere=dates[0] if dates else "", derniere=dates[-1] if dates else ""))
pd.DataFrame(tableau).to_csv(TAB / "mosaiques_time.csv", index=False, sep=";")

print("\nCartes WMS à deux dates :")
for couche, annee in (("proj_dT_ssp585", 2035), ("proj_dT_ssp585", 2085), ("proj_secheresse_ssp585", 2035),
                      ("proj_secheresse_ssp585", 2085)):
    r = requests.get(f"{BASE}/{WS}/wms", params=dict(
        service="WMS", version="1.1.1", request="GetMap", srs="EPSG:4326", bbox=BBOX, width=800, height=629,
        layers=f"{WS}:{couche}", styles="", format="image/png", time=f"{annee}-07-01"), timeout=300)
    if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image/png"):
        (FIG / f"test_wms_{couche}_{annee}.png").write_bytes(r.content)
        print(f"  {couche:<26}TIME={annee}-07-01  OK ({len(r.content) / 1000:.0f} Ko) -> docs/rapport/figures/test_wms_{couche}_{annee}.png")
    else:
        print(f"  {couche:<26}TIME={annee}-07-01  ÉCHEC : {r.text[-200:]!r}")
        echecs.append(f"carte {couche} {annee}")
r = requests.get(f"{BASE}/{WS}/wms", params=dict(REQUEST="GetLegendGraphic", VERSION="1.0.0", FORMAT="image/png",
                                                  LAYER=f"{WS}:proj_dP_ssp585"), timeout=120)
print(f"  Légende proj_dP_ssp585      {'OK' if r.headers.get('Content-Type', '').startswith('image/png') else 'ÉCHEC'}")

print(f"\nValeur au clic selon la date (longitude {POINT[0]}, latitude {POINT[1]}) :")
lignes = []
for var in VARIABLES:
    for scen, nom_scen in SCENARIOS.items():
        ligne = dict(indicateur=var, scenario=nom_scen)
        for annee in (2000, 2030, 2055, 2085):
            d = 0.05
            r = requests.get(f"{BASE}/{WS}/wms", params=dict(
                service="WMS", version="1.1.1", request="GetFeatureInfo", layers=f"{WS}:proj_{var}_{scen}",
                query_layers=f"{WS}:proj_{var}_{scen}", styles="", srs="EPSG:4326",
                bbox=f"{POINT[0] - d},{POINT[1] - d},{POINT[0] + d},{POINT[1] + d}", width=101, height=101, x=50, y=50,
                info_format="application/json", feature_count=1, time=f"{annee}-07-01"), timeout=120)
            try:
                ligne[f"{annee}-07-01"] = round(float(list(r.json()["features"][0]["properties"].values())[0]), 2)
            except Exception:
                ligne[f"{annee}-07-01"] = None
        lignes.append(ligne)
resultat = pd.DataFrame(lignes)
print(resultat.to_string(index=False))
resultat.to_csv(TAB / "projections_valeur_au_clic.csv", index=False, sep=";", decimal=",")

print("\nTout fonctionne." if not echecs else "\nÉléments en échec : " + ", ".join(echecs))