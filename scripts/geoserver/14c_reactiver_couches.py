"""Étape 14c : réactive les couches publiées dans GeoServer 2.8 (enabled / advertised) et teste WMS, légende et WFS.
Cause : les mises à jour partielles (titre, résumé, style) remettent à « faux » les options non précisées."""
import getpass
import re
import sys
import time
from pathlib import Path

import requests

BASE = "http://localhost:8080/geoserver"
UTILISATEUR = "admin"
WS = "geoportail"
RASTERS = ["erosion_rusle_t_ha_an", "erosion_rusle_classes", "erosion_gavrilovic_m3_km2_an",
           "erosion_gavrilovic_classes", "facteur_R", "facteur_K", "facteur_LS", "facteur_C_ndvi",
           "ndvi_moyen_2025", "occupation_sol_2021", "mnt_altitude_m"]
VECTEUR = "erosion_sousbassins"
BBOX = "-6.7755,33.0144,-3.7731,35.1483"
FIG = Path(__file__).resolve().parents[2] / "docs" / "rapport" / "figures"
FIG.mkdir(parents=True, exist_ok=True)

try:
    mot_de_passe = getpass.getpass(f"Mot de passe de l'utilisateur '{UTILISATEUR}' de GeoServer : ")
except Exception:
    mot_de_passe = input(f"Mot de passe de l'utilisateur '{UTILISATEUR}' de GeoServer : ")
session = requests.Session()
session.auth = (UTILISATEUR, mot_de_passe)


def api(methode, chemin, **kw):
    kw.setdefault("timeout", 180)
    return session.request(methode, f"{BASE}/rest{chemin}", **kw)


def lire(chemin):
    r = api("GET", chemin)
    if r.status_code != 200:
        return None
    try:
        return r.json()
    except Exception:
        return None


def envoyer(chemin, xml):
    r = api("PUT", chemin, data=xml.encode("utf-8"), headers={"Content-Type": "text/xml"})
    if r.status_code != 200:
        print(f"     PUT {chemin} : code {r.status_code} {r.text[:200]}")
    return r.status_code == 200


try:
    r = api("GET", "/about/version.xml")
except requests.ConnectionError:
    sys.exit("GeoServer ne répond pas sur localhost:8080 : lance-le puis relance le script.")
if r.status_code == 401:
    sys.exit("Mot de passe refusé.")

# --- Espace de noms ---
ns = lire(f"/namespaces/{WS}.json")
if ns is None:
    r = api("POST", "/namespaces", json={"namespace": {"prefix": WS, "uri": f"http://{WS}"}})
    print(f"Espace de noms '{WS}' absent : création (code {r.status_code})")
else:
    print(f"Espace de noms '{WS}' : {ns['namespace'].get('uri')}")

# --- Rasters ---
print("\nRasters (état avant correction : entrepôt / couverture / annoncée / couche) :")
for nom in RASTERS:
    store = lire(f"/workspaces/{WS}/coveragestores/{nom}.json")
    liste = lire(f"/workspaces/{WS}/coveragestores/{nom}/coverages.json")
    try:
        cov_nom = liste["coverages"]["coverage"][0]["name"]
        cov = lire(f"/workspaces/{WS}/coveragestores/{nom}/coverages/{cov_nom}.json")["coverage"]
    except Exception:
        print(f"  {nom:<30}ABSENT")
        continue
    couche = (lire(f"/layers/{WS}:{cov_nom}.json") or {}).get("layer", {})
    st = store["coverageStore"].get("enabled", True) if store else None
    print(f"  {nom:<30}{st} / {cov.get('enabled')} / {cov.get('advertised', 'n/a')} / {couche.get('enabled')}")
    if st is False:
        envoyer(f"/workspaces/{WS}/coveragestores/{nom}", "<coverageStore><enabled>true</enabled></coverageStore>")
    envoyer(f"/workspaces/{WS}/coveragestores/{nom}/coverages/{cov_nom}",
            "<coverage><enabled>true</enabled><advertised>true</advertised></coverage>")
    envoyer(f"/layers/{WS}:{cov_nom}", "<layer><enabled>true</enabled></layer>")

