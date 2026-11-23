"""Étape 16a : diagnostic du WPS (processus disponibles) et de l'API de sécurité du GeoServer."""
import getpass
import re

import requests

BASE = "http://localhost:8080/geoserver"
mot_de_passe = getpass.getpass("Mot de passe de l'utilisateur 'admin' de GeoServer : ")
admin = requests.Session()
admin.auth = ("admin", mot_de_passe)

r = requests.get(f"{BASE}/wps", params=dict(service="WPS", version="1.0.0", request="GetCapabilities"), timeout=120)
identifiants = re.findall(r"<ows:Identifier>([^<]+)</ows:Identifier>", r.text)
print(f"WPS : code {r.status_code}, {len(identifiants)} processus")
motif = r"Zonal|Stat|Aggregate|Histogram|Clip|Crop|Bounds|Intersect|Area|Union|Contour|PolygonExtraction|Reproject"
interessants = sorted(i for i in identifiants if re.search(motif, i))
print("Processus intéressants :")
for i in interessants:
    print("  ", i)

for processus in ("ras:RasterZonalStatistics",):
    r = requests.get(f"{BASE}/wps", params=dict(service="WPS", version="1.0.0", request="DescribeProcess",
                                                 identifier=processus), timeout=120)
    if "ProcessDescription" in r.text:
        champs = re.findall(r"<ows:Identifier>([^<]+)</ows:Identifier>", r.text)
        print(f"\n{processus} : disponible. Entrées et sorties : {champs[1:]}")
        print("   formats :", sorted(set(re.findall(r"<MimeType>([^<]+)</MimeType>", r.text)))[:8])
    else:
        print(f"\n{processus} : NON disponible ({r.status_code})")

print("\nAPI de sécurité (code HTTP) :")
for chemin in ("/security/acl/layers.json", "/security/acl/services.json", "/security/acl/catalog.json",
               "/security/roles.json", "/security/usergroup/users.json"):
    r = admin.get(f"{BASE}/rest{chemin}", timeout=60)
    print(f"  {chemin:<36}{r.status_code}  {r.text[:110]!r}")