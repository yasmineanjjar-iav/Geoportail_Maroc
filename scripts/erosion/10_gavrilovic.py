"""Étape 10 : méthode de Gavrilović (Erosion Potential Method, EPM).
Z = Y x X x (phi + racine(I)) ; W = T x H x pi x Z^1,5 (m3/km2/an), calcul par pixel sur la grille du MNT (30 m).
Y est dérivé du facteur K, phi du NDVI, X de l'occupation du sol (table de Gavrilović 1988)."""
from contextlib import ExitStack
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window
from scipy.ndimage import uniform_filter
from scipy.stats import spearmanr

RACINE = Path(__file__).resolve().parents[2]
MNT = RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif"
FACT = RACINE / "data" / "processed" / "erosion" / "facteurs"
NDVI_F = RACINE / "data" / "processed" / "vegetation" / "sebou_ndvi_moyen_2025_30m.tif"
OCC_F = RACINE / "data" / "processed" / "occupation_sol" / "sebou_worldcover_2021_30m.tif"
RUSLE_F = RACINE / "data" / "processed" / "erosion" / "rusle" / "erosion_rusle_C_table_central_30m.tif"
SORTIE = RACINE / "data" / "processed" / "erosion" / "gavrilovic"
SORTIE.mkdir(parents=True, exist_ok=True)

NODATA = -9999.0
PI = 3.14159
RHO = 1.3                # masse volumique du sol (t/m3), pour convertir m3 en tonnes
TAILLE_BLOC = 1000       # lignes traitées à la fois
FILTRE = 5               # lissage de la pente sur 5 x 5 pixels (150 m)
HALO = 3                 # lignes supplémentaires lues de chaque côté pour la pente et le lissage

# Coefficient de protection du sol X par classe WorldCover : (bas, central, haut), d'après Gavrilović (1988)
X_TABLE = {
    10: (0.05, 0.125, 0.20),    # arbres : forêt dense
    20: (0.20, 0.40, 0.60),     # arbustes
    30: (0.40, 0.60, 0.80),     # prairies : pâturage à pâturage dégradé
    40: (0.60, 0.70, 0.80),     # cultures
    60: (0.80, 0.90, 1.00),     # sol nu
    90: (0.05, 0.125, 0.20),    # zones humides
}
NDVI_CLASSE = {10: 0.55, 20: 0.38, 30: 0.27, 40: 0.29, 60: 0.11, 90: 0.58}   # NDVI moyen par classe (étape 6)
NOMS_OCC = {10: "Arbres", 20: "Arbustes", 30: "Prairies", 40: "Cultures", 60: "Sol nu", 90: "Zones humides"}
SCENARIOS = ["bas", "central", "haut"]
BORNES_W = [50, 500, 1500, 5000, 20000]
NOMS_W = ["négligeable (<= 50)", "très faible (50-500)", "faible (500-1500)", "modérée (1500-5000)",
          "forte (5000-20000)", "très forte (> 20000)"]
BORNES_Z = [0.2, 0.4, 0.8, 1.0]
NOMS_Z = ["très faible (< 0,2)", "faible (0,2-0,4)", "moyenne (0,4-0,8)", "intense (0,8-1)", "très intense (> 1)"]


def table(valeurs_par_classe, indice=None):
    t = np.zeros(256, dtype="float64")
    for code, v in valeurs_par_classe.items():
        t[code] = v if indice is None else v[indice]
    return t


X_LUT = [table(X_TABLE, i) for i in range(3)]
NDVI_LUT = table(NDVI_CLASSE)
CLASSE_OK = np.zeros(256, dtype=bool)
CLASSE_OK[list(X_TABLE)] = True

