"""Étape 12 : comparaison des trois méthodes d'érosion (RUSLE, Gavrilović, MUSLE) et analyse de sensibilité.
Produit des tableaux (CSV) et des figures (PNG) pour le rapport."""
from contextlib import ExitStack
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
from rasterio.windows import Window
from scipy.stats import pearsonr, spearmanr

RACINE = Path(__file__).resolve().parents[2]
SOUSB = RACINE / "data" / "processed" / "erosion" / "musle" / "erosion_musle_sousbassins.gpkg"
FACT = RACINE / "data" / "processed" / "erosion" / "facteurs"
RUSLE = RACINE / "data" / "processed" / "erosion" / "rusle"
GAV = RACINE / "data" / "processed" / "erosion" / "gavrilovic"
TAB = RACINE / "docs" / "rapport" / "tableaux"
FIG = RACINE / "docs" / "rapport" / "figures"
TAB.mkdir(parents=True, exist_ok=True)
FIG.mkdir(parents=True, exist_ok=True)

NODATA = -9999.0
RHO = 1.3                  # t/m3
PI = 3.14159
BORNES = [5, 10, 20, 50]
NOMS_CLASSES = ["très faible (<5)", "faible (5-10)", "modérée (10-20)", "forte (20-50)", "très forte (>50)"]
COULEURS = ["#1a9850", "#a6d96a", "#ffffbf", "#fdae61", "#d73027"]
TAILLE_BLOC = 1000
Y_TESTS = [0.3, 0.5, 0.7]

# =====================================================================
# PARTIE A : comparaison par sous-bassin
# =====================================================================
b = gpd.read_file(SOUSB)
METHODES = {"RUSLE": "rusle_t_ha_an", "Gavrilović": "gav_t_ha_an", "MUSLE": "musle_t_ha_an"}
b = b[b[list(METHODES.values())].notna().all(axis=1)].copy().reset_index(drop=True)
surface = b["surface_km2"]
print(f"{len(b)} sous-bassins comparés\n")
print(f"{'Méthode':<12}{'Moyenne':>9}{'Min':>8}{'Max':>8}{'Perte totale':>16}")
for nom, col in METHODES.items():
    moyenne = np.average(b[col], weights=surface)
    total = (b[col] * surface * 100).sum() / 1e6
    print(f"{nom:<12}{moyenne:>9.1f}{b[col].min():>8.1f}{b[col].max():>8.1f}{total:>12.1f} Mt/an")
    b["classe_" + nom] = np.digitize(b[col], BORNES) + 1

noms = list(METHODES)
print("\nAccord entre méthodes, par sous-bassin :")
lignes = []
for i in range(3):
    for j in range(i + 1, 3):
        a, c = noms[i], noms[j]
        xa, xc = b[METHODES[a]], b[METHODES[c]]
        sp = spearmanr(xa, xc)[0]
        pe = pearsonr(np.log10(xa), np.log10(xc))[0]
        ecart = np.abs(b["classe_" + a] - b["classe_" + c])
        meme, proche = 100 * (ecart == 0).mean(), 100 * (ecart <= 1).mean()
        print(f"  {a} / {c} : Spearman {sp:.2f}, Pearson (log) {pe:.2f}, même classe {meme:.0f} %, "
              f"à une classe près {proche:.0f} %")
        lignes.append(dict(methode_1=a, methode_2=c, spearman=round(sp, 3), pearson_log=round(pe, 3),
                           meme_classe_pct=round(meme, 1), a_une_classe_pres_pct=round(proche, 1)))
pd.DataFrame(lignes).to_csv(TAB / "accord_methodes_sousbassins.csv", index=False, sep=";", decimal=",")

tops = {nom: set(b.nlargest(10, col)["id"]) for nom, col in METHODES.items()}
commun = set.intersection(*tops.values())
print(f"\nParmi les 10 sous-bassins les plus érodés de chaque méthode, {len(commun)} sont communs aux trois : "
      f"{sorted(int(x) for x in commun)}")

colonnes = [c for c in ["id", "surface_km2", "relief_m", "pluie_mm", "K_moy", "LS_moy", "C_moy", "CN_moy", "q_annuel_mm"]
            if c in b.columns] + list(METHODES.values()) + ["musle_ia005_t_ha_an", "musle_alpha04_t_ha_an"] + \
           ["classe_" + n for n in noms]
b[colonnes].round(3).to_csv(TAB / "comparaison_sousbassins.csv", index=False, sep=";", decimal=",")

# --- Figure 1 : les trois cartes ---
cmap = ListedColormap(COULEURS)
fig, axes = plt.subplots(1, 3, figsize=(18, 6.5))
for ax, (nom, col) in zip(axes, METHODES.items()):
    b.plot(column="classe_" + nom, cmap=cmap, vmin=0.5, vmax=5.5, ax=ax, edgecolor="grey", linewidth=0.3)
    ax.set_title(f"{nom}\nmoyenne {np.average(b[col], weights=surface):.1f} t/ha/an", fontsize=13)
    ax.set_axis_off()
