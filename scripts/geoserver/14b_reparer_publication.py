"""Étape 14b : répare la publication dans GeoServer 2.8.
- attribue les styles par défaut avec l'adresse globale /rest/layers/geoportail:<couche>
  (l'adresse /workspaces/<espace>/layers/<couche> provoque une erreur 500 dans cette version) ;
- vérifie que la couche vectorielle est publiée (et la publie sinon) ;
- teste le WFS avec filtre CQL, la carte et la légende."""
import getpass
import re
import sys
from xml.sax.saxutils import escape

import requests

BASE = "http://localhost:8080/geoserver"
UTILISATEUR = "admin"
WS = "geoportail"
STYLES_RASTER = {
    "erosion_rusle_classes": "gp_classes_rusle",
    "erosion_gavrilovic_classes": "gp_classes_gavrilovic",
    "erosion_rusle_t_ha_an": "gp_rusle_continu",
    "erosion_gavrilovic_m3_km2_an": "gp_gavrilovic_continu",
    "occupation_sol_2021": "gp_occupation_sol",
}
VECTEUR = "erosion_sousbassins"
STYLE_VECTEUR = "gp_sousbassins_rusle"
STYLES_ALT = ["gp_sousbassins_gavrilovic", "gp_sousbassins_musle", "gp_sousbassins_consensus"]
TITRE_V = "Sous-bassins : érosion par trois méthodes (RUSLE, Gavrilović, MUSLE)"
RESUME_V = ("41 sous-bassins HydroBASINS (niveau 8) du bassin du Sebou, avec l'érosion moyenne (t/ha/an) par RUSLE, "
            "Gavrilović et MUSLE, les classes, les rangs et le nombre de méthodes qui placent le sous-bassin "
            "parmi les 10 plus érodés.")

try:
    mot_de_passe = getpass.getpass(f"Mot de passe de l'utilisateur '{UTILISATEUR}' de GeoServer : ")
except Exception:
    mot_de_passe = input(f"Mot de passe de l'utilisateur '{UTILISATEUR}' de GeoServer : ")
session = requests.Session()
session.auth = (UTILISATEUR, mot_de_passe)
problemes = []


def api(methode, chemin, **kw):
    kw.setdefault("timeout", 180)
    return session.request(methode, f"{BASE}/rest{chemin}", **kw)


try:
    r = api("GET", "/about/version.xml")
except requests.ConnectionError:
    sys.exit("GeoServer ne répond pas sur localhost:8080 : lance-le puis relance le script.")
if r.status_code == 401:
    sys.exit("Mot de passe refusé.")


def appliquer_style(couche, defaut, alternatifs=()):
    xml = f"<layer><defaultStyle><name>{defaut}</name></defaultStyle>"
    if alternatifs:
        xml += "<styles>" + "".join(f"<style><name>{s}</name></style>" for s in alternatifs) + "</styles>"
    xml += "</layer>"
    r = api("PUT", f"/layers/{WS}:{couche}", data=xml.encode("utf-8"), headers={"Content-Type": "text/xml"})
    if r.status_code == 200:
        print(f"  {couche:<32}style par défaut = {defaut}")
    else:
        print(f"  {couche:<32}ÉCHEC {r.status_code} {r.text[:200]}")
        problemes.append(f"style de {couche}")


print("\nStyles des rasters :")
for couche, style in STYLES_RASTER.items():
    appliquer_style(couche, style)

print("\nCouche vectorielle :")
r = api("GET", f"/workspaces/{WS}/datastores/{VECTEUR}.json")
if r.status_code != 200:
    print("  L'entrepôt vectoriel est absent : relance 14_publier_erosion.py (il téléverse le shapefile), puis ce script.")
    problemes.append("entrepôt vectoriel absent")
else:
    publies = []
    r = api("GET", f"/workspaces/{WS}/datastores/{VECTEUR}/featuretypes.json")
    try:
        contenu = r.json().get("featureTypes", "")
        if contenu:
            publies = [x["name"] for x in contenu["featureType"]]
    except Exception:
        pass
    print("  Couches publiées dans l'entrepôt :", publies or "aucune")
    if VECTEUR not in publies:
        r = api("POST", f"/workspaces/{WS}/datastores/{VECTEUR}/featuretypes",
                data=f"<featureType><name>{VECTEUR}</name></featureType>".encode("utf-8"),
                headers={"Content-Type": "text/xml"})
        print(f"  Publication de la couche : code {r.status_code} {r.text[:200] if r.status_code >= 300 else ''}")
        if r.status_code >= 300:
            problemes.append("publication de la couche vectorielle")
    xml = f"<featureType><title>{escape(TITRE_V)}</title><abstract>{escape(RESUME_V)}</abstract><enabled>true</enabled><advertised>true</advertised></featureType>"
    api("PUT", f"/workspaces/{WS}/datastores/{VECTEUR}/featuretypes/{VECTEUR}", data=xml.encode("utf-8"),
        headers={"Content-Type": "text/xml"})
    appliquer_style(VECTEUR, STYLE_VECTEUR, STYLES_ALT)

print("\nVérifications :")
for couche in list(STYLES_RASTER) + [VECTEUR]:
    r = api("GET", f"/layers/{WS}:{couche}.json")
    try:
        defaut = r.json()["layer"]["defaultStyle"]["name"]
    except Exception:
        defaut = f"introuvable (code {r.status_code})"
    print(f"  {couche:<32}{defaut}")

caps = requests.get(f"{BASE}/wfs", params=dict(service="WFS", version="1.1.0", request="GetCapabilities"),
                    timeout=120).text
annonces = sorted(set(re.findall(rf"<(?:wfs:)?Name>({WS}:[^<]+)</(?:wfs:)?Name>", caps)))
print("\n  Couches vectorielles annoncées par le WFS :", annonces or "aucune")
r = requests.get(f"{BASE}/wfs", params=dict(service="WFS", version="1.1.0", request="GetFeature",
                                             typeName=f"{WS}:{VECTEUR}", outputFormat="application/json",
                                             CQL_FILTER="nb_top10>=2"), timeout=120)
try:
    n = len(r.json()["features"])
    print(f"  WFS avec filtre CQL nb_top10>=2 : {n} sous-bassins renvoyés (11 attendus)")
    if n != 11:
        problemes.append("filtre CQL")
except Exception:
    print(f"  WFS : ÉCHEC {r.status_code} {r.text[:300]}")
    problemes.append("WFS")
r = requests.get(f"{BASE}/{WS}/wms", params=dict(REQUEST="GetLegendGraphic", VERSION="1.0.0", FORMAT="image/png",
                                                  LAYER=f"{WS}:erosion_rusle_classes"), timeout=120)
print(f"  Légende : code {r.status_code}, {r.headers.get('Content-Type')}, {len(r.content)} octets")

print("\nRéparation terminée sans problème." if not problemes else "\nProblèmes restants : " + ", ".join(problemes))