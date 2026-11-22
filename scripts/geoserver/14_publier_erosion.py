"""Étape 14 : publie les couches d'érosion dans GeoServer par l'API REST : espace de travail, rasters GeoTIFF,
couche vectorielle des sous-bassins, styles SLD avec légendes. Les SLD sont aussi enregistrés dans geoserver/sld.
Le mot de passe est demandé à l'exécution (il n'est écrit dans aucun fichier)."""
import getpass
import io
import re
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
import rasterio
import requests

BASE = "http://localhost:8080/geoserver"
UTILISATEUR = "admin"
WS = "geoportail"
RACINE = Path(__file__).resolve().parents[2]
PRET = RACINE / "data" / "processed" / "geoserver_pret"
SLD_DIR = RACINE / "geoserver" / "sld"
SLD_DIR.mkdir(parents=True, exist_ok=True)
TABLEAU = RACINE / "docs" / "rapport" / "tableaux" / "couches_pretes_geoserver.csv"

# ------------------------------------------------------------------ styles SLD
EN_TETE = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<StyledLayerDescriptor version="1.0.0" '
           'xsi:schemaLocation="http://www.opengis.net/sld http://schemas.opengis.net/sld/1.0.0/StyledLayerDescriptor.xsd" '
           'xmlns="http://www.opengis.net/sld" xmlns:ogc="http://www.opengis.net/ogc" '
           'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n')


def attr(texte):
    return escape(texte, {'"': "&quot;"})


def sld(nom, titre, regles):
    return (EN_TETE + f"<NamedLayer><Name>{nom}</Name><UserStyle><Name>{nom}</Name><Title>{escape(titre)}</Title>"
            f"<FeatureTypeStyle>{regles}</FeatureTypeStyle></UserStyle></NamedLayer></StyledLayerDescriptor>\n")


def sld_raster(nom, titre, entrees, type_):
    lignes = "".join(f'<ColorMapEntry color="{c}" quantity="{q}" label="{attr(l)}"/>' for q, c, l in entrees)
    regle = (f'<Rule><RasterSymbolizer><Opacity>1.0</Opacity><ColorMap type="{type_}">{lignes}</ColorMap>'
             f'</RasterSymbolizer></Rule>')
    return sld(nom, titre, regle)


ETIQUETTE = ('<Rule><Title>Numéro du sous-bassin</Title><MaxScaleDenominator>2500000</MaxScaleDenominator>'
             '<TextSymbolizer><Label><ogc:PropertyName>id</ogc:PropertyName></Label>'
             '<Font><CssParameter name="font-family">Arial</CssParameter><CssParameter name="font-size">11</CssParameter>'
             '<CssParameter name="font-weight">bold</CssParameter></Font>'
             '<LabelPlacement><PointPlacement><AnchorPoint><AnchorPointX>0.5</AnchorPointX><AnchorPointY>0.5</AnchorPointY>'
             '</AnchorPoint></PointPlacement></LabelPlacement>'
             '<Halo><Radius>2</Radius><Fill><CssParameter name="fill">#FFFFFF</CssParameter></Fill></Halo>'
             '<Fill><CssParameter name="fill">#000000</CssParameter></Fill></TextSymbolizer></Rule>')


def sld_polygones(nom, titre, champ, valeurs):
    regles = ""
    for valeur, couleur, libelle in valeurs:
        regles += (f"<Rule><Title>{escape(libelle)}</Title><ogc:Filter><ogc:PropertyIsEqualTo>"
                   f"<ogc:PropertyName>{champ}</ogc:PropertyName><ogc:Literal>{valeur}</ogc:Literal>"
                   f"</ogc:PropertyIsEqualTo></ogc:Filter><PolygonSymbolizer>"
                   f'<Fill><CssParameter name="fill">{couleur}</CssParameter>'
                   f'<CssParameter name="fill-opacity">0.85</CssParameter></Fill>'
                   f'<Stroke><CssParameter name="stroke">#555555</CssParameter>'
                   f'<CssParameter name="stroke-width">0.6</CssParameter></Stroke></PolygonSymbolizer></Rule>')
    return sld(nom, titre, regles + ETIQUETTE)


