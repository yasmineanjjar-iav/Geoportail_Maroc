"""Étape 15b : GeoWebCache. Vérification du WMTS, mesure des temps de réponse (WMS direct, tuiles sans cache,
tuiles en cache), mise en cache préalable (seeding) et analyse de l'impact sur les performances."""
import getpass
import random
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import requests

BASE = "http://localhost:8080/geoserver"
UTILISATEUR = "admin"
WS = "geoportail"
COUCHES = ["erosion_rusle_classes", "erosion_gavrilovic_classes", "erosion_sousbassins"]
GRILLE = "EPSG:4326"
BBOX = (-6.7755, 33.0144, -3.7731, 35.1483)      # ouest, sud, est, nord
ZOOMS_TEST = [8, 9, 10, 11]
N_TUILES = 40
ZOOM_SEED = (5, 11)
GWC_DIR = Path(r"C:\ProgramData\Boundless\OpenGeo\geoserver\gwc")
RACINE = Path(__file__).resolve().parents[2]
TAB = RACINE / "docs" / "rapport" / "tableaux"
FIG = RACINE / "docs" / "rapport" / "figures"
TAB.mkdir(parents=True, exist_ok=True)
FIG.mkdir(parents=True, exist_ok=True)
random.seed(42)

try:
    mot_de_passe = getpass.getpass(f"Mot de passe de l'utilisateur '{UTILISATEUR}' de GeoServer : ")
except Exception:
    mot_de_passe = input(f"Mot de passe de l'utilisateur '{UTILISATEUR}' de GeoServer : ")
admin = requests.Session()
admin.auth = (UTILISATEUR, mot_de_passe)
lecture = requests.Session()


def gwc(methode, chemin, **kw):
    kw.setdefault("timeout", 300)
    return admin.request(methode, f"{BASE}/gwc/rest{chemin}", **kw)


# --- 1. Le WMTS annonce-t-il les couches ? ---
try:
    caps = lecture.get(f"{BASE}/gwc/service/wmts", params=dict(REQUEST="GetCapabilities"), timeout=120)
except requests.ConnectionError:
    sys.exit("GeoServer ne répond pas sur localhost:8080 : lance-le puis relance le script.")
print(f"WMTS GetCapabilities : code {caps.status_code}, jeu de grilles {GRILLE} annoncé : {GRILLE in caps.text}")
manquantes = [c for c in COUCHES if f"{WS}:{c}" not in caps.text]
for c in COUCHES:
    print(f"  {c:<32}{'annoncée' if c not in manquantes else 'ABSENTE'}")
if manquantes:
    sys.exit("\nCouches absentes de GeoWebCache. Dans l'interface : Cache de tuiles > Couches cachées > "
             "'Ajouter une nouvelle couche cachée' (ou 'Configure selected layers with caching defaults'), "
             "ajoute-les puis relance le script.")


def attendre(couche, delai_max=3600):
    debut, vu, vide = time.time(), False, 0
    while time.time() - debut < delai_max:
        r = gwc("GET", f"/seed/{WS}:{couche}.json")
        try:
            taches = r.json().get("long-array-array", [])
        except Exception:
            taches = []
        if taches:
            vu, vide = True, 0
            print(f"     {sum(t[0] for t in taches)} tuiles traitées", end="\r", flush=True)
        else:
            vide += 1
            if vide >= 2 and (vu or time.time() - debut > 12):
                break
        time.sleep(3)
    return time.time() - debut


def lancer(couche, type_, zmin, zmax, avec_bornes):
    bornes = (f"<bounds><coords><double>{BBOX[0]}</double><double>{BBOX[1]}</double>"
              f"<double>{BBOX[2]}</double><double>{BBOX[3]}</double></coords></bounds>") if avec_bornes else ""
    xml = (f"<seedRequest><name>{WS}:{couche}</name>{bornes}<gridSetId>{GRILLE}</gridSetId>"
           f"<zoomStart>{zmin}</zoomStart><zoomStop>{zmax}</zoomStop><format>image/png</format>"
           f"<type>{type_}</type><threadCount>2</threadCount></seedRequest>")
    r = gwc("POST", f"/seed/{WS}:{couche}.xml", data=xml.encode("utf-8"), headers={"Content-Type": "text/xml"})
    if r.status_code not in (200, 202):
        print(f"     {type_} : code {r.status_code} {r.text[:200]}")
    return r.status_code in (200, 202)


