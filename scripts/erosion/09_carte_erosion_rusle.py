"""Étape 9 : carte d'érosion RUSLE A = R x K x LS x C x P (P = 1), avec quatre variantes du facteur C.
Résultat en tonnes par hectare et par an, sur la grille du MNT (30 m)."""
from contextlib import ExitStack
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

RACINE = Path(__file__).resolve().parents[2]
FACT = RACINE / "data" / "processed" / "erosion" / "facteurs"
OCC = RACINE / "data" / "processed" / "occupation_sol" / "sebou_worldcover_2021_30m.tif"
SORTIE = RACINE / "data" / "processed" / "erosion" / "rusle"
SORTIE.mkdir(parents=True, exist_ok=True)

NODATA = -9999.0
P = 1.0                  # pas de pratiques de conservation
LS_MAX = 50.0            # limite supérieure du facteur LS
TAILLE_BLOC = 1000       # lignes traitées à la fois
SURFACE_HA = 0.09        # un pixel de 30 m = 900 m2 = 0,09 ha

# Facteur C par classe d'occupation du sol (WorldCover) : (bas, central, haut)
C_TABLE = {
    10: (0.001, 0.01, 0.05),    # arbres
    20: (0.05, 0.10, 0.20),     # arbustes
    30: (0.05, 0.12, 0.25),     # prairies
    40: (0.20, 0.25, 0.35),     # cultures
    60: (0.30, 0.50, 0.80),     # sol nu / végétation clairsemée
    90: (0.001, 0.01, 0.05),    # zones humides
}
NOMS_OCC = {10: "Arbres", 20: "Arbustes", 30: "Prairies", 40: "Cultures", 60: "Sol nu", 90: "Zones humides"}
SCENARIOS = ["ndvi", "table_bas", "table_central", "table_haut"]
CLASSES_ECRITES = ["ndvi", "table_central"]       # variantes pour lesquelles on enregistre les classes
BORNES = [5, 10, 20, 50]
NOMS_CLASSES = ["très faible (< 5)", "faible (5-10)", "modérée (10-20)", "forte (20-50)", "très forte (> 50)"]


def table_c(indice):
    t = np.full(256, NODATA, dtype="float64")
    for code, valeurs in C_TABLE.items():
        t[code] = valeurs[indice]
    return t


LUT = {"table_bas": table_c(0), "table_central": table_c(1), "table_haut": table_c(2)}
stats = {nom: dict(somme=0.0, nb=0, maxi=0.0, classes=np.zeros(5), occ_somme=np.zeros(256), occ_nb=np.zeros(256))
         for nom in SCENARIOS}

with ExitStack() as pile:
    r_src = pile.enter_context(rasterio.open(FACT / "facteur_R_30m.tif"))
    k_src = pile.enter_context(rasterio.open(FACT / "facteur_K_30m.tif"))
    ls_src = pile.enter_context(rasterio.open(FACT / "facteur_LS_30m.tif"))
    c_src = pile.enter_context(rasterio.open(FACT / "facteur_C_30m.tif"))
    occ_src = pile.enter_context(rasterio.open(OCC))
    for s in (k_src, ls_src, c_src, occ_src):
        if (s.height, s.width) != (r_src.height, r_src.width):
            raise SystemExit("Les rasters n'ont pas la même grille.")
    hauteur, largeur = r_src.height, r_src.width
    profil = dict(driver="GTiff", height=hauteur, width=largeur, count=1, crs=r_src.crs,
                  transform=r_src.transform, compress="lzw")
    sorties = {nom: pile.enter_context(rasterio.open(SORTIE / f"erosion_rusle_C_{nom}_30m.tif", "w",
                                                     dtype="float32", nodata=NODATA, **profil))
               for nom in SCENARIOS}
    classes_out = {nom: pile.enter_context(rasterio.open(SORTIE / f"erosion_rusle_C_{nom}_classes_30m.tif", "w",
                                                         dtype="uint8", nodata=0, **profil))
                   for nom in CLASSES_ECRITES}

    for debut in range(0, hauteur, TAILLE_BLOC):
        h = min(TAILLE_BLOC, hauteur - debut)
        fen = Window(0, debut, largeur, h)
        R = r_src.read(1, window=fen).astype("float64")
        K = k_src.read(1, window=fen).astype("float64")
        LS = ls_src.read(1, window=fen).astype("float64")
        C_ndvi = c_src.read(1, window=fen).astype("float64")
        occ = occ_src.read(1, window=fen)
        base_ok = (R != NODATA) & (K != NODATA) & (LS != NODATA) & (occ > 0)
        base = R * K * np.minimum(LS, LS_MAX) * P

        for nom in SCENARIOS:
            C = C_ndvi if nom == "ndvi" else LUT[nom][occ]
            ok = base_ok & (C != NODATA)
            A = np.where(ok, base * C, NODATA)
            sorties[nom].write(A.astype("float32"), 1, window=fen)
            if nom in classes_out:
                cl = np.zeros(A.shape, dtype="uint8")
                cl[ok] = np.digitize(A[ok], BORNES) + 1
                classes_out[nom].write(cl, 1, window=fen)
            v = A[ok]
            s = stats[nom]
            s["somme"] += v.sum()
            s["nb"] += v.size
            s["maxi"] = max(s["maxi"], v.max() if v.size else 0.0)
            s["classes"] += np.bincount(np.digitize(v, BORNES), minlength=5)
            s["occ_somme"] += np.bincount(occ[ok], weights=v, minlength=256)
            s["occ_nb"] += np.bincount(occ[ok], minlength=256)

# --- Résumé ---
print("Érosion RUSLE (t/ha/an) : A = R x K x LS x C x P, P = 1, LS limité à 50\n")
print(f"{'Variante du facteur C':<22}{'A moyen':>9}{'A max':>9}{'Perte totale':>14}")
for nom in SCENARIOS:
    s = stats[nom]
    print(f"{nom:<22}{s['somme'] / s['nb']:>9.1f}{s['maxi']:>9.0f}{s['somme'] * SURFACE_HA / 1e6:>10.1f} Mt/an")

print("\nPart du bassin par classe d'érosion (%) :")
print(f"{'Variante':<16}" + "".join(f"{n:>20}" for n in NOMS_CLASSES))
for nom in SCENARIOS:
    s = stats[nom]
    print(f"{nom:<16}" + "".join(f"{100 * c / s['nb']:>20.1f}" for c in s["classes"]))

print("\nÉrosion moyenne par occupation du sol (t/ha/an) :")
print(f"{'Classe':<16}" + "".join(f"{nom:>16}" for nom in SCENARIOS))
for code, nom_occ in NOMS_OCC.items():
    ligne = f"{nom_occ:<16}"
    for nom in SCENARIOS:
        s = stats[nom]
        ligne += f"{s['occ_somme'][code] / s['occ_nb'][code]:>16.1f}" if s["occ_nb"][code] else f"{'-':>16}"
    print(ligne)