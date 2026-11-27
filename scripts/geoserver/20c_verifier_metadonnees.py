"""Étape 20c : vérifie (et répare si besoin) les liens de métadonnées ISO 19115 des couches du géoportail.
Contrôles : configuration REST, WMS 1.1.1 (type TC211), WMS 1.3.0 (type ISO19115:2003), attribution, dates TIME,
fiche servie par HTTP, catalogue CSW. Le WMS est interrogé avec les droits administrateur (couches réservées incluses)."""
import getpass
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

import requests

BASE = "http://localhost:8080/geoserver"
WS = "geoportail"
XLINK = "{http://www.w3.org/1999/xlink}href"
VECTEUR = "erosion_sousbassins"
RACINE = Path(__file__).resolve().parents[2]
noms = sorted(f.stem for f in (RACINE / "geoserver" / "metadata_iso").glob("*.xml"))
if not noms:
    sys.exit("Aucune fiche dans geoserver\\metadata_iso : lance d'abord 20_metadonnees_iso19115.py")
ATTRIBUTION = {"facteur_R", "facteur_K", "ndvi_moyen_2025", "occupation_sol_2021", "mnt_altitude_m", "agb_methode2_rf",
               "agb_methode1_ndvi", "agb_cci_reference"} | {n for n in noms if n.startswith("proj_")}
URL = lambda nom: f"{BASE}/www/metadata/{nom}.xml"

mot_de_passe = getpass.getpass("Mot de passe de l'utilisateur 'admin' de GeoServer : ")
admin = requests.Session()
admin.auth = ("admin", mot_de_passe)


def api(methode, chemin, **kw):
    kw.setdefault("timeout", 300)
    return admin.request(methode, f"{BASE}/rest{chemin}", **kw)


try:
    r = api("GET", "/about/version.xml")
except requests.ConnectionError:
    sys.exit("GeoServer ne répond pas sur localhost:8080 : lance-le puis relance le script.")
if r.status_code == 401:
    sys.exit("Mot de passe refusé.")


# ------------------------------------------------------------------ 1. configuration REST (avec réparation)
def ressource(nom):
    if nom == VECTEUR:
        return f"/workspaces/{WS}/datastores/{nom}/featuretypes/{nom}", "featureType"
    cov = api("GET", f"/workspaces/{WS}/coveragestores/{nom}/coverages.json").json()["coverages"]["coverage"][0]["name"]
    return f"/workspaces/{WS}/coveragestores/{nom}/coverages/{cov}", "coverage"


def contenus_rest(chemin, racine):
    d = api("GET", chemin + ".json").json()[racine].get("metadataLinks") or {}
    liens = d.get("metadataLink", []) if isinstance(d, dict) else []
    return [x.get("content") for x in (liens if isinstance(liens, list) else [liens])]


print("1. Configuration REST des liens de métadonnées :")
rest_ok, repares, impossibles = {}, 0, []
for nom in noms:
    try:
        chemin, racine = ressource(nom)
        if URL(nom) not in contenus_rest(chemin, racine):
            corps = (f"<{racine}><metadataLinks><metadataLink><type>text/xml</type><metadataType>ISO19115:2003</metadataType>"
                     f"<content>{escape(URL(nom))}</content></metadataLink></metadataLinks><enabled>true</enabled>"
                     f"<advertised>true</advertised></{racine}>")
            api("PUT", chemin, data=corps.encode("utf-8"), headers={"Content-Type": "text/xml"})
            repares += 1
        rest_ok[nom] = URL(nom) in contenus_rest(chemin, racine)
    except Exception as erreur:
        rest_ok[nom] = False
        impossibles.append(f"{nom} ({erreur})")
print(f"   {sum(rest_ok.values())}/{len(noms)} couches avec le lien configuré ({repares} réparées par ce script)")


# ------------------------------------------------------------------ 2. WMS 1.1.1 et 1.3.0
def local(tag):
    return tag.split("}")[-1]