# --- Mise à l'échelle de K en coefficient Y (0,2 à 0,9) ---
with rasterio.open(FACT / "facteur_K_30m.tif") as s:
    echantillon = s.read(1, out_shape=(s.height // 10, s.width // 10)).astype("float64")
K2, K98 = np.percentile(echantillon[echantillon != NODATA], [2, 98])
print(f"Facteur K : percentiles 2 % et 98 % = {K2:.4f} et {K98:.4f} (mis à l'échelle de Y = 0,2 à 0,9)")


def pente_pourcent(z, pas):
    zp = np.pad(z, 1, mode="edge")
    z1, z2, z3 = zp[:-2, :-2], zp[:-2, 1:-1], zp[:-2, 2:]
    z4, z6 = zp[1:-1, :-2], zp[1:-1, 2:]
    z7, z8, z9 = zp[2:, :-2], zp[2:, 1:-1], zp[2:, 2:]
    dzdx = ((z3 + 2 * z6 + z9) - (z1 + 2 * z4 + z7)) / (8 * pas)
    dzdy = ((z7 + 2 * z8 + z9) - (z1 + 2 * z2 + z3)) / (8 * pas)
    return np.hypot(dzdx, dzdy) * 100.0


def lisser(pente):
    ok = np.isfinite(pente)
    num = uniform_filter(np.where(ok, pente, 0.0), size=FILTRE, mode="nearest")
    den = uniform_filter(ok.astype("float64"), size=FILTRE, mode="nearest")
    return np.where(den > 0, num / np.maximum(den, 1e-9), np.nan)


stats = {nom: dict(somme=0.0, nb=0, maxi=0.0, classes=np.zeros(6), occ_somme=np.zeros(256), occ_nb=np.zeros(256))
         for nom in SCENARIOS}
z_classes = np.zeros(5)
z_somme, z_nb = 0.0, 0
ech_w, ech_a = [], []

with ExitStack() as pile:
    mnt = pile.enter_context(rasterio.open(MNT))
    k_src = pile.enter_context(rasterio.open(FACT / "facteur_K_30m.tif"))
    h_src = pile.enter_context(rasterio.open(FACT / "precip_annuelle_mm_30m.tif"))
    t_src = pile.enter_context(rasterio.open(FACT / "temperature_moyenne_c_30m.tif"))
    ndvi_src = pile.enter_context(rasterio.open(NDVI_F))
    occ_src = pile.enter_context(rasterio.open(OCC_F))
    rusle_src = pile.enter_context(rasterio.open(RUSLE_F))
    for s in (k_src, h_src, t_src, ndvi_src, occ_src, rusle_src):
        if (s.height, s.width) != (mnt.height, mnt.width):
            raise SystemExit("Les rasters n'ont pas la même grille.")
    hauteur, largeur = mnt.height, mnt.width
    pas = abs(mnt.transform.a)
    nd_dem = mnt.nodata
    profil = dict(driver="GTiff", height=hauteur, width=largeur, count=1, crs=mnt.crs,
                  transform=mnt.transform, compress="lzw")
    sortie_z = pile.enter_context(rasterio.open(SORTIE / "gavrilovic_Z_central_30m.tif", "w", dtype="float32",
                                                nodata=NODATA, **profil))
    sortie_w = {nom: pile.enter_context(rasterio.open(SORTIE / f"gavrilovic_W_{nom}_m3_km2_an_30m.tif", "w",
                                                      dtype="float32", nodata=NODATA, **profil))
                for nom in SCENARIOS}
    sortie_cl = pile.enter_context(rasterio.open(SORTIE / "gavrilovic_W_central_classes_30m.tif", "w",
                                                 dtype="uint8", nodata=0, **profil))

    for debut in range(0, hauteur, TAILLE_BLOC):
        h = min(TAILLE_BLOC, hauteur - debut)
        fen = Window(0, debut, largeur, h)
        haut, bas = max(debut - HALO, 0), min(debut + h + HALO, hauteur)
        z = mnt.read(1, window=Window(0, haut, largeur, bas - haut)).astype("float64")
        valide_z = np.isfinite(z)
        if nd_dem is not None:
            valide_z &= z != nd_dem
        z[~valide_z] = np.nan
        decal = debut - haut
        pente = lisser(pente_pourcent(z, pas))[decal:decal + h]

        K = k_src.read(1, window=fen).astype("float64")
        H = h_src.read(1, window=fen).astype("float64")
        T = t_src.read(1, window=fen).astype("float64")
        NDVI = ndvi_src.read(1, window=fen).astype("float64")
        occ = occ_src.read(1, window=fen)
        A_rusle = rusle_src.read(1, window=fen).astype("float64")

        ok = CLASSE_OK[occ] & (K != NODATA) & (H != NODATA) & (T != NODATA) & np.isfinite(pente)
        Y = np.clip(0.2 + 0.7 * (K - K2) / (K98 - K2), 0.2, 0.9)
        ndvi = np.where(NDVI != NODATA, NDVI, NDVI_LUT[occ])
        phi = np.clip(0.9 - 1.6 * ndvi, 0.1, 0.9)
        t_coef = np.sqrt(np.maximum(T / 10.0 + 0.1, 0.0))
        racine_i = np.sqrt(np.maximum(pente, 0.0))

        for indice, nom in enumerate(SCENARIOS):
            X = X_LUT[indice][occ]
            Z = Y * X * (phi + racine_i)
            W = t_coef * H * PI * Z ** 1.5
            W = np.where(ok, W, NODATA)
            sortie_w[nom].write(W.astype("float32"), 1, window=fen)
            v = W[ok]
            s = stats[nom]
            s["somme"] += v.sum()
            s["nb"] += v.size
            s["maxi"] = max(s["maxi"], v.max() if v.size else 0.0)
            s["classes"] += np.bincount(np.digitize(v, BORNES_W), minlength=6)
            s["occ_somme"] += np.bincount(occ[ok], weights=v, minlength=256)
            s["occ_nb"] += np.bincount(occ[ok], minlength=256)
            if nom == "central":
                sortie_z.write(np.where(ok, Z, NODATA).astype("float32"), 1, window=fen)
                cl = np.zeros(W.shape, dtype="uint8")
                cl[ok] = np.digitize(v, BORNES_W) + 1
                sortie_cl.write(cl, 1, window=fen)
                z_classes += np.bincount(np.digitize(Z[ok], BORNES_Z), minlength=5)
                z_somme += Z[ok].sum()
                z_nb += int(ok.sum())
                echantillon_ok = ok[::7, ::7] & (A_rusle[::7, ::7] != NODATA)
                ech_w.append(W[::7, ::7][echantillon_ok])
                ech_a.append(A_rusle[::7, ::7][echantillon_ok])

# --- Résumé ---
print("\nMéthode de Gavrilović : W en m3/km2/an (et équivalent en t/ha/an avec 1,3 t/m3)\n")
print(f"{'Variante de X':<14}{'W moyen':>11}{'W max':>10}{'t/ha/an':>10}{'Perte totale':>16}")
for nom in SCENARIOS:
    s = stats[nom]
    moyen = s["somme"] / s["nb"]
    total_mt = s["somme"] * 0.0009 * RHO / 1e6      # 1 pixel = 0,0009 km2 ; W en m3/km2/an
    print(f"{nom:<14}{moyen:>11.0f}{s['maxi']:>10.0f}{moyen / 100 * RHO:>10.1f}{total_mt:>12.1f} Mt/an")

print(f"\nCoefficient Z moyen (variante centrale) : {z_somme / z_nb:.2f}")
print("Part du bassin par classe du coefficient Z (%) :")
for nom, c in zip(NOMS_Z, z_classes):
    print(f"  {nom:<22}{100 * c / z_nb:>6.1f}")
s = stats["central"]
print("\nPart du bassin par classe de W, variante centrale (%) :")
for nom, c in zip(NOMS_W, s["classes"]):
    print(f"  {nom:<24}{100 * c / s['nb']:>6.1f}")
print("\nÉrosion moyenne par occupation du sol, variante centrale (m3/km2/an) :")
for code, nom in NOMS_OCC.items():
    if s["occ_nb"][code]:
        print(f"  {nom:<16}{s['occ_somme'][code] / s['occ_nb'][code]:>10.0f}")

w_ech, a_ech = np.concatenate(ech_w), np.concatenate(ech_a)
print(f"\nComparaison avec RUSLE (C par table, variante centrale) sur {w_ech.size} pixels échantillonnés :")
print(f"  corrélation de Pearson  : {np.corrcoef(w_ech, a_ech)[0, 1]:.2f}")
print(f"  corrélation de Spearman : {spearmanr(w_ech, a_ech)[0]:.2f}")
print(f"  érosion moyenne Gavrilović / RUSLE : {w_ech.mean() / 100 * RHO:.1f} / {a_ech.mean():.1f} t/ha/an")