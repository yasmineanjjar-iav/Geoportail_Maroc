"""Étape 18a : séries annuelles (pluie totale en mm, température moyenne en °C) du jeu NEX-GDDP-CMIP6 sur le rectangle
englobant le Sebou, calculées par Google Earth Engine. Un fichier .npz par modèle, scénario, variable et période de 15 ans
(reprise possible : les fichiers déjà téléchargés ne sont pas redemandés)."""
import io
import time
from pathlib import Path

import ee
import numpy as np
import requests

RACINE = Path(__file__).resolve().parents[2]
DOSSIER = RACINE / "data" / "raw" / "climat" / "gddp"
DOSSIER.mkdir(parents=True, exist_ok=True)

OUEST, SUD, EST, NORD, PAS = -7.0, 32.75, -3.5, 35.5, 0.25      # bords alignés sur la grille native de 0,25 degré
SOUHAITES = ["ACCESS-CM2", "MPI-ESM1-2-HR", "MRI-ESM2-0", "IPSL-CM6A-LR", "CNRM-CM6-1", "EC-Earth3"]
N_MODELES = 3
SERIES = {"historical": (1985, 2014), "ssp245": (2015, 2100), "ssp585": (2015, 2100)}
VARIABLES = ("pr", "tas")
TAILLE = 15                                                       # années par requête

projet = input("Identifiant de ton projet Earth Engine / Google Cloud (par exemple ee-prenom) : ").strip()
try:
    ee.Initialize(project=projet)
except Exception as erreur:
    raise SystemExit(f"Initialisation d'Earth Engine impossible : {erreur}")

col = ee.ImageCollection("NASA/GDDP-CMIP6")
dispo = sorted(col.filter(ee.Filter.eq("scenario", "ssp245")).filter(ee.Filter.eq("year", 2050))
               .filter(ee.Filter.eq("month", 1)).filter(ee.Filter.eq("day", 1)).aggregate_array("model").distinct().getInfo())
print(f"{len(dispo)} modèles disponibles dans la collection")
modeles = [m for m in SOUHAITES if m in dispo][:N_MODELES]
for m in dispo:
    if len(modeles) >= N_MODELES:
        break
    if m not in modeles:
        modeles.append(m)
print("Modèles retenus :", ", ".join(modeles), "\n")

region = ee.Geometry.Rectangle([OUEST, SUD, EST, NORD], "EPSG:4326", False)
transformation = [PAS, 0, OUEST, 0, -PAS, NORD]


def telecharger(modele, scenario, variable, a0, a1):
    fichier = DOSSIER / f"{modele}__{scenario}__{variable}__{a0}_{a1}.npz"
    if fichier.exists():
        return fichier
    c = col.filter(ee.Filter.eq("model", modele)).filter(ee.Filter.eq("scenario", scenario)).select(variable)
    images = []
    for a in range(a0, a1 + 1):
        jours = c.filter(ee.Filter.eq("year", a))
        image = jours.sum().multiply(86400) if variable == "pr" else jours.mean().subtract(273.15)
        images.append(image.rename(f"a{a}"))
    serie = ee.Image.cat(images)
    derniere = None
    for tentative in range(1, 5):
        try:
            url = serie.getDownloadURL({"region": region, "crs": "EPSG:4326", "crs_transform": transformation,
                                        "format": "NPY"})
            reponse = requests.get(url, timeout=1200)
            reponse.raise_for_status()
            tableau = np.load(io.BytesIO(reponse.content))
            donnees = np.stack([tableau[f"a{a}"] for a in range(a0, a1 + 1)]).astype("float32")
            np.savez_compressed(fichier, donnees=donnees, annees=np.arange(a0, a1 + 1))
            return fichier
        except Exception as erreur:
            derniere = erreur
            print(f"     échec (tentative {tentative}/4) : {str(erreur)[:250]}", flush=True)
            time.sleep(15 * tentative)
    raise SystemExit(f"Téléchargement impossible : {derniere}")


total = sum(len(range(a0, a1 + 1, TAILLE)) for a0, a1 in SERIES.values()) * len(VARIABLES) * len(modeles)
fait = 0
debut = time.time()
for modele in modeles:
    for scenario, (debut_p, fin_p) in SERIES.items():
        for variable in VARIABLES:
            for a0 in range(debut_p, fin_p + 1, TAILLE):
                a1 = min(a0 + TAILLE - 1, fin_p)
                fait += 1
                existait = (DOSSIER / f"{modele}__{scenario}__{variable}__{a0}_{a1}.npz").exists()
                fichier = telecharger(modele, scenario, variable, a0, a1)
                d = np.load(fichier)["donnees"]
                valides = d[np.isfinite(d) & (d != 0)]
                etat = "déjà présent" if existait else f"{(time.time() - debut) / 60:.1f} min écoulées"
                print(f"[{fait}/{total}] {modele} {scenario} {variable} {a0}-{a1} : forme {d.shape[1:]}, "
                      f"moyenne {valides.mean():.1f} ({etat})", flush=True)
print(f"\nTerminé : fichiers dans {DOSSIER}")