C5 = ["#1a9850", "#a6d96a", "#ffffbf", "#fdae61", "#d73027"]
L5 = ["Très faible (moins de 5 t/ha/an)", "Faible (5 à 10)", "Modérée (10 à 20)", "Forte (20 à 50)",
      "Très forte (plus de 50)"]
L6 = ["Négligeable (50 m3/km2/an ou moins)", "Très faible (50 à 500)", "Faible (500 à 1500)", "Modérée (1500 à 5000)",
      "Forte (5000 à 20000)", "Très forte (plus de 20000)"]
C6 = C5 + ["#a50026"]
OCC = [(10, "#006400", "Arbres"), (20, "#ffbb22", "Arbustes"), (30, "#ffff4c", "Prairies"), (40, "#f096ff", "Cultures"),
       (50, "#fa0000", "Zones bâties"), (60, "#b4b4b4", "Sol nu ou peu végétalisé"), (80, "#0064c8", "Eau permanente"),
       (90, "#0096a0", "Zones humides")]

STYLES = {
    "gp_classes_rusle": sld_raster("gp_classes_rusle", "Érosion RUSLE par classe",
                                   [(i + 1, C5[i], L5[i]) for i in range(5)], "values"),
    "gp_classes_gavrilovic": sld_raster("gp_classes_gavrilovic", "Érosion de Gavrilović par classe",
                                        [(i + 1, C6[i], L6[i]) for i in range(6)], "values"),
    "gp_rusle_continu": sld_raster("gp_rusle_continu", "Érosion RUSLE (t/ha/an)",
                                   [(0, C5[0], "0"), (5, C5[1], "5"), (10, C5[2], "10"), (20, C5[3], "20"),
                                    (50, C5[4], "50 t/ha/an"), (100, "#a50026", "100 et plus"), (5000, "#a50026", "")], "ramp"),
    "gp_gavrilovic_continu": sld_raster("gp_gavrilovic_continu", "Production de sédiments de Gavrilović (m3/km2/an)",
                                        [(0, C5[0], "0"), (500, C5[1], "500"), (1500, C5[2], "1500"), (5000, C5[3], "5000"),
                                         (20000, C5[4], "20000 m3/km2/an"), (60000, "#a50026", "")], "ramp"),
    "gp_occupation_sol": sld_raster("gp_occupation_sol", "Occupation du sol (ESA WorldCover 2021)", OCC, "values"),
    "gp_sousbassins_rusle": sld_polygones("gp_sousbassins_rusle", "Sous-bassins : classe d'érosion RUSLE", "cl_rusle",
                                          [(i + 1, C5[i], L5[i]) for i in range(5)]),
    "gp_sousbassins_gavrilovic": sld_polygones("gp_sousbassins_gavrilovic", "Sous-bassins : classe d'érosion de Gavrilović",
                                               "cl_gav", [(i + 1, C5[i], L5[i]) for i in range(5)]),
    "gp_sousbassins_musle": sld_polygones("gp_sousbassins_musle", "Sous-bassins : classe d'érosion MUSLE", "cl_musle",
                                          [(i + 1, C5[i], L5[i]) for i in range(5)]),
    "gp_sousbassins_consensus": sld_polygones("gp_sousbassins_consensus", "Sous-bassins : consensus entre méthodes", "nb_top10",
                                              [(0, "#f0f0f0", "Dans le top 10 d'aucune méthode"),
                                               (1, "#ffffb2", "Dans le top 10 d'une méthode"),
                                               (2, "#fd8d3c", "Dans le top 10 de deux méthodes"),
                                               (3, "#bd0026", "Dans le top 10 des trois méthodes")]),
}
STYLE_RASTER = {"erosion_rusle_classes": "gp_classes_rusle", "erosion_gavrilovic_classes": "gp_classes_gavrilovic",
                "erosion_rusle_t_ha_an": "gp_rusle_continu", "erosion_gavrilovic_m3_km2_an": "gp_gavrilovic_continu",
                "occupation_sol_2021": "gp_occupation_sol"}