fig.legend(handles=[Patch(facecolor=c, label=n) for c, n in zip(COULEURS, NOMS_CLASSES)],
           loc="lower center", ncol=5, title="Classe d'érosion (t/ha/an)")
fig.subplots_adjust(bottom=0.14, wspace=0.05)
fig.savefig(FIG / "fig1_cartes_sousbassins_trois_methodes.png", dpi=200)
plt.close(fig)

# --- Figure 2 : nuages de points entre méthodes ---
fig, axes = plt.subplots(1, 3, figsize=(16, 5.2))
for ax, (a, c) in zip(axes, [(noms[0], noms[1]), (noms[0], noms[2]), (noms[1], noms[2])]):
    xa, xc = b[METHODES[a]], b[METHODES[c]]
    ax.scatter(xa, xc, s=20 + surface / 25, alpha=0.7, edgecolor="k", linewidth=0.3)
    borne = [min(xa.min(), xc.min()) * 0.8, max(xa.max(), xc.max()) * 1.2]
    ax.plot(borne, borne, "k--", linewidth=0.8, label="1 : 1")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel(f"{a} (t/ha/an)")
    ax.set_ylabel(f"{c} (t/ha/an)")
    ax.set_title(f"Spearman = {spearmanr(xa, xc)[0]:.2f}")
    ax.legend()
fig.suptitle("Comparaison par sous-bassin (taille du point proportionnelle à la surface)")
fig.tight_layout()
fig.savefig(FIG / "fig2_correlations_methodes.png", dpi=200)
plt.close(fig)

# =====================================================================
# PARTIE B : comparaison à 30 m et sensibilité
# =====================================================================
N_R = {"ndvi": "RUSLE, C par NDVI", "bas": "RUSLE, C par table (bas)", "central": "RUSLE, C par table (central)",
       "haut": "RUSLE, C par table (haut)"}
N_G = {"bas": "Gavrilović, X bas", "central": "Gavrilović, X central", "haut": "Gavrilović, X haut"}
N_Y = {yc: f"Gavrilović, Y fixé à {yc}" for yc in Y_TESTS}
tous = list(N_R.values()) + list(N_G.values()) + list(N_Y.values())

