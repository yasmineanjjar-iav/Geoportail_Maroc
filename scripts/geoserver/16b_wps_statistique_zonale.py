"""Étape 16b : statistique zonale par WPS : tests et comparaison avec les statistiques Python (étape 11a)."""
import sys
import time
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wps_outils as w  # noqa: E402

TAB = Path(__file__).resolve().parents[2] / "docs" / "rapport" / "tableaux"
TAB.mkdir(parents=True, exist_ok=True)

print("TEST 1 : statistiques du sous-bassin n° 20 par WPS (raster ramené à environ 300 m)\n")
for couche, unite in (("erosion_rusle_t_ha_an", "t/ha/an"), ("erosion_gavrilovic_m3_km2_an", "m3/km2/an"),
                      ("mnt_altitude_m", "m")):
    debut = time.perf_counter()
    try:
        p = w.zonal_stats(couche, filtre_cql="id=20")[0]
        print(f"  {couche:<30}pixels {float(p['count']):>6.0f}  min {float(p['min']):>9.2f}  max {float(p['max']):>9.2f}  "
              f"moyenne {float(p['avg']):>9.2f} {unite}  ({time.perf_counter() - debut:.1f} s)")
    except Exception as erreur:
        print(f"  {couche:<30}ÉCHEC : {erreur}")

print("\nTEST 2 : érosion RUSLE moyenne des 41 sous-bassins, WPS contre statistiques Python (30 m)\n")
r = requests.get(f"{w.BASE}/wfs", params=dict(service="WFS", version="1.1.0", request="GetFeature",
                                               typeName=f"{w.WS}:erosion_sousbassins", outputFormat="application/json",
                                               propertyName="id,surf_km2,rusle_tha"), timeout=120)
reference = {int(f["properties"]["id"]): f["properties"] for f in r.json()["features"]}
lignes = []
for i in sorted(reference)[::2]:
    try:
        p = w.zonal_stats("erosion_rusle_t_ha_an", filtre_cql=f"id={i}")[0]
    except Exception as erreur:
        print(f"  sous-bassin {i} : ÉCHEC {erreur}")
        continue
    lignes.append(dict(id=i, surf_km2=reference[i]["surf_km2"], rusle_python_t_ha_an=reference[i]["rusle_tha"],
                       rusle_wps_t_ha_an=float(p["avg"]), pixels=float(p["count"]), min_wps=float(p["min"]),
                       max_wps=float(p["max"])))
    if i % 10 == 0:
        print(f"  {i} sous-bassins traités", flush=True)
df = pd.DataFrame(lignes)
if df.empty:
    sys.exit("Aucun résultat : le WPS ne fonctionne pas, envoie-moi les messages ci-dessus.")
df["ecart_pct"] = 100 * (df["rusle_wps_t_ha_an"] - df["rusle_python_t_ha_an"]) / df["rusle_python_t_ha_an"]
df.round(3).to_csv(TAB / "wps_statistiques_sousbassins.csv", index=False, sep=";", decimal=",")
print(f"\n  {len(df)} sous-bassins comparés")
print(f"  corrélation de Pearson : {df['rusle_wps_t_ha_an'].corr(df['rusle_python_t_ha_an']):.3f}   "
      f"de Spearman : {df['rusle_wps_t_ha_an'].corr(df['rusle_python_t_ha_an'], method='spearman'):.3f}")
print(f"  écart relatif moyen : {df['ecart_pct'].mean():.1f} %   écart absolu médian : {df['ecart_pct'].abs().median():.1f} %"
      f"   écart maximal : {df['ecart_pct'].abs().max():.1f} %")
if (df["min_wps"] < -1000).any():
    print("  ATTENTION : des valeurs 'sans données' (-9999) ont été comptées dans les statistiques.")

print("\nTEST 3 : zone fournie directement en GeoJSON (rectangle autour de Fès)\n")
zone = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"nom": "test"},
        "geometry": {"type": "Polygon", "coordinates": [[[-5.2, 33.9], [-4.8, 33.9], [-4.8, 34.2],
                                                          [-5.2, 34.2], [-5.2, 33.9]]]}}]}
try:
    p = w.zonal_stats("erosion_rusle_t_ha_an", geojson=zone)[0]
    print(f"  OK : pixels {float(p['count']):.0f}, moyenne {float(p['avg']):.2f} t/ha/an, max {float(p['max']):.1f}")
except Exception as erreur:
    print(f"  Non accepté par ce GeoServer : {erreur}")
print(f"\nTableau enregistré : {TAB / 'wps_statistiques_sousbassins.csv'}")