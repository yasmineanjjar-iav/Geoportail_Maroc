"""Étape 8b : facteur C (Van der Knijff et al. 2000) à partir du NDVI moyen annuel et de l'occupation du sol.
Le facteur P est pris égal à 1 (voir étape 9)."""
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

RACINE = Path(__file__).resolve().parents[2]
NDVI_F = RACINE / "data" / "processed" / "vegetation" / "sebou_ndvi_moyen_2025_30m.tif"
OCC_F = RACINE / "data" / "processed" / "occupation_sol" / "sebou_worldcover_2021_30m.tif"
SORTIE = RACINE / "data" / "processed" / "erosion" / "facteurs" / "facteur_C_30m.tif"
SORTIE.parent.mkdir(parents=True, exist_ok=True)
NODATA = -9999.0
ALPHA, BETA = 2.0, 1.0
NDVI_MAX = 0.85
C_MIN = 0.001
NON_MODELISEES = [50, 80]        # zones bâties, eau permanente
CLASSES = {10: "Arbres", 20: "Arbustes", 30: "Prairies", 40: "Cultures", 60: "Sol nu", 90: "Zones humides"}
TAILLE_BLOC = 1000

with rasterio.open(NDVI_F) as ndvi_src, rasterio.open(OCC_F) as occ_src:
    if (ndvi_src.height, ndvi_src.width) != (occ_src.height, occ_src.width):
        raise SystemExit("Le NDVI et l'occupation du sol n'ont pas la même grille.")
    hauteur, largeur = ndvi_src.height, ndvi_src.width
    nd_ndvi = ndvi_src.nodata

    def lire(debut):
        h = min(TAILLE_BLOC, hauteur - debut)
        fenetre = Window(0, debut, largeur, h)
        ndvi = ndvi_src.read(1, window=fenetre).astype("float64")
        occ = occ_src.read(1, window=fenetre)
        ndvi_valide = np.isfinite(ndvi) & (ndvi != nd_ndvi) & (occ > 0)
        return h, ndvi, occ, ndvi_valide

    # --- Passe 1 : NDVI moyen par classe d'occupation du sol ---
    sommes, comptes = np.zeros(256), np.zeros(256)
    for debut in range(0, hauteur, TAILLE_BLOC):
        h, ndvi, occ, valide = lire(debut)
        sommes += np.bincount(occ[valide], weights=ndvi[valide], minlength=256)
        comptes += np.bincount(occ[valide], minlength=256)
    moyenne_globale = sommes.sum() / comptes.sum()
    moyenne_classe = np.where(comptes > 0, sommes / np.maximum(comptes, 1), moyenne_globale)
    print("NDVI moyen par classe (utilisé pour combler les pixels sans NDVI) :")
    for code, nom in CLASSES.items():
        print(f"  {code:>3} {nom:<14} {moyenne_classe[code]:.2f}")

    # --- Passe 2 : calcul de C ---
    profil = dict(driver="GTiff", height=hauteur, width=largeur, count=1, dtype="float32",
                  crs=ndvi_src.crs, transform=ndvi_src.transform, nodata=NODATA, compress="lzw")
    somme_c, compte_c = np.zeros(256), np.zeros(256)
    comble, total_zone, non_modelise = 0, 0, 0
    with rasterio.open(SORTIE, "w", **profil) as dst:
        for debut in range(0, hauteur, TAILLE_BLOC):
            h, ndvi, occ, valide = lire(debut)
            ndvi_final = np.where(valide, ndvi, moyenne_classe[occ])
            ndvi_c = np.clip(ndvi_final, 0.0, NDVI_MAX)
            C = np.clip(np.exp(-ALPHA * ndvi_c / (BETA - ndvi_c)), C_MIN, 1.0)
            dans_zone = occ > 0
            modelisable = dans_zone & ~np.isin(occ, NON_MODELISEES)
            C = np.where(modelisable, C, NODATA).astype("float32")
            dst.write(C, 1, window=Window(0, debut, largeur, h))
            somme_c += np.bincount(occ[modelisable], weights=C[modelisable], minlength=256)
            compte_c += np.bincount(occ[modelisable], minlength=256)
            comble += int((modelisable & ~valide).sum())
            total_zone += int(dans_zone.sum())
            non_modelise += int((dans_zone & ~modelisable).sum())

print(f"\nPixels du bassin non modélisés (eau, bâti) : {100 * non_modelise / total_zone:.1f} %")
print(f"Pixels modélisés dont le NDVI a été comblé par la moyenne de leur classe : "
      f"{100 * comble / (total_zone - non_modelise):.1f} %")
print("\nFacteur C moyen par classe :")
for code, nom in CLASSES.items():
    if compte_c[code] > 0:
        print(f"  {code:>3} {nom:<14} {somme_c[code] / compte_c[code]:.3f}")
tous = somme_c.sum() / compte_c.sum()
print(f"\nfacteur_C_30m.tif : C moyen sur le bassin modélisé = {tous:.3f}")