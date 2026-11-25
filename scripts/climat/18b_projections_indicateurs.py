"""Étape 18b : projections climatiques du bassin du Sebou (NEX-GDDP-CMIP6, 3 modèles, SSP2-4.5 et SSP5-8.5) :
variation de la température (dT, °C), variation de la pluie annuelle (dP, %) et fréquence des années sèches
(SPI annuel <= -1, %), par fenêtres de 30 ans tous les 5 ans, par rapport à 1985-2014.
Sorties : cartes GeoTIFF EPSG:4326 nommées pour la dimension TIME, tableaux CSV et figure."""
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import from_origin
from rasterio.warp import reproject
from scipy import stats
from shapely.geometry import mapping

RACINE = Path(__file__).resolve().parents[2]
DOSSIER = RACINE / "data" / "raw" / "climat" / "gddp"
ZONE = RACINE / "data" / "processed" / "zone_etude" / "zone_test_sebou.gpkg"
SORTIE = RACINE / "data" / "processed" / "climat_projections"
TAB = RACINE / "docs" / "rapport" / "tableaux"
FIG = RACINE / "docs" / "rapport" / "figures"
for d in (SORTIE, TAB, FIG):
    d.mkdir(parents=True, exist_ok=True)

OUEST, NORD, PAS, PAS_FIN = -7.0, 35.5, 0.25, 0.0125
RATIO = int(round(PAS / PAS_FIN))                          # 20 pixels fins par pixel du modèle
NODATA = -9999.0
SCENARIOS = {"ssp245": "SSP2-4.5", "ssp585": "SSP5-8.5"}
CENTRES = [2000] + list(range(2030, 2090, 5))               # centres des fenêtres de 30 ans
HORIZONS = {2035: "2021-2050", 2055: "2041-2070", 2085: "2071-2100"}
ANNEE_0, ANNEE_BASE_FIN = 1985, 2014


def fenetre(c):
    return (1985, 2014) if c == 2000 else (c - 14, c + 15)


# ------------------------------------------------------------------ chargement
def charger(modele, scenario, variable):
    fichiers = sorted(DOSSIER.glob(f"{modele}__{scenario}__{variable}__*.npz"),
                      key=lambda f: int(f.stem.split("__")[-1].split("_")[0]))
    if not fichiers:
        return None
    blocs = [np.load(f) for f in fichiers]
    return np.concatenate([b["annees"] for b in blocs]), np.concatenate([b["donnees"] for b in blocs]).astype("float64")


modeles = sorted({f.name.split("__")[0] for f in DOSSIER.glob("*.npz")})
donnees = {}
for m in modeles:
    ok = True
    ensemble = {}
    for variable in ("pr", "tas"):
        hist = charger(m, "historical", variable)
        if hist is None:
            ok = False
            continue
        for s in SCENARIOS:
            fut = charger(m, s, variable)
            if fut is None:
                ok = False
                continue
            annees = np.concatenate([hist[0], fut[0]])
            valeurs = np.concatenate([hist[1], fut[1]])
            if annees[0] != 1985 or annees[-1] != 2100 or len(annees) != 116:
                print(f"{m} {s} {variable} : séries incomplètes ({annees[0]}-{annees[-1]}, {len(annees)} années), modèle ignoré")
                ok = False
            ensemble[(s, variable)] = valeurs
    if ok:
        donnees[m] = ensemble
    else:
        print(f"Modèle {m} ignoré (fichiers manquants)")
if not donnees:
    raise SystemExit("Aucun modèle complet : termine d'abord le téléchargement 18a.")
modeles = sorted(donnees)
ANNEES = np.arange(1985, 2101)
nl, nc = next(iter(donnees[modeles[0]].values())).shape[1:]
print(f"{len(modeles)} modèles complets : {', '.join(modeles)} ; grille du modèle {nl} x {nc} (pas de {PAS} degré)\n")

# masque (mer ou pixels sans valeur) commun
for m in modeles:
    for s in SCENARIOS:
        pr = donnees[m][(s, "pr")]
        invalide = (~np.isfinite(pr)).any(axis=0) | (pr == 0).all(axis=0)
        for variable in ("pr", "tas"):
            donnees[m][(s, variable)][:, invalide] = np.nan

# ------------------------------------------------------------------ SPI annuel (calé sur 1985-2014)
def spi(pr):
    base = pr[:30]
    sortie = np.full(pr.shape, np.nan)
    for i in range(nl):
        for j in range(nc):
            x = base[:, i, j]
            if not np.isfinite(x).all() or x.mean() <= 0:
                continue
            a, _, echelle = stats.gamma.fit(np.maximum(x, 1.0), floc=0)
            p = stats.gamma.cdf(np.maximum(pr[:, i, j], 1.0), a, loc=0, scale=echelle)
            sortie[:, i, j] = stats.norm.ppf(np.clip(p, 1e-4, 1 - 1e-4))
    return sortie


