"""Étape 15c : GeoWebCache dans la grille Web Mercator (EPSG:900913), celle du géoportail (OpenLayers, EPSG:3857).
MODE = "vider" : supprime les tuiles de cette grille (pour montrer un premier accès sans cache, MISS) ;
MODE = "seed"  : calcule à l'avance les tuiles des zooms 5 à 12 sur le bassin du Sebou."""
import getpass
import math
import sys
import time

import requests

MODE = "seed"                 # à changer en "seed" pour le précalcul
BASE = "http://localhost:8080/geoserver"
WS = "geoportail"
GRILLE = "EPSG:900913"
COUCHES = ["erosion_rusle_classes", "erosion_gavrilovic_classes", "agb_methode2_classes", "occupation_sol_2021"]
LON0, LAT0, LON1, LAT1 = -7.0, 32.8, -3.5, 35.4
ZOOM = (5, 12)
DEMI = 20037508.342789244
RAYON = 6378137.0


def mercator(lon, lat):
    return lon * DEMI / 180.0, math.log(math.tan((90.0 + lat) * math.pi / 360.0)) * RAYON


def tuile(z, lon, lat):
    x, y = mercator(lon, lat)
    t = 2 * DEMI / 2 ** z
    return int((x + DEMI) // t), int((DEMI - y) // t)


def nombre_tuiles(zmin, zmax):
    x0, y0 = mercator(LON0, LAT0)
    x1, y1 = mercator(LON1, LAT1)
    total = 0
    for z in range(zmin, zmax + 1):
        t = 2 * DEMI / 2 ** z
        c0, c1 = int((x0 + DEMI) // t), int((x1 + DEMI) // t)
        r0, r1 = int((DEMI - y1) // t), int((DEMI - y0) // t)
        total += (c1 - c0 + 1) * (r1 - r0 + 1)
    return total


mot_de_passe = getpass.getpass("Mot de passe de l'utilisateur 'admin' de GeoServer : ")
admin = requests.Session()
admin.auth = ("admin", mot_de_passe)


def gwc(methode, chemin, **kw):
    kw.setdefault("timeout", 300)
    return admin.request(methode, f"{BASE}/gwc/rest{chemin}", **kw)


try:
    r = gwc("GET", f"/seed/{WS}:{COUCHES[0]}.json")
except requests.ConnectionError:
    sys.exit("GeoServer ne répond pas sur localhost:8080 : lance-le puis relance le script.")
if r.status_code == 401:
    sys.exit("Mot de passe refusé.")


def attendre(couche, delai_max=3600):
    debut, vu, vide = time.time(), False, 0
    while time.time() - debut < delai_max:
        try:
            taches = gwc("GET", f"/seed/{WS}:{couche}.json").json().get("long-array-array", [])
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
    bornes = ""
    if avec_bornes:
        x0, y0 = mercator(LON0, LAT0)
        x1, y1 = mercator(LON1, LAT1)
        bornes = (f"<bounds><coords><double>{x0}</double><double>{y0}</double><double>{x1}</double>"
                  f"<double>{y1}</double></coords></bounds>")
    xml = (f"<seedRequest><name>{WS}:{couche}</name>{bornes}<gridSetId>{GRILLE}</gridSetId><zoomStart>{zmin}</zoomStart>"
           f"<zoomStop>{zmax}</zoomStop><format>image/png</format><type>{type_}</type><threadCount>2</threadCount></seedRequest>")
    r = gwc("POST", f"/seed/{WS}:{couche}.xml", data=xml.encode("utf-8"), headers={"Content-Type": "text/xml"})
    if r.status_code not in (200, 202):
        print(f"     {type_} : code {r.status_code} {r.text[:200]}")
    return r.status_code in (200, 202)


if MODE == "vider":
    print(f"Suppression des tuiles de la grille {GRILLE} pour {len(COUCHES)} couches :")
    for c in COUCHES:
        if lancer(c, "truncate", 0, 20, False):
            attendre(c)
        print(f"  {c:<30}cache vidé")
    print("\nLe prochain affichage d'une de ces couches en mode WMTS sera un premier accès (MISS).")
elif MODE == "seed":
    print(f"Précalcul (seeding) des zooms {ZOOM[0]} à {ZOOM[1]} dans la grille {GRILLE} :")
    n = nombre_tuiles(*ZOOM)
    for c in COUCHES:
        debut = time.time()
        if lancer(c, "seed", ZOOM[0], ZOOM[1], True):
            attendre(c)
        duree = time.time() - debut
        print(f"  {c:<30}{n} tuiles prévues en {duree:.0f} s ({n / max(duree, 1):.0f} tuiles/s)")
    col, row = tuile(9, -5.0, 34.04)
    print("\nContrôle : la même tuile (zoom 9, région de Fès) demandée deux fois :")
    for essai in (1, 2):
        debut = time.perf_counter()
        r = requests.get(f"{BASE}/gwc/service/wmts", params=dict(
            service="WMTS", request="GetTile", version="1.0.0", layer=f"{WS}:{COUCHES[0]}", style="", tilematrixset=GRILLE,
            tilematrix=f"{GRILLE}:9", tilerow=row, tilecol=col, format="image/png"), timeout=120)
        print(f"  essai {essai} : {(time.perf_counter() - debut) * 1000:.0f} ms, "
              f"cache = {r.headers.get('geowebcache-cache-result', '?')}")
else:
    sys.exit('MODE doit valoir "vider" ou "seed".')