"""Étape 11a : attributs des sous-bassins (HydroBASINS niveau 8) pour la MUSLE : K, LS, C, courbe-nombre (CN),
pluie annuelle, relief, longueur, et érosion moyenne RUSLE et Gavrilović par sous-bassin."""
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.warp import reproject
from rasterio.windows import Window
from scipy.ndimage import distance_transform_edt
from scipy.stats import spearmanr

RACINE = Path(__file__).resolve().parents[2]
RAW = RACINE / "data" / "raw" / "limites"
ZONE = RACINE / "data" / "processed" / "zone_etude" / "zone_test_sebou.gpkg"
MNT = RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif"
FACT = RACINE / "data" / "processed" / "erosion" / "facteurs"
SOL = RACINE / "data" / "processed" / "sol_soilgrids"
OCC_F = RACINE / "data" / "processed" / "occupation_sol" / "sebou_worldcover_2021_30m.tif"
RUSLE_F = RACINE / "data" / "processed" / "erosion" / "rusle" / "erosion_rusle_C_table_central_30m.tif"
GAV_F = RACINE / "data" / "processed" / "erosion" / "gavrilovic" / "gavrilovic_W_central_m3_km2_an_30m.tif"
SORTIE = RACINE / "data" / "processed" / "erosion" / "musle"
SORTIE.mkdir(parents=True, exist_ok=True)

NODATA = -9999.0
KUS = 0.1317             # K (unités SI) = K (unités américaines utilisées par la MUSLE) x 0,1317
LS_MAX = 50.0
RHO = 1.3                # t/m3
TAILLE_BLOC = 1000
POIDS = {"0-5cm": 5, "5-15cm": 10, "15-30cm": 15}
CLASSES = [10, 20, 30, 40, 60, 90]
NOMS = {10: "Arbres", 20: "Arbustes", 30: "Prairies", 40: "Cultures", 60: "Sol nu", 90: "Zones humides"}
C_CENTRAL = {10: 0.01, 20: 0.10, 30: 0.12, 40: 0.25, 60: 0.50, 90: 0.01}    # facteur C par table (variante centrale)
# Courbe-nombre (CN, condition d'humidité normale) par classe d'occupation du sol et groupe hydrologique A, B, C, D
# (valeurs usuelles du manuel USDA-SCS TR-55)
CN_TABLE = {
    10: (36, 60, 73, 79),    # forêt
    20: (35, 56, 70, 77),    # broussailles
    30: (49, 69, 79, 84),    # pâturage
    40: (65, 76, 84, 88),    # céréales
    60: (77, 86, 91, 94),    # sol nu
    90: (30, 55, 70, 77),    # zones humides (assimilées à une forêt en bon état)
}
CN_VAL = np.array([CN_TABLE[c][g] for c in CLASSES for g in range(4)], dtype="float64")   # 24 valeurs

# --- Grille cible = grille du MNT ---
with rasterio.open(MNT) as ref:
    crs, transformation = ref.crs, ref.transform
    largeur, hauteur = ref.width, ref.height
    nd_dem = ref.nodata

# --- Sous-bassins HydroBASINS niveau 8 situés dans le bassin du Sebou ---
fichiers = sorted(RAW.rglob("hybas_af_lev08_v1c.shp"))
if not fichiers:
    raise SystemExit("hybas_af_lev08_v1c.shp introuvable dans data\\raw\\limites")
zone = gpd.read_file(ZONE).to_crs(crs)
zone_union = zone.geometry.union_all()
bbox = tuple(zone.to_crs(4326).total_bounds)
bassins = gpd.read_file(fichiers[0], bbox=bbox).to_crs(crs)
part = bassins.geometry.intersection(zone_union).area / bassins.geometry.area
bassins = bassins[part >= 0.5].copy().reset_index(drop=True)
n = len(bassins)
bassins["id"] = np.arange(1, n + 1)
bassins["surface_km2"] = bassins.geometry.area / 1e6
print(f"{n} sous-bassins retenus, surface totale {bassins['surface_km2'].sum():.0f} km2 "
      f"(zone : {zone_union.area / 1e6:.0f} km2), de {bassins['surface_km2'].min():.0f} à "
      f"{bassins['surface_km2'].max():.0f} km2", flush=True)


