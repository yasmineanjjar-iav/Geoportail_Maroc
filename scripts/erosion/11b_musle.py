"""Étape 11b : MUSLE (Williams 1975) par sous-bassin, jour par jour, avec les pluies quotidiennes NASA POWER (2015-2024)
mises à l'échelle sur la pluie annuelle WorldClim. Ruissellement par SCS-CN, débit de pointe par la formule rationnelle
modifiée de SWAT."""
import json
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import requests
from scipy.stats import spearmanr

RACINE = Path(__file__).resolve().parents[2]
ENTREE = RACINE / "data" / "processed" / "erosion" / "musle" / "sousbassins_attributs.gpkg"
SORTIE = RACINE / "data" / "processed" / "erosion" / "musle"
POWER_DIR = RACINE / "data" / "raw" / "climat" / "power"
POWER_DIR.mkdir(parents=True, exist_ok=True)

URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
DEBUT, FIN, N_ANS = "20150101", "20241231", 10
PAS_LAT, PAS_LON = 0.5, 0.625        # grille native des pluies NASA POWER
CN_COLS = [f"cn_{j:02d}" for j in range(24)]
CN_TABLE = {10: (36, 60, 73, 79), 20: (35, 56, 70, 77), 30: (49, 69, 79, 84),
            40: (65, 76, 84, 88), 60: (77, 86, 91, 94), 90: (30, 55, 70, 77)}
CN_VAL = np.array([CN_TABLE[c][g] for c in (10, 20, 30, 40, 60, 90) for g in range(4)], dtype="float64")

# Configurations testées : (rapport Ia/S, fraction alpha_0,5 de la pluie tombée en 30 minutes)
CONFIGS = {"base": (0.20, 0.20), "ia005": (0.05, 0.20), "alpha04": (0.20, 0.40)}

bassins = gpd.read_file(ENTREE)
n = len(bassins)
points = bassins.to_crs(4326).representative_point()
bassins["lat_c"] = np.round(points.y.values / PAS_LAT) * PAS_LAT
bassins["lon_c"] = np.round(points.x.values / PAS_LON) * PAS_LON
cellules = sorted({(a, b) for a, b in zip(bassins["lat_c"], bassins["lon_c"])})
print(f"{n} sous-bassins, {len(cellules)} cellules de pluie NASA POWER à récupérer", flush=True)


def charger_cellule(lat, lon):
    fichier = POWER_DIR / f"power_{lat:.3f}_{lon:.3f}.json"
    if fichier.exists():
        serie = json.loads(fichier.read_text())
    else:
        params = dict(parameters="PRECTOTCORR", community="AG", longitude=lon, latitude=lat,
                      start=DEBUT, end=FIN, format="JSON")
        serie = None
        for tentative in range(1, 5):
            try:
                reponse = requests.get(URL, params=params, timeout=180)
                reponse.raise_for_status()
                serie = reponse.json()["properties"]["parameter"]["PRECTOTCORR"]
                fichier.write_text(json.dumps(serie))
                break
            except Exception as erreur:
                print(f"   échec (tentative {tentative}/4) : {erreur}", flush=True)
                time.sleep(10 * tentative)
        if serie is None:
            raise SystemExit("Impossible de récupérer les pluies NASA POWER : vérifie ta connexion puis relance le script.")
        time.sleep(1)
    valeurs = np.array([serie[jour] for jour in sorted(serie)], dtype="float64")
    valeurs[valeurs < 0] = 0.0          # -999 = valeur manquante
    return valeurs


pluies = {}
for i, (lat, lon) in enumerate(cellules, start=1):
    print(f"[{i}/{len(cellules)}] cellule {lat:.1f}, {lon:.3f}", flush=True)
    pluies[(lat, lon)] = charger_cellule(lat, lon)
n_jours = min(len(s) for s in pluies.values())
print(f"{n_jours} jours de pluie par cellule (environ {n_jours / 365.25:.1f} ans)", flush=True)


def simuler(pluie_j, fractions, surface_km2, tc_h, klsc_us, ia_s, alpha05):
    s = 25400.0 / CN_VAL - 254.0                                    # rétention maximale (mm) pour chaque CN
    p = pluie_j[:, None]
    excedent = np.maximum(p - ia_s * s[None, :], 0.0)
    q_cn = excedent ** 2 / (p + (1.0 - ia_s) * s[None, :])
    q = (q_cn * fractions[None, :]).sum(axis=1)                    # ruissellement journalier moyen (mm)
    alpha_tc = np.clip(1.0 - np.exp(2.0 * tc_h * np.log(1.0 - alpha05)), 0.0, 1.0)
    q_pointe = alpha_tc * q * surface_km2 / (3.6 * tc_h)           # m3/s
    surface_ha = surface_km2 * 100.0
    sed = 11.8 * (q * q_pointe * surface_ha) ** 0.56 * klsc_us      # tonnes par jour
    return sed.sum() / N_ANS / surface_ha, q.sum() / N_ANS         # t/ha/an, ruissellement annuel (mm)