# --- Couche vectorielle ---
print("\nCouche vectorielle :")
store = lire(f"/workspaces/{WS}/datastores/{VECTEUR}.json")
ft = lire(f"/workspaces/{WS}/datastores/{VECTEUR}/featuretypes/{VECTEUR}.json")
couche = (lire(f"/layers/{WS}:{VECTEUR}.json") or {}).get("layer", {})
if store is None or ft is None:
    print("  ABSENTE : le shapefile n'est pas publié (voir le plan B dans l'interface).")
else:
    st = store["dataStore"].get("enabled", True)
    f = ft["featureType"]
    print(f"  état avant : entrepôt {st} / type d'objet {f.get('enabled')} / annoncé {f.get('advertised', 'n/a')} "
          f"/ couche {couche.get('enabled')}")
    if st is False:
        envoyer(f"/workspaces/{WS}/datastores/{VECTEUR}", "<dataStore><enabled>true</enabled></dataStore>")
    envoyer(f"/workspaces/{WS}/datastores/{VECTEUR}/featuretypes/{VECTEUR}",
            "<featureType><enabled>true</enabled><advertised>true</advertised></featureType>")
    envoyer(f"/layers/{WS}:{VECTEUR}", "<layer><enabled>true</enabled></layer>")


# --- Tests ---
def tests():
    echecs = []
    cartes = [("erosion_rusle_classes", "", "test_wms_erosion_rusle_classes.png"),
              ("erosion_gavrilovic_classes", "", "test_wms_erosion_gavrilovic_classes.png"),
              (VECTEUR, "gp_sousbassins_consensus", "test_wms_sousbassins_consensus.png")]
    print("\nCartes WMS :")
    for couche, style, fichier in cartes:
        r = requests.get(f"{BASE}/{WS}/wms", params=dict(
            service="WMS", version="1.1.0", request="GetMap", srs="EPSG:4326", bbox=BBOX, width=800, height=569,
            layers=f"{WS}:{couche}", styles=style, format="image/png"), timeout=300)
        if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image/png"):
            (FIG / fichier).write_bytes(r.content)
            print(f"  {couche:<30}OK ({len(r.content) / 1000:.0f} Ko) -> docs/rapport/figures/{fichier}")
        else:
            texte = re.sub(r"\s+", " ", r.text)[-200:]
            print(f"  {couche:<30}ÉCHEC : {texte}")
            echecs.append(f"carte {couche}")
    r = requests.get(f"{BASE}/{WS}/wms", params=dict(REQUEST="GetLegendGraphic", VERSION="1.0.0", FORMAT="image/png",
                                                      LAYER=f"{WS}:erosion_rusle_classes"), timeout=120)
    legende_ok = r.headers.get("Content-Type", "").startswith("image/png")
    print(f"\nLégende : {'OK' if legende_ok else 'ÉCHEC'} ({r.headers.get('Content-Type')}, {len(r.content)} octets)")
    if not legende_ok:
        echecs.append("légende")
    caps = requests.get(f"{BASE}/wfs", params=dict(service="WFS", version="1.1.0", request="GetCapabilities"),
                        timeout=120).text
    annonces = sorted(set(re.findall(rf"{WS}:[A-Za-z0-9_]+", caps)))
    print(f"WFS : couches annoncées {annonces or 'aucune'}")
    r = requests.get(f"{BASE}/wfs", params=dict(service="WFS", version="1.1.0", request="GetFeature",
                                                 typeName=f"{WS}:{VECTEUR}", outputFormat="application/json",
                                                 CQL_FILTER="nb_top10>=2"), timeout=120)
    try:
        n = len(r.json()["features"])
        print(f"WFS avec filtre CQL nb_top10>=2 : {n} sous-bassins (11 attendus)")
        if n != 11:
            echecs.append("filtre CQL")
    except Exception:
        print(f"WFS : ÉCHEC {re.sub(chr(10), ' ', r.text)[:250]}")
        echecs.append("WFS")
    return echecs


echecs = tests()
if echecs:
    print("\nÉchecs : " + ", ".join(echecs) + "\nRechargement de la configuration de GeoServer puis nouveau test...")
    api("POST", "/reload")
    time.sleep(8)
    echecs = tests()
print("\nTout fonctionne." if not echecs else "\nProblèmes restants : " + ", ".join(echecs))