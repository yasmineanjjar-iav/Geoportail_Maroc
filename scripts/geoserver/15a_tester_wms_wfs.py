"""Étape 15a : teste l'information au clic (WMS GetFeatureInfo) et des requêtes WFS avec filtres CQL
sur les couches publiées dans GeoServer (espace de travail geoportail)."""
import time
from pathlib import Path

import pandas as pd
import requests

BASE = "http://localhost:8080/geoserver"
WS = "geoportail"
VECTEUR = "erosion_sousbassins"
POINT = (-5.0, 34.2)      # longitude, latitude d'un point situé dans le bassin du Sebou
TAB = Path(__file__).resolve().parents[2] / "docs" / "rapport" / "tableaux"
TAB.mkdir(parents=True, exist_ok=True)
lecture = requests.Session()

COUCHES = [("erosion_rusle_t_ha_an", "t/ha/an"), ("erosion_rusle_classes", "classe 1 à 5"),
           ("erosion_gavrilovic_m3_km2_an", "m3/km2/an"), ("erosion_gavrilovic_classes", "classe 1 à 6"),
           ("facteur_R", "MJ mm ha-1 h-1 an-1"), ("facteur_K", "t ha h ha-1 MJ-1 mm-1"), ("facteur_LS", ""),
           ("facteur_C_ndvi", ""), ("ndvi_moyen_2025", ""), ("occupation_sol_2021", "code WorldCover"),
           ("mnt_altitude_m", "m")]


def arrondi(valeur):
    return round(valeur, 4) if isinstance(valeur, float) else valeur


def info(couche):
    lon, lat = POINT
    d = 0.01
    debut = time.perf_counter()
    r = lecture.get(f"{BASE}/{WS}/wms", params=dict(
        service="WMS", version="1.1.1", request="GetFeatureInfo", layers=f"{WS}:{couche}",
        query_layers=f"{WS}:{couche}", styles="", bbox=f"{lon - d},{lat - d},{lon + d},{lat + d}",
        width=101, height=101, srs="EPSG:4326", x=50, y=50, info_format="application/json", feature_count=1),
        timeout=120)
    duree = (time.perf_counter() - debut) * 1000
    try:
        elements = r.json()["features"]
        proprietes = elements[0]["properties"] if elements else {}
    except Exception:
        proprietes = {"erreur": f"{r.status_code} {r.text[:100]!r}"}
    return {k: arrondi(v) for k, v in proprietes.items()}, duree


print(f"INFORMATION AU CLIC (WMS GetFeatureInfo) au point longitude {POINT[0]}, latitude {POINT[1]}\n")
lignes = []
for couche, unite in COUCHES:
    proprietes, duree = info(couche)
    print(f"  {couche:<30}{str(proprietes):<40}{unite:<24}{duree:5.0f} ms")
    lignes.append(dict(test="GetFeatureInfo", couche=couche, resultat=str(proprietes), duree_ms=round(duree)))
proprietes, duree = info(VECTEUR)
cles = ["id", "surf_km2", "pluie_mm", "rusle_tha", "gav_tha", "musle_tha", "cl_rusle", "cl_gav", "cl_musle", "nb_top10"]
print(f"\n  {VECTEUR} (sous-bassin cliqué, {duree:.0f} ms) :")
for cle in cles:
    if cle in proprietes:
        print(f"      {cle:<12}{proprietes[cle]}")
if not proprietes or "erreur" in proprietes:
    print("      ", proprietes)
lignes.append(dict(test="GetFeatureInfo", couche=VECTEUR, resultat=str({c: proprietes.get(c) for c in cles}),
                   duree_ms=round(duree)))

TESTS = [
    ("Sous-bassins du consensus (top 10 d'au moins 2 méthodes)", dict(CQL_FILTER="nb_top10>=2")),
    ("RUSLE > 30 t/ha/an et surface > 500 km2", dict(CQL_FILTER="rusle_tha>30 AND surf_km2>500")),
    ("MUSLE entre 10 et 25 t/ha/an", dict(CQL_FILTER="musle_tha BETWEEN 10 AND 25")),
    ("Sous-bassins 16, 17, 18, 19, 22 et 23", dict(CQL_FILTER="id=16 OR id=17 OR id=18 OR id=19 OR id=22 OR id=23")),
    ("Classe d'érosion RUSLE très forte (5)", dict(CQL_FILTER="cl_rusle=5")),
    ("Rectangle (bbox) autour de Fès", dict(bbox="-5.5,33.8,-4.6,34.4,EPSG:4326")),
]
print("\nREQUÊTES WFS (filtres CQL et BBOX) sur", f"{WS}:{VECTEUR}\n")
for titre, filtre in TESTS:
    params = dict(service="WFS", version="1.1.0", request="GetFeature", typeName=f"{WS}:{VECTEUR}",
                  outputFormat="application/json", propertyName="id,surf_km2,rusle_tha,gav_tha,musle_tha,nb_top10")
    params.update(filtre)
    debut = time.perf_counter()
    r = lecture.get(f"{BASE}/wfs", params=params, timeout=120)
    duree = (time.perf_counter() - debut) * 1000
    try:
        elements = r.json()["features"]
        identifiants = sorted(int(e["properties"]["id"]) for e in elements)
        resultat = f"{len(elements)} sous-bassins : {identifiants}"
    except Exception:
        resultat = f"ÉCHEC {r.status_code} {r.text[:150]!r}"
    print(f"  {titre}\n      filtre : {list(filtre.values())[0]}\n      -> {resultat}  ({duree:.0f} ms)\n")
    lignes.append(dict(test="WFS", couche=titre, resultat=resultat, duree_ms=round(duree)))

pd.DataFrame(lignes).to_csv(TAB / "tests_services_wms_wfs.csv", index=False, sep=";", decimal=",")
print(f"Résultats enregistrés dans {TAB / 'tests_services_wms_wfs.csv'}")