def longueur_km(geom):
    try:
        x, y = geom.minimum_rotated_rectangle.exterior.coords.xy
        return max(np.hypot(x[1] - x[0], y[1] - y[0]), np.hypot(x[2] - x[1], y[2] - y[1])) / 1000.0
    except Exception:
        return float(np.sqrt(geom.area) / 1000.0)


bassins["longueur_km"] = [longueur_km(g) for g in bassins.geometry]
labels = rasterize(((g, int(i)) for g, i in zip(bassins.geometry, bassins["id"])),
                   out_shape=(hauteur, largeur), transform=transformation, fill=0, dtype="int16")

# --- Groupe hydrologique du sol (A, B, C, D) d'après la texture SoilGrids 0-30 cm ---
def moyenne_sol(variable):
    total = 0.0
    for profondeur, poids in POIDS.items():
        with rasterio.open(SOL / f"sebou_{variable}_{profondeur}.tif") as src:
            a = src.read(1).astype("float64")
            nodata, crs_src, transform_src = src.nodata, src.crs, src.transform
        a[a == nodata] = np.nan
        total = total + a * poids
    return total / sum(POIDS.values()) / 10.0, crs_src, transform_src      # g/kg -> %


def groupe_hydrologique(sable, limon, argile):
    g = np.full(sable.shape, 2, dtype="uint8")                                      # B : limons
    g[(sable >= 50) & (argile < 20)] = 1                                            # A : sables, limons sableux
    g[(argile >= 20) & (argile < 35) & (sable > 45) & (limon < 28)] = 3             # C : limon argilo-sableux
    g[(argile >= 35) | ((argile >= 27) & (sable <= 45))] = 4                        # D : argiles, limons argileux
    g[~np.isfinite(sable + limon + argile)] = 0
    return g


sable, crs_s, transform_s = moyenne_sol("sand")
limon, _, _ = moyenne_sol("silt")
argile, _, _ = moyenne_sol("clay")
hsg_grossier = groupe_hydrologique(sable, limon, argile)
manque = hsg_grossier == 0
if manque.any() and not manque.all():
    idx = distance_transform_edt(manque, return_distances=False, return_indices=True)
    hsg_grossier = hsg_grossier[tuple(idx)]
hsg30 = np.zeros((hauteur, largeur), dtype="uint8")
reproject(hsg_grossier, hsg30, src_transform=transform_s, src_crs=crs_s, dst_transform=transformation,
          dst_crs=crs, resampling=Resampling.nearest)
parts_hsg = np.bincount(hsg30[labels > 0], minlength=5)[1:]
print("Groupes hydrologiques (% du bassin) : " +
      ", ".join(f"{nom} {100 * p / parts_hsg.sum():.0f}" for nom, p in zip("ABCD", parts_hsg)), flush=True)

# --- Tables de correspondance ---
C_LUT = np.zeros(256)
IDX_OCC = np.full(256, -1, dtype="int16")
for i, code in enumerate(CLASSES):
    C_LUT[code] = C_CENTRAL[code]
    IDX_OCC[code] = i

# --- Statistiques par sous-bassin, par blocs de lignes ---
def vec():
    return np.zeros(n + 1)


s_k, s_ls, s_c, s_kls, nb_ok = vec(), vec(), vec(), vec(), vec()
s_p, nb_p, s_r, nb_r, s_g, nb_g = vec(), vec(), vec(), vec(), vec(), vec()
zmin, zmax = np.full(n + 1, np.inf), np.full(n + 1, -np.inf)
cn_comptes = np.zeros((n + 1) * 24)