def vider(couche):
    if lancer(couche, "truncate", 0, 16, False):
        attendre(couche)


def tuiles(n):
    resultat = []
    for _ in range(n):
        z = random.choice(ZOOMS_TEST)
        lon, lat = random.uniform(BBOX[0], BBOX[2]), random.uniform(BBOX[1], BBOX[3])
        taille = 180.0 / 2 ** z
        resultat.append((z, int((lon + 180.0) // taille), int((90.0 - lat) // taille)))
    return resultat


def requete_wms(couche, z, col, row):
    taille = 180.0 / 2 ** z
    minx, maxy = -180.0 + col * taille, 90.0 - row * taille
    return f"{BASE}/{WS}/wms", dict(service="WMS", version="1.1.1", request="GetMap", layers=f"{WS}:{couche}",
                                    styles="", srs=GRILLE, bbox=f"{minx},{maxy - taille},{minx + taille},{maxy}",
                                    width=256, height=256, format="image/png", transparent="true")


def requete_wmts(couche, z, col, row):
    return f"{BASE}/gwc/service/wmts", dict(service="WMTS", request="GetTile", version="1.0.0",
                                            layer=f"{WS}:{couche}", style="", tilematrixset=GRILLE,
                                            tilematrix=f"{GRILLE}:{z}", tilerow=row, tilecol=col, format="image/png")


def mesurer(url, params):
    debut = time.perf_counter()
    try:
        r = lecture.get(url, params=params, timeout=300)
    except Exception:
        return None, False, ""
    duree = (time.perf_counter() - debut) * 1000
    ok = r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image/")
    return duree, ok, r.headers.get("geowebcache-cache-result", "").upper()


resultats = []


def serie(couche, condition, fabrique, liste):
    mesures = [mesurer(*fabrique(couche, *t)) for t in liste]
    durees = sorted(m[0] for m in mesures if m[1] and m[0] is not None)
    if not durees:
        print(f"  {couche:<30}{condition:<34}aucune réponse valide")
        return
    hits = sum(1 for m in mesures if m[2] == "HIT")
    ligne = dict(couche=couche, condition=condition, requetes=len(mesures), reussies=len(durees),
                 part_hit_pct=round(100 * hits / len(mesures)), mediane_ms=round(durees[len(durees) // 2], 1),
                 moyenne_ms=round(sum(durees) / len(durees), 1), p95_ms=round(durees[int(0.95 * (len(durees) - 1))], 1))
    resultats.append(ligne)
    print(f"  {couche:<30}{condition:<34}médiane {ligne['mediane_ms']:7.1f} ms   moyenne {ligne['moyenne_ms']:7.1f} ms   "
          f"HIT {ligne['part_hit_pct']:3d} %")


def taille_cache(couche):
    total = 0
    if GWC_DIR.exists():
        for dossier in GWC_DIR.glob(f"{WS}_{couche}*"):
            total += sum(f.stat().st_size for f in dossier.rglob("*") if f.is_file())
    return total / 1e6


def nombre_tuiles(zmin, zmax):
    total = 0
    for z in range(zmin, zmax + 1):
        t = 180.0 / 2 ** z
        c0, c1 = int((BBOX[0] + 180) // t), int((BBOX[2] + 180) // t)
        r0, r1 = int((90 - BBOX[3]) // t), int((90 - BBOX[1]) // t)
        total += (c1 - c0 + 1) * (r1 - r0 + 1)
    return total


T1, T2 = tuiles(N_TUILES), tuiles(N_TUILES)
semis = []
print("\n--- Phase 1 : sans cache (cache vidé), 40 tuiles aléatoires de zoom 8 à 11 ---")
for couche in COUCHES:
    vider(couche)
    for t in T1[:3]:                                   # échauffement (démarrage de la machine virtuelle)
        mesurer(*requete_wms(couche, *t))
    serie(couche, "WMS direct (sans cache)", requete_wms, T1)
    serie(couche, "WMTS, 1re requête (MISS)", requete_wmts, T1)
    serie(couche, "WMTS, 2e requête (HIT)", requete_wmts, T1)

print("\n--- Phase 2 : seeding (zooms %d à %d) puis nouvelles tuiles ---" % ZOOM_SEED)
for couche in COUCHES:
    vider(couche)
    debut = time.time()
    if lancer(couche, "seed", ZOOM_SEED[0], ZOOM_SEED[1], True):
        attendre(couche)
    duree = time.time() - debut
    n = nombre_tuiles(*ZOOM_SEED)
    semis.append(dict(couche=couche, zoom_min=ZOOM_SEED[0], zoom_max=ZOOM_SEED[1], tuiles_prevues=n,
                      duree_s=round(duree), tuiles_par_s=round(n / max(duree, 1), 1),
                      taille_disque_Mo=round(taille_cache(couche), 1)))
    print(f"  {couche:<30}seeding : {n} tuiles en {duree:.0f} s, {semis[-1]['taille_disque_Mo']} Mo sur disque")
    serie(couche, "WMTS après seeding (HIT)", requete_wmts, T2)

df = pd.DataFrame(resultats)
df.to_csv(TAB / "performance_geowebcache.csv", index=False, sep=";", decimal=",")
pd.DataFrame(semis).to_csv(TAB / "seeding_geowebcache.csv", index=False, sep=";", decimal=",")

print("\n=== SYNTHÈSE (temps en ms pour une tuile de 256 x 256 pixels) ===")
print(df[["couche", "condition", "mediane_ms", "p95_ms", "part_hit_pct"]].to_string(index=False))
for couche in COUCHES:
    sous = df[df["couche"] == couche].set_index("condition")["mediane_ms"]
    if "WMS direct (sans cache)" in sous and "WMTS, 2e requête (HIT)" in sous:
        print(f"Gain du cache pour {couche} : x {sous['WMS direct (sans cache)'] / max(sous['WMTS, 2e requête (HIT)'], 0.1):.1f} "
              f"(médiane {sous['WMS direct (sans cache)']:.0f} ms -> {sous['WMTS, 2e requête (HIT)']:.0f} ms)")

# --- Graphique ---
conditions = ["WMS direct (sans cache)", "WMTS, 1re requête (MISS)", "WMTS, 2e requête (HIT)", "WMTS après seeding (HIT)"]
couleurs = ["#d95f0e", "#fe9929", "#31a354", "#2c7fb8"]
fig, ax = plt.subplots(figsize=(11, 5.5))
largeur = 0.2
for i, (cond, col) in enumerate(zip(conditions, couleurs)):
    valeurs = [float(df[(df["couche"] == c) & (df["condition"] == cond)]["mediane_ms"].iloc[0])
               if not df[(df["couche"] == c) & (df["condition"] == cond)].empty else 0 for c in COUCHES]
    ax.bar([x + (i - 1.5) * largeur for x in range(len(COUCHES))], valeurs, largeur, label=cond, color=col)
ax.set_xticks(range(len(COUCHES)))
ax.set_xticklabels(COUCHES)
ax.set_ylabel("Temps de réponse médian (ms)")
ax.set_title("Impact de GeoWebCache sur le temps de réponse d'une tuile 256 x 256")
ax.legend()
fig.tight_layout()
fig.savefig(FIG / "fig4_performance_geowebcache.png", dpi=200)
print(f"\nTableaux : {TAB}\nFigure   : {FIG / 'fig4_performance_geowebcache.png'}")