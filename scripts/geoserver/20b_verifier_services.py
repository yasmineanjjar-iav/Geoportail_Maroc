"""Étape 20b : vérifie par le WMS global de GeoServer les liens de métadonnées ISO 19115, les attributions et la dimension TIME,
lit les fiches par HTTP et contrôle la présence des couches dans le catalogue CSW. Aucun mot de passe nécessaire."""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

BASE = "http://localhost:8080/geoserver"
WS = "geoportail"
XLINK = "{http://www.w3.org/1999/xlink}href"
RACINE = Path(__file__).resolve().parents[2]
XML_DIR = RACINE / "geoserver" / "metadata_iso"
noms = sorted(f.stem for f in XML_DIR.glob("*.xml"))
if not noms:
    sys.exit(f"Aucune fiche dans {XML_DIR} : lance d'abord 20_metadonnees_iso19115.py")
ATTRIBUTION = {"facteur_R", "facteur_K", "ndvi_moyen_2025", "occupation_sol_2021", "mnt_altitude_m", "agb_methode2_rf",
               "agb_methode1_ndvi", "agb_cci_reference"} | {n for n in noms if n.startswith("proj_")}

try:
    r = requests.get(f"{BASE}/wms", params=dict(service="WMS", version="1.1.1", request="GetCapabilities"), timeout=300)
except requests.ConnectionError:
    sys.exit("GeoServer ne répond pas sur localhost:8080 : lance-le puis relance le script.")
racine = ET.fromstring(r.content)
couches = {}
for c in racine.iter("Layer"):
    n = c.findtext("Name")
    if n and n.startswith(f"{WS}:"):
        couches[n[len(WS) + 1:]] = c
print(f"{len(couches)} couches de l'espace de travail '{WS}' dans le WMS global ({len(noms)} fiches ISO attendues)\n")

print(f"{'Couche':<32}{'Lien ISO':>10}{'Attribution':>13}{'Dates TIME':>12}{'Fiche HTTP':>12}")
n_iso = n_attr = n_http = n_time = 0
problemes = []
for nom in noms:
    c = couches.get(nom)
    if c is None:
        print(f"{nom:<32}ABSENTE du WMS")
        problemes.append(f"{nom} absente")
        continue
    iso = False
    for m in c.findall("MetadataURL"):
        ressource = m.find("OnlineResource")
        href = ressource.get(XLINK, "") if ressource is not None else ""
        if m.get("type") == "ISO19115:2003" and href.endswith(f"/{nom}.xml"):
            iso = True
    attribution = c.find("Attribution/Title") is not None
    dates = "-"
    if nom.startswith("proj_"):
        extension = next((e for e in c.findall("Extent") if e.get("name") == "time"), None)
        n = len([d for d in (extension.text or "").split(",") if d.strip()]) if extension is not None else 0
        dates = f"{n}/13"
        n_time += n == 13
        if n != 13:
            problemes.append(f"{nom} : {n} dates TIME")
    h = requests.get(f"{BASE}/www/metadata/{nom}.xml", timeout=60)
    try:
        ET.fromstring(h.content)
        http_ok = h.status_code == 200
    except ET.ParseError:
        http_ok = False
    n_iso += iso
    n_attr += attribution if nom in ATTRIBUTION else 0
    n_http += http_ok
    if not iso:
        problemes.append(f"{nom} : pas de lien ISO19115:2003")
    if nom in ATTRIBUTION and not attribution:
        problemes.append(f"{nom} : pas d'attribution")
    if not http_ok:
        problemes.append(f"{nom} : fiche non servie par HTTP")
    print(f"{nom:<32}{'oui' if iso else 'NON':>10}{('oui' if attribution else 'NON') if nom in ATTRIBUTION else '-':>13}"
          f"{dates:>12}{'oui' if http_ok else 'NON':>12}")

g = requests.get(f"{BASE}/csw", params=dict(service="CSW", version="2.0.2", request="GetRecords", typeNames="csw:Record",
                                            resultType="results", elementSetName="brief", maxRecords=200), timeout=180)
identifiants = set(re.findall(r"<dc:identifier>([^<]+)</dc:identifier>", g.text))
n_csw = sum(any(i.endswith(f":{n}") or i == n for i in identifiants) for n in noms)
total = re.search(r'numberOfRecordsMatched="(\d+)"', g.text)

print(f"\nLiens ISO19115:2003 dans le WMS : {n_iso}/{len(noms)}")
print(f"Attributions : {n_attr}/{len(ATTRIBUTION & set(noms))}")
print(f"Mosaïques avec 13 dates TIME : {n_time}/6")
print(f"Fiches servies par HTTP : {n_http}/{len(noms)}")
print(f"Couches retrouvées dans le catalogue CSW : {n_csw}/{len(noms)} (le catalogue contient {total.group(1) if total else '?'} enregistrements)")
print("\nTout est en place." if not problemes else "\nPoints à vérifier :\n  " + "\n  ".join(problemes))