with rasterio.open(MNT) as mnt, rasterio.open(OCC_F) as occ_src, rasterio.open(FACT / "facteur_K_30m.tif") as k_src, \
     rasterio.open(FACT / "facteur_LS_30m.tif") as ls_src, rasterio.open(FACT / "precip_annuelle_mm_30m.tif") as p_src, \
     rasterio.open(RUSLE_F) as r_src, rasterio.open(GAV_F) as g_src:
    for debut in range(0, hauteur, TAILLE_BLOC):
        h = min(TAILLE_BLOC, hauteur - debut)
        lab = labels[debut:debut + h]
        if not lab.any():
            continue
        fen = Window(0, debut, largeur, h)
        occ = occ_src.read(1, window=fen)
        K = k_src.read(1, window=fen).astype("float64")
        LS_brut = ls_src.read(1, window=fen).astype("float64")
        P = p_src.read(1, window=fen).astype("float64")
        A_r = r_src.read(1, window=fen).astype("float64")
        W_g = g_src.read(1, window=fen).astype("float64")
        z = mnt.read(1, window=fen).astype("float64")

        ok = (lab > 0) & (IDX_OCC[occ] >= 0) & (K != NODATA) & (LS_brut != NODATA)
        lbl = lab[ok].astype("int64")
        k, ls, c = K[ok], np.minimum(LS_brut[ok], LS_MAX), C_LUT[occ[ok]]
        s_k += np.bincount(lbl, weights=k, minlength=n + 1)
        s_ls += np.bincount(lbl, weights=ls, minlength=n + 1)
        s_c += np.bincount(lbl, weights=c, minlength=n + 1)
        s_kls += np.bincount(lbl, weights=(k / KUS) * ls * c, minlength=n + 1)
        nb_ok += np.bincount(lbl, minlength=n + 1)
        groupe = np.where(hsg30[debut:debut + h][ok] == 0, 2, hsg30[debut:debut + h][ok]).astype("int64") - 1
        cle = IDX_OCC[occ[ok]].astype("int64") * 4 + groupe
        cn_comptes += np.bincount(lbl * 24 + cle, minlength=(n + 1) * 24)

        for tableau, somme, nb, convertir in ((P, s_p, nb_p, 1.0), (A_r, s_r, nb_r, 1.0), (W_g, s_g, nb_g, RHO / 100.0)):
            valides = (lab > 0) & (tableau != NODATA)
            lv = lab[valides].astype("int64")
            somme += np.bincount(lv, weights=tableau[valides] * convertir, minlength=n + 1)
            nb += np.bincount(lv, minlength=n + 1)

        valide_z = (lab > 0) & np.isfinite(z) & ((z != nd_dem) if nd_dem is not None else True)
        np.minimum.at(zmin, lab[valide_z].astype("int64"), z[valide_z])
        np.maximum.at(zmax, lab[valide_z].astype("int64"), z[valide_z])


def moyenne(somme, nb):
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(nb[1:] > 0, somme[1:] / nb[1:], np.nan)


bassins["K_moy"] = moyenne(s_k, nb_ok)
bassins["LS_moy"] = moyenne(s_ls, nb_ok)
bassins["C_moy"] = moyenne(s_c, nb_ok)
bassins["KLSC_us"] = moyenne(s_kls, nb_ok)           # moyenne du produit K(us) x LS x C (P = 1)
bassins["pluie_mm"] = moyenne(s_p, nb_p)
bassins["rusle_t_ha_an"] = moyenne(s_r, nb_r)
bassins["gav_t_ha_an"] = moyenne(s_g, nb_g)
bassins["relief_m"] = np.where(np.isfinite(zmax[1:]), zmax[1:] - zmin[1:], np.nan)
fractions = cn_comptes.reshape(n + 1, 24)[1:] / np.maximum(nb_ok[1:, None], 1)
for j in range(24):
    bassins[f"cn_{j:02d}"] = fractions[:, j]
bassins["CN_moy"] = fractions @ CN_VAL
bassins.to_file(SORTIE / "sousbassins_attributs.gpkg", driver="GPKG", layer="sousbassins")

# --- Résumé ---
poids = bassins["surface_km2"]
print(f"\nFichier enregistré : sousbassins_attributs.gpkg ({n} sous-bassins)")
for col, unite in (("K_moy", ""), ("LS_moy", ""), ("C_moy", ""), ("CN_moy", ""), ("pluie_mm", " mm"),
                   ("rusle_t_ha_an", " t/ha/an"), ("gav_t_ha_an", " t/ha/an")):
    v = bassins[col]
    ok_v = v.notna()
    moy = np.average(v[ok_v], weights=poids[ok_v])
    print(f"{col:<15} moyenne pondérée {moy:8.3f}{unite}   (sous-bassins : de {v.min():.3f} à {v.max():.3f})")
ok_c = bassins["rusle_t_ha_an"].notna() & bassins["gav_t_ha_an"].notna()
print(f"\nCorrélation de Spearman entre sous-bassins, RUSLE et Gavrilović : "
      f"{spearmanr(bassins.loc[ok_c, 'rusle_t_ha_an'], bassins.loc[ok_c, 'gav_t_ha_an'])[0]:.2f}")