def analyser(contenu):
    racine = ET.fromstring(contenu)
    sortie = {}
    for el in racine.iter():
        if local(el.tag) != "Layer":
            continue
        nom = next((c.text for c in el if local(c.tag) == "Name"), None)
        if not nom or not nom.startswith(f"{WS}:"):
            continue
        liens = []
        for c in el:
            if local(c.tag) == "MetadataURL":
                liens.append((c.get("type"), next((x.get(XLINK) for x in c if local(x.tag) == "OnlineResource"), None)))
        dates = 0
        for c in el:
            if local(c.tag) in ("Extent", "Dimension") and c.get("name") == "time" and c.text:
                dates = len([d for d in c.text.split(",") if d.strip()])
        sortie[nom[len(WS) + 1:]] = dict(liens=liens, dates=dates, attribution=any(local(c.tag) == "Attribution" for c in el))
    return sortie


def lien_ok(infos, nom):
    return any(t in ("ISO19115:2003", "TC211") and h and h.endswith(f"/{nom}.xml") for t, h in infos["liens"])


w111 = analyser(admin.get(f"{BASE}/wms", params=dict(service="WMS", version="1.1.1", request="GetCapabilities"), timeout=300).content)
w130 = analyser(admin.get(f"{BASE}/wms", params=dict(service="WMS", version="1.3.0", request="GetCapabilities"), timeout=300).content)
print(f"\n2. Services WMS (administrateur) : {len(w111)} couches '{WS}' en 1.1.1, {len(w130)} en 1.3.0")

g = requests.get(f"{BASE}/csw", params=dict(service="CSW", version="2.0.2", request="GetRecords", typeNames="csw:Record",
                                            resultType="results", elementSetName="brief", maxRecords=300), timeout=180)
identifiants = set(re.findall(r"<dc:identifier>([^<]+)</dc:identifier>", g.text))

print(f"\n{'Couche':<32}{'REST':>6}{'WMS 1.1.1':>11}{'WMS 1.3.0':>11}{'Attrib.':>9}{'TIME':>7}{'HTTP':>6}{'CSW':>6}")
c = dict(rest=0, w111=0, w130=0, attr=0, time=0, http=0, csw=0)
problemes = []
for nom in noms:
    a, b = w111.get(nom), w130.get(nom)
    iso111 = bool(a) and lien_ok(a, nom)
    iso130 = bool(b) and any(t == "ISO19115:2003" and h and h.endswith(f"/{nom}.xml") for t, h in b["liens"])
    attribution = bool(b) and b["attribution"]
    dates = b["dates"] if b else 0
    try:
        h = requests.get(URL(nom), timeout=60)
        ET.fromstring(h.content)
        http_ok = h.status_code == 200
    except Exception:
        http_ok = False
    csw = any(i.endswith(f":{nom}") or i == nom for i in identifiants)
    c["rest"] += rest_ok[nom]
    c["w111"] += iso111
    c["w130"] += iso130
    c["http"] += http_ok
    c["csw"] += csw
    if nom in ATTRIBUTION:
        c["attr"] += attribution
    if nom.startswith("proj_"):
        c["time"] += dates == 13
    t = f"{dates}/13" if nom.startswith("proj_") else "-"
    ta = ("oui" if attribution else "NON") if nom in ATTRIBUTION else "-"
    print(f"{nom:<32}{'oui' if rest_ok[nom] else 'NON':>6}{'oui' if iso111 else 'NON':>11}{'oui' if iso130 else 'NON':>11}"
          f"{ta:>9}{t:>7}{'oui' if http_ok else 'NON':>6}{'oui' if csw else 'NON':>6}")
    if not (rest_ok[nom] and iso130 and http_ok):
        problemes.append(nom)

n = len(noms)
print(f"\nLiens configurés (REST)                 : {c['rest']}/{n}")
print(f"Liens ISO dans le WMS 1.1.1 (TC211)     : {c['w111']}/{n}")
print(f"Liens ISO dans le WMS 1.3.0 (ISO19115)  : {c['w130']}/{n}")
print(f"Attributions                            : {c['attr']}/{len(ATTRIBUTION & set(noms))}")
print(f"Mosaïques avec 13 dates TIME            : {c['time']}/6")
print(f"Fiches servies par HTTP                 : {c['http']}/{n}")
print(f"Couches retrouvées dans le catalogue CSW: {c['csw']}/{n}")
if impossibles:
    print("\nErreurs REST :", "; ".join(impossibles))
print("\nTout est en place." if not problemes else "\nPoints à vérifier : " + ", ".join(problemes))
print(f"\nPour une capture : {BASE}/wms?service=WMS&version=1.3.0&request=GetCapabilities  (cherche ISO19115:2003)")