resultats = {nom: np.full(n, np.nan) for nom in CONFIGS}
q_annuel, facteur_echelle, tc_liste, pluie_power = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
for i in range(n):
    ligne = bassins.iloc[i]
    if not np.isfinite(ligne["KLSC_us"]) or not np.isfinite(ligne["pluie_mm"]):
        continue
    serie = pluies[(ligne["lat_c"], ligne["lon_c"])][:n_jours]
    moyenne_annuelle = serie.sum() / (n_jours / 365.25)
    f = ligne["pluie_mm"] / moyenne_annuelle
    facteur_echelle[i], pluie_power[i] = f, moyenne_annuelle
    pluie_j = serie * f
    longueur_m = max(ligne["longueur_km"], 0.5) * 1000.0
    pente = max((ligne["relief_m"] if np.isfinite(ligne["relief_m"]) else 50.0) / longueur_m, 0.005)
    tc_h = float(np.clip(0.0195 * longueur_m ** 0.77 * pente ** -0.385 / 60.0, 0.5, 72.0))     # Kirpich
    tc_liste[i] = tc_h
    fractions = ligne[CN_COLS].values.astype("float64")
    for nom, (ia_s, alpha05) in CONFIGS.items():
        t_ha, q_an = simuler(pluie_j, fractions, ligne["surface_km2"], tc_h, ligne["KLSC_us"], ia_s, alpha05)
        resultats[nom][i] = t_ha
        if nom == "base":
            q_annuel[i] = q_an

bassins["facteur_echelle"] = facteur_echelle
bassins["pluie_power_mm"] = pluie_power
bassins["tc_h"] = tc_liste
bassins["q_annuel_mm"] = q_annuel
bassins["musle_t_ha_an"] = resultats["base"]
bassins["musle_ia005_t_ha_an"] = resultats["ia005"]
bassins["musle_alpha04_t_ha_an"] = resultats["alpha04"]
bassins = bassins.drop(columns=["lat_c", "lon_c"] + CN_COLS)
bassins.to_file(SORTIE / "erosion_musle_sousbassins.gpkg", driver="GPKG", layer="erosion_sousbassins")
bassins.drop(columns="geometry").to_csv(SORTIE / "erosion_musle_sousbassins.csv", index=False, sep=";", decimal=",")

# --- Résumé ---
ok = bassins["musle_t_ha_an"].notna()
surface = bassins.loc[ok, "surface_km2"]
print(f"\nFacteur d'échelle de la pluie : de {bassins['facteur_echelle'].min():.2f} à {bassins['facteur_echelle'].max():.2f}")
print(f"Temps de concentration : de {bassins['tc_h'].min():.1f} à {bassins['tc_h'].max():.1f} h")
print(f"Ruissellement annuel moyen : {np.average(bassins.loc[ok, 'q_annuel_mm'], weights=surface):.0f} mm "
      f"(pluie moyenne {np.average(bassins.loc[ok, 'pluie_mm'], weights=surface):.0f} mm)")
print("\nMUSLE (t/ha/an), moyenne pondérée par la surface :")
for nom, colonne in (("base", "musle_t_ha_an"), ("Ia = 0,05 S", "musle_ia005_t_ha_an"), ("alpha_0,5 = 0,4", "musle_alpha04_t_ha_an")):
    moy = np.average(bassins.loc[ok, colonne], weights=surface)
    total = (bassins.loc[ok, colonne] * bassins.loc[ok, "surface_km2"] * 100).sum() / 1e6
    print(f"  {nom:<18}{moy:7.1f} t/ha/an   perte totale {total:7.1f} Mt/an   "
          f"(sous-bassins : de {bassins[colonne].min():.1f} à {bassins[colonne].max():.1f})")
print("\nCorrélation de Spearman entre sous-bassins :")
paires = (("MUSLE", "RUSLE", "musle_t_ha_an", "rusle_t_ha_an"), ("MUSLE", "Gavrilović", "musle_t_ha_an", "gav_t_ha_an"),
          ("RUSLE", "Gavrilović", "rusle_t_ha_an", "gav_t_ha_an"))
for a, b, ca, cb in paires:
    masque = bassins[ca].notna() & bassins[cb].notna()
    print(f"  {a} / {b} : {spearmanr(bassins.loc[masque, ca], bassins.loc[masque, cb])[0]:.2f}")