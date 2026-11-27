"""Étape 21a : ré-envoie tous les styles SLD (geoserver/sld) avec les caractères non ASCII écrits en références XML
(&#233; ...), pour corriger les accents des titres et des légendes lus avec le mauvais encodage par GeoServer 2.8."""
import getpass
import re
import sys
from pathlib import Path

import requests

BASE = "http://localhost:8080/geoserver"
SLD_DIR = Path(__file__).resolve().parents[2] / "geoserver" / "sld"
mot_de_passe = getpass.getpass("Mot de passe de l'utilisateur 'admin' de GeoServer : ")
admin = requests.Session()
admin.auth = ("admin", mot_de_passe)
try:
    if admin.get(f"{BASE}/rest/about/version.xml", timeout=60).status_code == 401:
        sys.exit("Mot de passe refusé.")
except requests.ConnectionError:
    sys.exit("GeoServer ne répond pas sur localhost:8080.")

fichiers = sorted(SLD_DIR.glob("*.sld"))
print(f"{len(fichiers)} styles trouvés dans {SLD_DIR}\n")
problemes = []
for f in fichiers:
    nom = f.stem
    corps = f.read_text(encoding="utf-8").encode("ascii", "xmlcharrefreplace")
    r = admin.put(f"{BASE}/rest/styles/{nom}", data=corps,
                  headers={"Content-Type": "application/vnd.ogc.sld+xml; charset=UTF-8"}, timeout=120)
    if r.status_code != 200:
        print(f"  {nom:<30}ÉCHEC {r.status_code} {r.text[:120]} (style absent de GeoServer ?)")
        problemes.append(nom)
        continue
    relu = admin.get(f"{BASE}/rest/styles/{nom}.sld", timeout=60)
    texte = relu.content.decode("utf-8", errors="replace")
    casse = bool(re.search("Ã[©¨ ªÂ]|â€", texte))
    print(f"  {nom:<30}{'accents CASSÉS' if casse else 'OK'}")
    if casse:
        problemes.append(nom)
caps = requests.get(f"{BASE}/wms", params=dict(service="WMS", version="1.1.1", request="GetCapabilities"), timeout=300).text
print(f"\nCaractères 'Ã' restants dans le GetCapabilities : {caps.count('Ã')}")
print("Tous les styles sont corrects." if not problemes and caps.count("Ã") == 0 else "À vérifier : " + ", ".join(problemes))