# ------------------------------------------------------------------ connexion
try:
    mot_de_passe = getpass.getpass(f"Mot de passe de l'utilisateur '{UTILISATEUR}' de GeoServer : ")
except Exception:
    mot_de_passe = input(f"Mot de passe de l'utilisateur '{UTILISATEUR}' de GeoServer : ")
session = requests.Session()
session.auth = (UTILISATEUR, mot_de_passe)


def api(methode, chemin, **kw):
    kw.setdefault("timeout", 180)
    return session.request(methode, f"{BASE}/rest{chemin}", **kw)


try:
    r = api("GET", "/about/version.xml")
except requests.ConnectionError:
    sys.exit("GeoServer ne répond pas sur localhost:8080 : lance-le puis relance le script.")
if r.status_code == 401:
    sys.exit("Mot de passe refusé (utilisateur admin).")
if r.status_code != 200:
    sys.exit(f"Réponse inattendue de GeoServer ({r.status_code}) : {r.text[:300]}")
for nom, version in re.findall(r'name="([^"]+)">.*?<Version>([^<]+)</Version>', r.text, re.S):
    print(f"{nom} : {version}")

# ------------------------------------------------------------------ espace de travail
if api("GET", f"/workspaces/{WS}.json").status_code != 200:
    r = api("POST", "/workspaces", json={"workspace": {"name": WS}})
    print(f"Espace de travail '{WS}' créé (code {r.status_code})")
else:
    print(f"Espace de travail '{WS}' déjà présent")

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
    print(f"  {nom:<28}{'OK' if ok else 'ÉCHEC ' + str(r.status_code) + ' ' + r.text[:200]}")
    if not ok:
        echecs.append(f"style {nom}")


def definir_style(couche, defaut, alternatifs=()):
    xml = f"<layer><defaultStyle><name>{defaut}</name></defaultStyle>"
    if alternatifs:
        xml += "<styles>" + "".join(f"<style><name>{s}</name></style>" for s in alternatifs) + "</styles>"
    xml += "</layer>"
    r = api("PUT", f"/workspaces/{WS}/layers/{couche}", data=xml.encode("utf-8"), headers={"Content-Type": "text/xml"})
    if r.status_code != 200:
        print(f"     style non appliqué ({r.status_code}) : {r.text[:200]}")
        echecs.append(f"style de {couche}")


# ------------------------------------------------------------------ rasters
print("\nRasters :")
tableau = pd.read_csv(TABLEAU, sep=";", decimal=",")
for _, ligne in tableau.iterrows():
    nom = ligne["nom_couche"]
    chemin = PRET / "raster" / f"{nom}.tif"
    if not chemin.exists():
        print(f"  {nom:<32}fichier absent, ignoré")
        continue
    titre = ligne["description"]
    resume = (f"{ligne['description']}. Unité : {ligne['unite']}. Grille EPSG:4326, pixel de 0,0003 degré. "
              f"Projet Géoportail environnemental et climatique du Maroc (zone test : bassin du Sebou).")
    if api("GET", f"/workspaces/{WS}/coveragestores/{nom}.json").status_code != 200:
        with open(chemin, "rb") as f:
            r = api("PUT", f"/workspaces/{WS}/coveragestores/{nom}/file.geotiff", data=f,
                    headers={"Content-Type": "image/tiff"}, params={"configure": "first", "coverageName": nom}, timeout=3600)
        if r.status_code not in (200, 201):
            print(f"  {nom:<32}ÉCHEC du téléversement {r.status_code} {r.text[:200]}")
            echecs.append(f"raster {nom}")
            continue
    r = api("GET", f"/workspaces/{WS}/coveragestores/{nom}/coverages.json")
    try:
        couverture = r.json()["coverages"]["coverage"][0]["name"]
    except Exception:
        print(f"  {nom:<32}couche introuvable après le téléversement")
        echecs.append(f"raster {nom}")
        continue
    xml = f"<coverage><title>{escape(titre)}</title><abstract>{escape(resume)}</abstract><enabled>true</enabled><advertised>true</advertised></coverage>"
    api("PUT", f"/workspaces/{WS}/coveragestores/{nom}/coverages/{couverture}", data=xml.encode("utf-8"),
        headers={"Content-Type": "text/xml"})
    if nom in STYLE_RASTER:
        definir_style(couverture, STYLE_RASTER[nom])
    print(f"  {nom:<32}OK ({chemin.stat().st_size / 1e6:.0f} Mo)", flush=True)

