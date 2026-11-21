"""Étape 8a : facteur LS (L : Desmet et Govers 1996 ; S : McCool et al. 1987).
Les accumulations de flux (D8) sont calculées avec le programme WhiteboxTools (appel direct de l'exécutable)."""
import subprocess
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

RACINE = Path(__file__).resolve().parents[2]
MNT = RACINE / "data" / "processed" / "zone_etude" / "mnt_sebou_26191.tif"
INTER = RACINE / "data" / "processed" / "erosion" / "intermediaires"
SORTIE = RACINE / "data" / "processed" / "erosion" / "facteurs"
INTER.mkdir(parents=True, exist_ok=True)
SORTIE.mkdir(parents=True, exist_ok=True)
NODATA = -9999.0
LONGUEUR_MAX = 333.0     # longueur de pente maximale retenue (m)
TAILLE_BLOC = 1000       # lignes traitées à la fois

dem_wbt = INTER / "mnt_pour_whitebox.tif"
dem_rempli = INTER / "mnt_rempli.tif"
accumulation = INTER / "accumulation_d8_cellules.tif"
facteur_ls = SORTIE / "facteur_LS_30m.tif"

# --- Programme WhiteboxTools (déjà téléchargé dans le dossier de la bibliothèque) ---
exe_trouves = sorted((RACINE / ".venv" / "Lib" / "site-packages" / "whitebox").rglob("whitebox_tools.exe"))
if not exe_trouves:
    raise SystemExit("whitebox_tools.exe introuvable dans .venv\\Lib\\site-packages\\whitebox")
WBT_EXE = str(exe_trouves[0])


def executer_wbt(*arguments):
    resultat = subprocess.run([WBT_EXE, *arguments], capture_output=True, text=True)
    if resultat.returncode != 0:
        print(resultat.stdout[-2000:])
        print(resultat.stderr[-2000:])
        raise SystemExit("WhiteboxTools a échoué (voir le message ci-dessus).")


# --- 1. Copie du MNT (non compressée, float32) pour WhiteboxTools ---
with rasterio.open(MNT) as src:
    pas = abs(src.transform.a)
    hauteur, largeur = src.height, src.width
    profil = dict(driver="GTiff", height=hauteur, width=largeur, count=1, dtype="float32",
                  crs=src.crs, transform=src.transform, nodata=NODATA)
    z = src.read(1).astype("float32")
    if src.nodata is not None:
        z[z == src.nodata] = NODATA
z[~np.isfinite(z)] = NODATA
with rasterio.open(dem_wbt, "w", **profil) as dst:
    dst.write(z, 1)
del z
print(f"MNT : {largeur} x {hauteur} pixels de {pas:.0f} m", flush=True)

# --- 2. Remplissage des dépressions puis accumulation des flux (D8) ---
print("Remplissage des dépressions (quelques minutes)...", flush=True)
executer_wbt("--run=FillDepressions", f"--dem={dem_wbt}", f"--output={dem_rempli}", "--fix_flats")
if not dem_rempli.exists():
    raise SystemExit("Échec du remplissage des dépressions (fichier non créé).")
print("Accumulation des flux D8...", flush=True)
executer_wbt("--run=D8FlowAccumulation", f"--input={dem_rempli}", f"--output={accumulation}", "--out_type=cells")
if not accumulation.exists():
    raise SystemExit("Échec de l'accumulation des flux (fichier non créé).")

# --- 3. Pente (Horn) et facteur LS, par blocs de lignes ---
somme, compte, mini, maxi, sup10, sup25 = 0.0, 0, np.inf, -np.inf, 0, 0
with rasterio.open(MNT) as dem_src, rasterio.open(accumulation) as acc_src:
    nd_dem = dem_src.nodata
    profil_ls = dict(driver="GTiff", height=hauteur, width=largeur, count=1, dtype="float32",
                     crs=dem_src.crs, transform=dem_src.transform, nodata=NODATA, compress="lzw")
    with rasterio.open(facteur_ls, "w", **profil_ls) as dst:
        for debut in range(0, hauteur, TAILLE_BLOC):
            h = min(TAILLE_BLOC, hauteur - debut)
            haut, bas = max(debut - 1, 0), min(debut + h + 1, hauteur)
            z = dem_src.read(1, window=Window(0, haut, largeur, bas - haut)).astype("float32")
            valide_z = np.isfinite(z)
            if nd_dem is not None:
                valide_z &= z != nd_dem
            z[~valide_z] = np.nan
            zp = np.pad(z, 1, mode="edge")
            z1, z2, z3 = zp[:-2, :-2], zp[:-2, 1:-1], zp[:-2, 2:]
            z4, z6 = zp[1:-1, :-2], zp[1:-1, 2:]
            z7, z8, z9 = zp[2:, :-2], zp[2:, 1:-1], zp[2:, 2:]
            dzdx = ((z3 + 2 * z6 + z9) - (z1 + 2 * z4 + z7)) / (8 * pas)
            dzdy = ((z7 + 2 * z8 + z9) - (z1 + 2 * z2 + z3)) / (8 * pas)
            decal = debut - haut
            pente = np.arctan(np.hypot(dzdx, dzdy))[decal:decal + h].astype("float64")
            valide = valide_z[decal:decal + h] & np.isfinite(pente)

            acc = acc_src.read(1, window=Window(0, debut, largeur, h)).astype("float64")
            ok = valide & (acc > 0)

            theta = np.where(ok, pente, 0.0)
            sin_t = np.maximum(np.sin(theta), 1e-4)
            # S : McCool et al. (1987)
            S = np.where(np.tan(theta) < 0.09, 10.8 * sin_t + 0.03, 16.8 * sin_t - 0.50)
            # L : Desmet et Govers (1996), aire drainée à l'entrée de la cellule
            beta = (sin_t / 0.0896) / (3.0 * sin_t ** 0.8 + 0.56)
            m = beta / (1.0 + beta)
            aire_amont = np.maximum(acc - 1.0, 0.0) * pas ** 2
            L = ((aire_amont + pas ** 2) ** (m + 1) - aire_amont ** (m + 1)) / (pas ** (m + 2) * 22.13 ** m)
            L = np.minimum(L, (LONGUEUR_MAX / 22.13) ** m)
            LS = np.maximum(L * S, 0.0)

            resultat = np.where(ok, LS, NODATA).astype("float32")
            dst.write(resultat, 1, window=Window(0, debut, largeur, h))
            v = LS[ok]
            if v.size:
                somme += v.sum()
                compte += v.size
                mini, maxi = min(mini, v.min()), max(maxi, v.max())
                sup10 += int((v > 10).sum())
                sup25 += int((v > 25).sum())

print(f"\nfacteur_LS_30m.tif : min {mini:.2f}, moyenne {somme / compte:.2f}, max {maxi:.2f}")
print(f"Part du bassin avec LS > 10 : {100 * sup10 / compte:.1f} %   LS > 25 : {100 * sup25 / compte:.1f} %")