# ------------------------------------------------------------------ indicateurs par modèle, scénario et centre
champs = {}      # (modele, scenario, centre) -> dict(dT, dP, sec, P, T) sur la grille du modèle
for m in modeles:
    for s in SCENARIOS:
        pr, tas = donnees[m][(s, "pr")], donnees[m][(s, "tas")]
        indice = spi(pr)
        base = slice(0, 30)
        pr_ref, t_ref = pr[base].mean(axis=0), tas[base].mean(axis=0)
        for c in CENTRES:
            a0, a1 = fenetre(c)
            w = (ANNEES >= a0) & (ANNEES <= a1)
            champs[(m, s, c)] = dict(
                dT=tas[w].mean(axis=0) - t_ref, dP=100 * (pr[w].mean(axis=0) / pr_ref - 1),
                sec=100 * (indice[w] <= -1).mean(axis=0), P=pr[w].mean(axis=0), T=tas[w].mean(axis=0))
                # le SPI est NaN sur les pixels invalides : (nan <= -1) vaut False, on les remet à NaN ci-dessous
        invalide = ~np.isfinite(pr_ref)
        for c in CENTRES:
            champs[(m, s, c)]["sec"][invalide] = np.nan

# ------------------------------------------------------------------ cartes (interpolées à 0,0125 degré)
T_GROS = from_origin(OUEST, NORD, PAS, PAS)
T_FIN = from_origin(OUEST, NORD, PAS_FIN, PAS_FIN)
FORME_FINE = (nl * RATIO, nc * RATIO)


def vers_fin(champ):
    source = np.where(np.isfinite(champ), champ, NODATA).astype("float32")
    sortie = np.full(FORME_FINE, NODATA, dtype="float32")
    reproject(source, sortie, src_transform=T_GROS, src_crs="EPSG:4326", src_nodata=NODATA, dst_transform=T_FIN,
              dst_crs="EPSG:4326", dst_nodata=NODATA, resampling=Resampling.bilinear)
    manque = sortie == NODATA
    if manque.any():
        secours = np.full(FORME_FINE, NODATA, dtype="float32")
        reproject(source, secours, src_transform=T_GROS, src_crs="EPSG:4326", src_nodata=NODATA, dst_transform=T_FIN,
                  dst_crs="EPSG:4326", dst_nodata=NODATA, resampling=Resampling.nearest)
        sortie[manque] = secours[manque]
    return sortie


def ecrire(nom, tableau):
    profil = dict(driver="GTiff", height=FORME_FINE[0], width=FORME_FINE[1], count=1, dtype="float32", crs="EPSG:4326",
                  transform=T_FIN, nodata=NODATA, compress="deflate", predictor=1)
    with rasterio.open(SORTIE / nom, "w", **profil) as dst:
        dst.write(tableau, 1)


NOMS_VAR = {"dT": "dT", "dP": "dP", "sec": "secheresse"}
n_cartes = 0
for s in SCENARIOS:
    for c in CENTRES:
        for v, nom_v in NOMS_VAR.items():
            moyenne = np.nanmean(np.stack([champs[(m, s, c)][v] for m in modeles]), axis=0)
            ecrire(f"proj_{nom_v}_{s}_{c}0701.tif", vers_fin(moyenne))
            n_cartes += 1
print(f"{n_cartes} cartes écrites dans {SORTIE} (moyenne des modèles, 0,0125 degré, nom : proj_<variable>_<scénario>_<AAAA>0701.tif)")

# ------------------------------------------------------------------ moyennes sur le bassin
zone = gpd.read_file(ZONE).to_crs(4326).geometry.union_all()
masque_fin = geometry_mask([mapping(zone)], out_shape=FORME_FINE, transform=T_FIN, invert=True)
poids = masque_fin.reshape(nl, RATIO, nc, RATIO).sum(axis=(1, 3)).astype(float)


def moyenne_bassin(champ):
    ok = np.isfinite(champ) & (poids > 0)
    return float((champ[ok] * poids[ok]).sum() / poids[ok].sum()) if ok.any() else np.nan


lignes, par_modele = [], []
for s, nom_s in SCENARIOS.items():
    for c in CENTRES:
        for m in modeles:
            f = champs[(m, s, c)]
            par_modele.append(dict(scenario=nom_s, centre=c, fenetre=f"{fenetre(c)[0]}-{fenetre(c)[1]}", modele=m,
                                   P_mm=moyenne_bassin(f["P"]), T_C=moyenne_bassin(f["T"]), dT_C=moyenne_bassin(f["dT"]),
                                   dP_pct=moyenne_bassin(f["dP"]), annees_seches_pct=moyenne_bassin(f["sec"])))
