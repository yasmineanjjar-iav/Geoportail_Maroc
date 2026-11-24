"""Étape 17b : deux méthodes empiriques d'estimation de l'AGB à 30 m, calibrées sur la carte ESA CCI Biomass.
Méthode 1 : relation saturante NDVI -> AGB, par classe (arbres, arbustes).
Méthode 2 : forêt aléatoire (NDVI, altitude, pente, pluie, température, classe).
Évaluation : validation croisée spatiale par blocs de 25 km."""
import warnings
from contextlib import ExitStack
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import Window
from scipy.optimize import curve_fit
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import GroupKFold

warnings.simplefilter("ignore", RuntimeWarning)

RACINE = Path(__file__).resolve().parents[2]
F = dict(
    ndvi=RACINE / "data" / "processed" / "vegetation" / "sebou_ndvi_moyen_2025_30m.tif",
    occ=RACINE / "data" / "processed" / "occupation_sol" / "sebou_worldcover_2021_30m.tif",
    mnt=RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif",
    pente=RACINE / "data" / "processed" / "agb" / "pente_pct_30m.tif",
    pluie=RACINE / "data" / "processed" / "erosion" / "facteurs" / "precip_annuelle_mm_30m.tif",
    temp=RACINE / "data" / "processed" / "erosion" / "facteurs" / "temperature_moyenne_c_30m.tif",
    cci=RACINE / "data" / "processed" / "agb" / "agb_cci_30m.tif",
)
SORTIE = RACINE / "data" / "processed" / "agb"
TAB = RACINE / "docs" / "rapport" / "tableaux"
FIG = RACINE / "docs" / "rapport" / "figures"
TAB.mkdir(parents=True, exist_ok=True)
FIG.mkdir(parents=True, exist_ok=True)

NODATA = -9999.0
PAS = 10                  # un pixel sur 10 (300 m) pour l'échantillon d'apprentissage
N_MAX = 60000
BLOC_PX = 83              # 83 x 300 m = 25 km : taille des blocs de la validation croisée spatiale
TAILLE_BLOC = 1000
CARBONE = 0.47            # fraction de carbone de la biomasse sèche (valeur par défaut du GIEC)
SURFACE_HA = 0.09
LIGNEUX = (10, 20)
NOMS = {10: "Arbres", 20: "Arbustes"}
BORNES = [10, 30, 60, 100]
TRANCHES = ["< 10", "10-30", "30-60", "60-100", "> 100"]
FEATS = ["ndvi", "mnt", "pente", "pluie", "temp", "arbre"]
METHODES = {"ref": "Référence naïve (moyenne par classe)", "m1": "Méthode 1 : NDVI (relation saturante)",
            "m2": "Méthode 2 : forêt aléatoire"}


