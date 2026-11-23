"""Étape 16c : teste les règles de sécurité par couche (posées dans l'interface de GeoServer) avec trois profils :
anonyme, analyste et administrateur. Les mots de passe sont demandés à l'exécution."""
import getpass
import re
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wps_outils as w  # noqa: E402

BASE, WS = w.BASE, w.WS
BBOX = "-6.7755,33.0144,-3.7731,35.1483"

mdp_admin = getpass.getpass("Mot de passe de l'utilisateur 'admin' de GeoServer : ")
mdp_analyste = getpass.getpass("Mot de passe de l'utilisateur 'analyste' : ")
admin = requests.Session()
admin.auth = ("admin", mdp_admin)
analyste = requests.Session()
analyste.auth = ("analyste", mdp_analyste)
anonyme = requests.Session()

# Vérification des comptes : /rest/about/version.xml est réservé à l'administrateur
code_admin = admin.get(f"{BASE}/rest/about/version.xml", timeout=60).status_code
code_analyste = analyste.get(f"{BASE}/rest/about/version.xml", timeout=60).status_code
print(f"Compte admin : {'valide' if code_admin == 200 else 'MOT DE PASSE REFUSÉ (' + str(code_admin) + ')'}")
if code_analyste == 403:
    print("Compte analyste : valide (connecté, sans droit d'administration)")
elif code_analyste == 401:
    sys.exit("Compte analyste : REFUSÉ (nom ou mot de passe incorrect). Crée l'utilisateur 'analyste' dans l'interface "
             "(Sécurité > Utilisateurs, Groupes, Rôles) puis relance.")
else:
    print(f"Compte analyste : code {code_analyste} (inattendu)")
if code_admin != 200:
    sys.exit("Relance avec le bon mot de passe de l'administrateur.")

regles = admin.get(f"{BASE}/rest/security/acl/layers.json", timeout=60).json()
print(f"\nRègles de sécurité des couches lues dans GeoServer ({len(regles)}) :")
for cle, valeur in sorted(regles.items()):
    print(f"  {cle:<36}{valeur}")
if not regles:
    print("  (aucune : pose les règles dans Sécurité > Données, voir les consignes)")


def visibles(s):
    t = s.get(f"{BASE}/wms", params=dict(service="WMS", version="1.1.1", request="GetCapabilities"), timeout=120).text
    return sorted(set(re.findall(rf"<Name>{WS}:([^<]+)</Name>", t)))


def carte_ok(s, couche):
    r = s.get(f"{BASE}/wms", params=dict(service="WMS", version="1.1.1", request="GetMap", layers=f"{WS}:{couche}",
                                          styles="", srs="EPSG:4326", bbox=BBOX, width=200, height=142,
                                          format="image/png"), timeout=120)
    return r.headers.get("Content-Type", "").startswith("image/png")


def tuile_ok(s, couche):
    r = s.get(f"{BASE}/gwc/service/wmts", params=dict(service="WMTS", request="GetTile", version="1.0.0",
                                                       layer=f"{WS}:{couche}", style="", tilematrixset="EPSG:4326",
                                                       tilematrix="EPSG:4326:8", tilerow=79, tilecol=248,
                                                       format="image/png"), timeout=120)
    return r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image/")


def wfs_ok(s):
    r = s.get(f"{BASE}/wfs", params=dict(service="WFS", version="1.1.0", request="GetFeature",
                                          typeName=f"{WS}:erosion_sousbassins", outputFormat="application/json",
                                          maxFeatures=1), timeout=120)
    try:
        return len(r.json()["features"]) == 1
    except Exception:
        return False


def wps_ok(s, couche):
    try:
        w.zonal_stats(couche, filtre_cql="id=20", session=s)
        return True
    except Exception:
        return False


profils = (("anonyme", anonyme), ("analyste", analyste), ("admin", admin))
tests = [
    ("Couches visibles (WMS)", lambda s: str(len(visibles(s)))),
    ("Carte erosion_rusle_classes", lambda s: "OK" if carte_ok(s, "erosion_rusle_classes") else "refusée"),
    ("Carte facteur_LS", lambda s: "OK" if carte_ok(s, "facteur_LS") else "refusée"),
    ("Tuile WMTS facteur_R", lambda s: "OK" if tuile_ok(s, "facteur_R") else "refusée"),
    ("Tuile WMTS erosion_rusle_classes", lambda s: "OK" if tuile_ok(s, "erosion_rusle_classes") else "refusée"),
    ("WFS sous-bassins", lambda s: "OK" if wfs_ok(s) else "refusé"),
    ("WPS erosion_rusle_t_ha_an", lambda s: "OK" if wps_ok(s, "erosion_rusle_t_ha_an") else "refusé"),
    ("WPS facteur_LS", lambda s: "OK" if wps_ok(s, "facteur_LS") else "refusé"),
]
print(f"\n{'Test':<32}" + "".join(f"{nom:>12}" for nom, _ in profils))
for nom_test, fonction in tests:
    print(f"{nom_test:<32}" + "".join(f"{fonction(s):>12}" for _, s in profils), flush=True)
print("\nAttendu : anonyme 7 couches visibles, analyste et admin 12 ; les lignes facteur_* refusées à l'anonyme seulement.")