# ------------------------------------------------------------------ couche vectorielle
print("\nCouche vectorielle :")
base = PRET / "vecteur" / "erosion_sousbassins"
if api("GET", f"/workspaces/{WS}/datastores/erosion_sousbassins.json").status_code != 200:
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        for extension in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
            fichier = base.with_suffix(extension)
            if fichier.exists():
                z.write(fichier, fichier.name)
    r = api("PUT", f"/workspaces/{WS}/datastores/erosion_sousbassins/file.shp", data=tampon.getvalue(),
            headers={"Content-Type": "application/zip"})
    if r.status_code not in (200, 201):
        print(f"  ÉCHEC du téléversement {r.status_code} {r.text[:200]}")
        echecs.append("vecteur erosion_sousbassins")
if "vecteur erosion_sousbassins" not in echecs:
    titre = "Sous-bassins : érosion par trois méthodes (RUSLE, Gavrilović, MUSLE)"
    resume = ("41 sous-bassins HydroBASINS (niveau 8) du bassin du Sebou, avec l'érosion moyenne (t/ha/an) par RUSLE, "
              "Gavrilović et MUSLE, les classes, les rangs et le nombre de méthodes qui placent le sous-bassin parmi les 10 plus érodés.")
    xml = f"<featureType><title>{escape(titre)}</title><abstract>{escape(resume)}</abstract><enabled>true</enabled><advertised>true</advertised></featureType>"
    api("PUT", f"/workspaces/{WS}/datastores/erosion_sousbassins/featuretypes/erosion_sousbassins", data=xml.encode("utf-8"),
        headers={"Content-Type": "text/xml"})
    definir_style("erosion_sousbassins", "gp_sousbassins_rusle",
                  ["gp_sousbassins_gavrilovic", "gp_sousbassins_musle", "gp_sousbassins_consensus"])
    print("  erosion_sousbassins            OK")

# ------------------------------------------------------------------ adresses de test
with rasterio.open(PRET / "raster" / "erosion_rusle_classes.tif") as r_:
    b = r_.bounds
bbox = f"{b.left:.4f},{b.bottom:.4f},{b.right:.4f},{b.top:.4f}"
largeur = 1000
hauteur = round(largeur * (b.top - b.bottom) / (b.right - b.left))
wms = f"{BASE}/{WS}/wms?service=WMS&version=1.1.0&request=GetMap&srs=EPSG:4326&bbox={bbox}&width={largeur}&height={hauteur}"
print("\nAdresses à ouvrir dans le navigateur :")
print(f"  Carte d'érosion RUSLE (classes) :\n  {wms}&layers={WS}:erosion_rusle_classes&styles=&format=image/png")
print(f"  Carte interactive (OpenLayers) :\n  {wms}&layers={WS}:erosion_rusle_classes,{WS}:erosion_sousbassins&styles=&format=application/openlayers")
print(f"  Légende :\n  {BASE}/{WS}/wms?REQUEST=GetLegendGraphic&VERSION=1.0.0&FORMAT=image/png&LAYER={WS}:erosion_rusle_classes")
print(f"  Sous-bassins du consensus (WFS + filtre CQL) :\n  {BASE}/{WS}/ows?service=WFS&version=1.1.0&request=GetFeature"
      f"&typeName={WS}:erosion_sousbassins&outputFormat=application/json&CQL_FILTER=nb_top10%3E%3D2")
if echecs:
    print("\nÉléments en échec :", ", ".join(echecs))
else:
    print("\nPublication terminée sans erreur.")