# ------------------------------------------------------------------ échantillon
def echantillon(chemin):
    with rasterio.open(chemin) as src:
        a = src.read(1, out_shape=(src.height // PAS, src.width // PAS), resampling=Resampling.nearest).astype("float64")
        nd = src.nodata
    a[a == NODATA] = np.nan
    if nd is not None and nd != 0:
        a[a == nd] = np.nan
    return a


print("Lecture de l'échantillon (un pixel sur 10)...", flush=True)
d = {k: echantillon(v) for k, v in F.items()}
occ = d["occ"]
if len({a.shape for a in d.values()}) != 1:
    raise SystemExit("Les rasters n'ont pas la même grille.")
ii, jj = np.indices(occ.shape)
valide = (np.isin(occ, LIGNEUX) & np.isfinite(d["cci"]) & np.isfinite(d["mnt"]) & np.isfinite(d["pente"])
          & np.isfinite(d["pluie"]) & np.isfinite(d["temp"]))
mediane_ndvi = {c: float(np.nanmedian(d["ndvi"][(occ == c) & np.isfinite(d["ndvi"])])) for c in LIGNEUX}
ndvi_rempli = d["ndvi"].copy()
for c in LIGNEUX:
    ndvi_rempli[(occ == c) & ~np.isfinite(ndvi_rempli)] = mediane_ndvi[c]
df = pd.DataFrame({"ndvi": ndvi_rempli[valide], "mnt": d["mnt"][valide], "pente": d["pente"][valide],
                   "pluie": d["pluie"][valide], "temp": d["temp"][valide], "classe": occ[valide].astype(int),
                   "y": d["cci"][valide], "groupe": ((ii // BLOC_PX) * 1000 + jj // BLOC_PX)[valide]})
df["arbre"] = (df["classe"] == 10).astype(float)
if len(df) > N_MAX:
    df = df.sample(N_MAX, random_state=0).reset_index(drop=True)
print(f"{len(df)} points d'apprentissage ({(df['classe'] == 10).sum()} arbres, {(df['classe'] == 20).sum()} arbustes), "
      f"{df['groupe'].nunique()} blocs de 25 km")
print(f"AGB CCI sur l'échantillon : moyenne {df['y'].mean():.1f}, 90e centile {df['y'].quantile(0.9):.1f}, "
      f"maximum {df['y'].max():.1f} t/ha")


# ------------------------------------------------------------------ méthodes
def modele_exp(x, a, k):
    return a * (1.0 - np.exp(-k * x))


def ajuster_m1(donnees):
    params = {}
    for c in LIGNEUX:
        d_c = donnees[donnees["classe"] == c]
        try:
            p, _ = curve_fit(modele_exp, d_c["ndvi"].values, d_c["y"].values,
                             p0=[max(float(d_c["y"].quantile(0.9)), 10.0), 3.0],
                             bounds=([0.0, 0.01], [1000.0, 60.0]), maxfev=20000)
        except Exception:
            p = [float(d_c["y"].mean()), 50.0]
        params[c] = p
    return params


def predire_m1(params, ndvi, classe):
    sortie = np.zeros(ndvi.shape, dtype="float64")
    for c, (a, k) in params.items():
        m = classe == c
        sortie[m] = modele_exp(np.clip(ndvi[m], 0.0, 1.0), a, k)
    return sortie


def metriques(y, p):
    r2 = 1.0 - ((y - p) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    return r2, float(np.sqrt(np.mean((y - p) ** 2))), float(np.mean(np.abs(y - p))), float(np.mean(p - y))


print("\nValidation croisée spatiale (5 plis, blocs de 25 km)...", flush=True)
oof = {nom: np.full(len(df), np.nan) for nom in METHODES}
for pli, (train, test) in enumerate(GroupKFold(n_splits=5).split(df, groups=df["groupe"]), start=1):
    tr, te = df.iloc[train], df.iloc[test]
    oof["ref"][test] = te["classe"].map(tr.groupby("classe")["y"].mean()).values
    oof["m1"][test] = predire_m1(ajuster_m1(tr), te["ndvi"].values, te["classe"].values)
    rf = RandomForestRegressor(n_estimators=100, min_samples_leaf=10, max_features=0.6, n_jobs=-1, random_state=0)
    rf.fit(tr[FEATS].values, tr["y"].values)
    oof["m2"][test] = rf.predict(te[FEATS].values)
    print(f"  pli {pli}/5 terminé", flush=True)

y = df["y"].values
lignes = []
print(f"\n{'Méthode':<42}{'R2':>7}{'RMSE':>9}{'MAE':>8}{'Biais':>8}   (t/ha, sur des blocs jamais vus)")
for cle, nom in METHODES.items():
    r2, rmse, mae, biais = metriques(y, oof[cle])
    print(f"{nom:<42}{r2:>7.2f}{rmse:>9.1f}{mae:>8.1f}{biais:>8.1f}")
    lignes.append(dict(methode=nom, perimetre="tous", r2=round(r2, 3), rmse_t_ha=round(rmse, 2), mae_t_ha=round(mae, 2),
                       biais_t_ha=round(biais, 2)))
print("\nPar classe :")
for c in LIGNEUX:
    m = df["classe"].values == c
    for cle, nom in METHODES.items():
        r2, rmse, mae, biais = metriques(y[m], oof[cle][m])
        print(f"  {NOMS[c]:<9}{nom:<42}R2 {r2:>5.2f}   RMSE {rmse:>6.1f}   biais {biais:>6.1f}")
        lignes.append(dict(methode=nom, perimetre=NOMS[c], r2=round(r2, 3), rmse_t_ha=round(rmse, 2),
                           mae_t_ha=round(mae, 2), biais_t_ha=round(biais, 2)))
pd.DataFrame(lignes).to_csv(TAB / "agb_validation_croisee.csv", index=False, sep=";", decimal=",")

tranche = np.digitize(y, BORNES)
print("\nBiais (prédit - CCI) selon l'AGB de référence (saturation du signal : sous-estimation des fortes valeurs) :")
print(f"{'AGB CCI (t/ha)':<16}{'Points':>8}{'Méthode 1':>12}{'Méthode 2':>12}")
biais_tranches = {"m1": [], "m2": []}
for t, nom in enumerate(TRANCHES):
    m = tranche == t
    if m.sum() == 0:
        biais_tranches["m1"].append(0.0)
        biais_tranches["m2"].append(0.0)
        continue
    b1, b2 = float(np.mean(oof["m1"][m] - y[m])), float(np.mean(oof["m2"][m] - y[m]))
    biais_tranches["m1"].append(b1)
    biais_tranches["m2"].append(b2)
    print(f"{nom:<16}{m.sum():>8}{b1:>12.1f}{b2:>12.1f}")

fig, axes = plt.subplots(1, 3, figsize=(17, 5.2))
limite = float(np.percentile(y, 99.5))
for ax, cle in zip(axes[:2], ("m1", "m2")):
    ax.hexbin(y, oof[cle], gridsize=45, bins="log", mincnt=1, cmap="viridis", extent=(0, limite, 0, limite))
    ax.plot([0, limite], [0, limite], "r--", linewidth=1)
    ax.set_xlim(0, limite)
    ax.set_ylim(0, limite)
    ax.set_xlabel("AGB de référence ESA CCI (t/ha)")
    ax.set_ylabel("AGB estimée (t/ha)")
    r2 = metriques(y, oof[cle])[0]
    ax.set_title(f"{METHODES[cle]}\nR2 = {r2:.2f} (validation croisée spatiale)", fontsize=11)
x = np.arange(len(TRANCHES))
axes[2].bar(x - 0.2, biais_tranches["m1"], 0.4, label="Méthode 1 (NDVI)", color="#d95f0e")
axes[2].bar(x + 0.2, biais_tranches["m2"], 0.4, label="Méthode 2 (forêt aléatoire)", color="#2c7fb8")
axes[2].axhline(0, color="k", linewidth=0.8)
axes[2].set_xticks(x)
axes[2].set_xticklabels(TRANCHES)
axes[2].set_xlabel("AGB de référence (t/ha)")
axes[2].set_ylabel("Biais moyen (t/ha)")
axes[2].set_title("Biais selon le niveau d'AGB", fontsize=11)
axes[2].legend()
fig.tight_layout()
fig.savefig(FIG / "fig5_agb_validation.png", dpi=200)
plt.close(fig)

# ------------------------------------------------------------------ modèles finaux et cartes
print("\nAjustement final et cartographie à 30 m...", flush=True)
params_m1 = ajuster_m1(df)
for c, (a, k) in params_m1.items():
    print(f"  Méthode 1, {NOMS[c]} : AGB = {a:.1f} x (1 - exp(-{k:.2f} x NDVI))")
rf = RandomForestRegressor(n_estimators=100, min_samples_leaf=10, max_features=0.6, n_jobs=-1, random_state=0)
rf.fit(df[FEATS].values, df["y"].values)
print("  Importance des variables (méthode 2) : " + ", ".join(
    f"{n} {100 * v:.0f} %" for n, v in sorted(zip(FEATS, rf.feature_importances_), key=lambda t: -t[1])))

somme = {k: np.zeros(256) for k in ("cci", "m1", "m2")}
compte = np.zeros(256)
with ExitStack() as pile:
    src = {k: pile.enter_context(rasterio.open(v)) for k, v in F.items()}
    hauteur, largeur = src["occ"].height, src["occ"].width
    profil = dict(driver="GTiff", height=hauteur, width=largeur, count=1, dtype="float32", crs=src["occ"].crs,
                  transform=src["occ"].transform, nodata=NODATA, compress="lzw")
    sortie1 = pile.enter_context(rasterio.open(SORTIE / "agb_methode1_ndvi_30m.tif", "w", **profil))
    sortie2 = pile.enter_context(rasterio.open(SORTIE / "agb_methode2_rf_30m.tif", "w", **profil))
    for debut in range(0, hauteur, TAILLE_BLOC):
        h = min(TAILLE_BLOC, hauteur - debut)
        fen = Window(0, debut, largeur, h)
        b = {k: s.read(1, window=fen).astype("float32") for k, s in src.items()}
        occ_b = b["occ"].astype("int64")
        for k in ("ndvi", "mnt", "pente", "pluie", "temp", "cci"):
            b[k][b[k] == NODATA] = np.nan
        for c in LIGNEUX:
            b["ndvi"][(occ_b == c) & ~np.isfinite(b["ndvi"])] = mediane_ndvi[c]
        idx = (np.isin(occ_b, LIGNEUX) & np.isfinite(b["mnt"]) & np.isfinite(b["pente"])
               & np.isfinite(b["pluie"]) & np.isfinite(b["temp"]) & np.isfinite(b["ndvi"]))
        a1 = np.full((h, largeur), NODATA, dtype="float32")
        a2 = np.full((h, largeur), NODATA, dtype="float32")
        if idx.any():
            x = np.column_stack([b["ndvi"][idx], b["mnt"][idx], b["pente"][idx], b["pluie"][idx], b["temp"][idx],
                                 (occ_b[idx] == 10).astype("float32")]).astype("float32")
            p1 = predire_m1(params_m1, b["ndvi"][idx].astype("float64"), occ_b[idx])
            p2 = rf.predict(x)
            a1[idx], a2[idx] = p1, p2
            ok = np.isfinite(b["cci"][idx])
            classes = occ_b[idx][ok]
            for k, v in (("cci", b["cci"][idx][ok]), ("m1", p1[ok]), ("m2", p2[ok])):
                somme[k] += np.bincount(classes, weights=v, minlength=256)
            compte += np.bincount(classes, minlength=256)
        sortie1.write(a1, 1, window=fen)
        sortie2.write(a2, 1, window=fen)
        print(f"  bloc {debut // TAILLE_BLOC + 1}/{-(-hauteur // TAILLE_BLOC)}", end="\r", flush=True)

print("\n\nSynthèse (pixels d'arbres et d'arbustes où la référence existe) :")
print(f"{'Classe':<10}{'Surface km2':>12}{'CCI t/ha':>10}{'M1 t/ha':>10}{'M2 t/ha':>10}{'CCI Mt':>9}{'M1 Mt':>8}{'M2 Mt':>8}")
resume = []
for c in LIGNEUX:
    if compte[c] == 0:
        continue
    moy = {k: somme[k][c] / compte[c] for k in somme}
    tot = {k: somme[k][c] * SURFACE_HA / 1e6 for k in somme}
    print(f"{NOMS[c]:<10}{compte[c] * SURFACE_HA / 100:>12.0f}{moy['cci']:>10.1f}{moy['m1']:>10.1f}{moy['m2']:>10.1f}"
          f"{tot['cci']:>9.1f}{tot['m1']:>8.1f}{tot['m2']:>8.1f}")
    resume.append(dict(classe=NOMS[c], surface_km2=round(compte[c] * SURFACE_HA / 100), agb_moy_cci=round(moy["cci"], 1),
                       agb_moy_m1=round(moy["m1"], 1), agb_moy_m2=round(moy["m2"], 1), total_Mt_cci=round(tot["cci"], 1),
                       total_Mt_m1=round(tot["m1"], 1), total_Mt_m2=round(tot["m2"], 1)))
tot_all = {k: sum(somme[k][c] for c in LIGNEUX) * SURFACE_HA / 1e6 for k in somme}
print(f"{'Total':<10}{'':>12}{'':>10}{'':>10}{'':>10}{tot_all['cci']:>9.1f}{tot_all['m1']:>8.1f}{tot_all['m2']:>8.1f}")
print(f"Carbone stocké (x {CARBONE}) : CCI {CARBONE * tot_all['cci']:.1f} Mt, méthode 1 {CARBONE * tot_all['m1']:.1f} Mt, "
      f"méthode 2 {CARBONE * tot_all['m2']:.1f} Mt")
pd.DataFrame(resume).to_csv(TAB / "agb_statistiques_par_classe.csv", index=False, sep=";", decimal=",")
print(f"\nCartes : {SORTIE}\\agb_methode1_ndvi_30m.tif et agb_methode2_rf_30m.tif")
print(f"Tableaux : {TAB}\nFigure : {FIG / 'fig5_agb_validation.png'}")