with rasterio.open(FACT / "facteur_K_30m.tif") as s:
    echantillon = s.read(1, out_shape=(s.height // 10, s.width // 10)).astype("float64")
K2, K98 = np.percentile(echantillon[echantillon != NODATA], [2, 98])

somme = {nom: 0.0 for nom in tous}
nb = {nom: 0 for nom in tous}
conf = np.zeros(25)
ech_a, ech_c = [], []
print("\nComparaison à 30 m et sensibilité (lecture des cartes, quelques minutes)...", flush=True)
with ExitStack() as pile:
    r_src = {cle: pile.enter_context(rasterio.open(RUSLE / f"erosion_rusle_C_{'ndvi' if cle == 'ndvi' else 'table_' + cle}_30m.tif"))
             for cle in N_R}
    g_src = {cle: pile.enter_context(rasterio.open(GAV / f"gavrilovic_W_{cle}_m3_km2_an_30m.tif")) for cle in N_G}
    z_src = pile.enter_context(rasterio.open(GAV / "gavrilovic_Z_central_30m.tif"))
    k_src = pile.enter_context(rasterio.open(FACT / "facteur_K_30m.tif"))
    h_src = pile.enter_context(rasterio.open(FACT / "precip_annuelle_mm_30m.tif"))
    t_src = pile.enter_context(rasterio.open(FACT / "temperature_moyenne_c_30m.tif"))
    hauteur, largeur = z_src.height, z_src.width
    for debut in range(0, hauteur, TAILLE_BLOC):
        h = min(TAILLE_BLOC, hauteur - debut)
        fen = Window(0, debut, largeur, h)
        blocs = {}
        for cle, nom in N_R.items():
            a = r_src[cle].read(1, window=fen).astype("float64")
            ok = a != NODATA
            somme[nom] += a[ok].sum()
            nb[nom] += int(ok.sum())
            blocs[nom] = (a, ok)
        for cle, nom in N_G.items():
            w = g_src[cle].read(1, window=fen).astype("float64")
            ok = w != NODATA
            conv = np.where(ok, w / 100.0 * RHO, NODATA)
            somme[nom] += conv[ok].sum()
            nb[nom] += int(ok.sum())
            blocs[nom] = (conv, ok)

        A, ok_a = blocs[N_R["central"]]
        G, ok_g = blocs[N_G["central"]]
        les_deux = ok_a & ok_g
        conf += np.bincount(np.digitize(A[les_deux], BORNES) * 5 + np.digitize(G[les_deux], BORNES), minlength=25)

        # Test de sensibilité au coefficient Y de Gavrilović
        Zc = z_src.read(1, window=fen).astype("float64")
        K = k_src.read(1, window=fen).astype("float64")
        H = h_src.read(1, window=fen).astype("float64")
        T = t_src.read(1, window=fen).astype("float64")
        ok_y = (Zc != NODATA) & (K != NODATA) & (H != NODATA) & (T != NODATA)
        Y = np.clip(0.2 + 0.7 * (K - K2) / (K98 - K2), 0.2, 0.9)
        t_coef = np.sqrt(np.maximum(T / 10.0 + 0.1, 0.0))
        for yc in Y_TESTS:
            W = t_coef * H * PI * (Zc * yc / Y) ** 1.5
            v = W[ok_y] / 100.0 * RHO
            somme[N_Y[yc]] += v.sum()
            nb[N_Y[yc]] += v.size
            if yc == 0.5:
                m = ok_y[::7, ::7] & ok_g[::7, ::7]
                ech_a.append((W[::7, ::7][m] / 100.0 * RHO))
                ech_c.append(G[::7, ::7][m])

# --- Accord des classes à 30 m entre RUSLE (central) et Gavrilović (central) ---
matrice = conf.reshape(5, 5)
total = matrice.sum()
po = np.trace(matrice) / total
pe = (matrice.sum(axis=1) * matrice.sum(axis=0)).sum() / total ** 2
kappa = (po - pe) / (1 - pe)
proche = sum(matrice[i, j] for i in range(5) for j in range(5) if abs(i - j) <= 1) / total
print("\nClasses à 30 m, RUSLE (lignes) et Gavrilović (colonnes), en % des pixels :")
print(pd.DataFrame(100 * matrice / total, index=[f"R:{n}" for n in NOMS_CLASSES],
                   columns=[f"G:{n[:12]}" for n in NOMS_CLASSES]).round(1).to_string())
print(f"Même classe : {100 * po:.1f} %   à une classe près : {100 * proche:.1f} %   indice kappa : {kappa:.2f}")
pd.DataFrame(100 * matrice / total, index=NOMS_CLASSES, columns=NOMS_CLASSES).round(2).to_csv(
    TAB / "accord_classes_30m_rusle_gavrilovic.csv", sep=";", decimal=",")

# --- Tableau de sensibilité ---
lignes = []
for nom in tous:
    moyenne = somme[nom] / nb[nom]
    lignes.append(dict(variante=nom, moyenne_t_ha_an=round(moyenne, 1),
                       perte_totale_Mt_an=round(somme[nom] * 0.09 / 1e6, 1)))
for nom, col in (("MUSLE, Ia = 0,20 S (base)", "musle_t_ha_an"), ("MUSLE, Ia = 0,05 S", "musle_ia005_t_ha_an"),
                 ("MUSLE, alpha_0,5 = 0,4", "musle_alpha04_t_ha_an")):
    lignes.append(dict(variante=nom, moyenne_t_ha_an=round(np.average(b[col], weights=surface), 1),
                       perte_totale_Mt_an=round((b[col] * surface * 100).sum() / 1e6, 1)))
sens = pd.DataFrame(lignes)
sens.to_csv(TAB / "sensibilite_erosion.csv", index=False, sep=";", decimal=",")
print("\nSensibilité de l'érosion moyenne :")
print(sens.to_string(index=False))

sp_y = spearmanr(np.concatenate(ech_a), np.concatenate(ech_c))[0]
print(f"\nGavrilović avec Y fixé à 0,5 : corrélation de Spearman avec la carte centrale = {sp_y:.2f} "
      f"(proche de 1 : la répartition spatiale dépend peu de Y)")

# --- Figure 3 : sensibilité ---
couleurs = ["#2c7fb8" if v.startswith("RUSLE") else "#d95f0e" if v.startswith("Gav") else "#31a354" for v in sens["variante"]]
fig, ax = plt.subplots(figsize=(10, 8))
ax.barh(sens["variante"][::-1], sens["moyenne_t_ha_an"][::-1], color=couleurs[::-1])
for i, v in enumerate(sens["moyenne_t_ha_an"][::-1]):
    ax.text(v + 0.5, i, f"{v:.1f}", va="center", fontsize=9)
ax.set_xlabel("Érosion moyenne sur le bassin (t/ha/an)")
ax.set_title("Sensibilité de l'érosion aux paramètres (bleu : RUSLE, orange : Gavrilović, vert : MUSLE)")
fig.tight_layout()
fig.savefig(FIG / "fig3_sensibilite_methodes.png", dpi=200)
plt.close(fig)
print(f"\nTableaux : {TAB}\nFigures  : {FIG}")