pm = pd.DataFrame(par_modele)
pm.round(2).to_csv(TAB / "projections_climatiques_par_modele.csv", index=False, sep=";", decimal=",")

ref = pm[(pm["centre"] == 2000) & (pm["scenario"] == "SSP2-4.5")]
print(f"\nPériode de référence 1985-2014 (moyenne du bassin, modèles NEX-GDDP) : pluie {ref['P_mm'].mean():.0f} mm "
      f"(de {ref['P_mm'].min():.0f} à {ref['P_mm'].max():.0f} selon le modèle), température {ref['T_C'].mean():.1f} degrés C"
      f"\n  (pour comparaison : WorldClim 1970-2000 donne 532 mm et 16,2 degrés C)")
print(f"\n{'Scénario':<10}{'Horizon':<11}{'dT (°C)':>20}{'dP (%)':>22}{'Années sèches (%)':>24}")
for s, nom_s in SCENARIOS.items():
    for c, h in HORIZONS.items():
        d = pm[(pm["scenario"] == nom_s) & (pm["centre"] == c)]
        ligne = dict(scenario=nom_s, horizon=h)
        for col, nom in (("dT_C", "dT"), ("dP_pct", "dP"), ("annees_seches_pct", "sec")):
            ligne[f"{nom}_moy"], ligne[f"{nom}_min"], ligne[f"{nom}_max"] = d[col].mean(), d[col].min(), d[col].max()
        lignes.append(ligne)
        print(f"{nom_s:<10}{h:<11}{ligne['dT_moy']:>8.1f} [{ligne['dT_min']:.1f}, {ligne['dT_max']:.1f}]"
              f"{ligne['dP_moy']:>10.1f} [{ligne['dP_min']:.1f}, {ligne['dP_max']:.1f}]"
              f"{ligne['sec_moy']:>12.0f} [{ligne['sec_min']:.0f}, {ligne['sec_max']:.0f}]")
pd.DataFrame(lignes).round(2).to_csv(TAB / "projections_climatiques_horizons.csv", index=False, sep=";", decimal=",")

# ------------------------------------------------------------------ figure
def serie_annuelle(m, s, variable):
    return np.array([moyenne_bassin(donnees[m][(s, variable)][k]) for k in range(len(ANNEES))])


def lisser(x, n=11):
    return np.convolve(np.pad(x, (n // 2, n // 2), mode="edge"), np.ones(n) / n, mode="valid")


couleurs = {"ssp245": "#2c7fb8", "ssp585": "#d7301f"}
fig, axes = plt.subplots(1, 3, figsize=(18, 5.2))
for s, nom_s in SCENARIOS.items():
    for ax, variable, etiquette in ((axes[0], "pr", "Pluie annuelle (mm)"), (axes[1], "tas", "Température moyenne annuelle (°C)")):
        courbes = np.array([lisser(serie_annuelle(m, s, variable)) for m in modeles])
        ax.plot(ANNEES, courbes.mean(axis=0), color=couleurs[s], label=f"{nom_s} (moyenne des modèles)")
        ax.fill_between(ANNEES, courbes.min(axis=0), courbes.max(axis=0), color=couleurs[s], alpha=0.2)
        ax.set_ylabel(etiquette)
    freq = np.array([[pm[(pm["scenario"] == nom_s) & (pm["centre"] == c) & (pm["modele"] == m)]["annees_seches_pct"].iloc[0]
                      for c in CENTRES] for m in modeles])
    axes[2].plot(CENTRES, freq.mean(axis=0), "o-", color=couleurs[s], label=nom_s)
    axes[2].fill_between(CENTRES, freq.min(axis=0), freq.max(axis=0), color=couleurs[s], alpha=0.2)
for ax in axes[:2]:
    ax.axvline(2014.5, color="grey", linestyle=":")
    ax.set_xlabel("Année (moyenne glissante de 11 ans ; bande : écart entre modèles)")
    ax.legend()
axes[2].axhline(15.9, color="k", linestyle="--", linewidth=0.8, label="référence (16 %)")
axes[2].set_xlabel("Centre de la fenêtre de 30 ans")
axes[2].set_ylabel("Années sèches (SPI annuel <= -1), %")
axes[2].legend()
fig.suptitle("Projections climatiques du bassin du Sebou (NEX-GDDP-CMIP6)")
fig.tight_layout()
fig.savefig(FIG / "fig6_projections_climatiques.png", dpi=200)
print(f"\nTableaux : {TAB}\nFigure   : {FIG / 'fig6_projections_climatiques.png'}")