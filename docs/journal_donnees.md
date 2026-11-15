# Journal des données

## Données téléchargées (brutes)

| Donnée | Source | Lien | Date de téléchargement | Résolution / échelle | Licence | Fichier |
|---|---|---|---|---|---|---|
| Limites administratives du Maroc (régions et provinces) | geoBoundaries | https://www.geoboundaries.org | 10/11/2026 | vecteur, ADM1 et ADM2 | Open Data Commons Open Database License 1.0 | data/raw/limites/geoBoundaries-MAR-ADM1 et data/raw/limites/geoBoundaries-MAR-ADM2 |
| Bassins versants d'Afrique | HydroBASINS (HydroSHEDS), version Standard, Africa | https://hydrosheds.org/page/hydrobasins | 10/11/2026 | vecteur, niveaux 1 à 12 (niveau 6 utilisé) | licence HydroSHEDS : usage libre avec citation | data/raw/limites/hybas_af_lev01-12_v1c |
| MNT (relief) | Copernicus GLO-30 (COP30) via l'API OpenTopography | https://portal.opentopography.org | 10/11/2026 | 30 m, rectangle S 32.8 / N 35.3 / O -7.0 / E -3.5 | licence Copernicus, citation obligatoire | data/raw/mnt/mnt_sebou_cop30.tif |
| Précipitations moyennes mensuelles 1970-2000 | WorldClim 2.1 (prec) | https://worldclim.org/data/worldclim21.html | 13/11/2026 | 30 secondes (environ 1 km), 12 mois | usage académique et non commercial, citation obligatoire | data/raw/climat/worldclim/prec |
| Température moyenne mensuelle 1970-2000 | WorldClim 2.1 (tavg) | https://worldclim.org/data/worldclim21.html | 13/11/2026 | 30 secondes (environ 1 km), 12 mois | usage académique et non commercial, citation obligatoire | data/raw/climat/worldclim/tavg |
| Texture du sol (sable, limon, argile) et carbone organique, 0-30 cm | SoilGrids 2.0 (ISRIC) | https://soilgrids.org et https://files.isric.org/soilgrids/latest/data/ | 15/11/2026 | 250 m, profondeurs 0-5, 5-15, 15-30 cm (moyenne) | CC BY 4.0 | récupérées en ligne par script, voir ci-dessous |

## Données produites ou dérivées

| Donnée | Obtenue à partir de | Méthode | Outil | SCR | Fichier |
|---|---|---|---|---|---|
| Zone test (bassin du Sebou) | HydroBASINS niveau 6 | sélection par l'expression "MAIN_BAS" = 1060029700 (somme de SUB_AREA vérifiée, environ 38 000 km2), export | QGIS | EPSG:26191 | data/processed/zone_etude/zone_test_sebou.gpkg |
| MNT découpé | mnt_sebou_cop30.tif + zone_test_sebou | découpage selon masque, NoData -9999 | QGIS (GDAL) | EPSG:4326 | data/processed/zone_etude/mnt_sebou_decoupe_4326.tif |
| MNT reprojeté | mnt_sebou_decoupe_4326.tif | reprojection, rééchantillonnage bilinéaire, pixel 30 m | QGIS (GDAL Warp) | EPSG:26191 | data/processed/zone_etude/mnt_sebou_26191.tif |
| Pluie et température découpées sur le Sebou | rasters WorldClim + zone_test_sebou | découpage par masque (script 01_decouper_worldclim.py) | Python (rasterio, geopandas) | EPSG:4326 | data/processed/climat_worldclim |
| Sol découpé et reprojeté sur le Sebou (12 couches) | SoilGrids 2.0 | extraction sur la zone, reprojection bilinéaire, pixel 250 m (script 02_telecharger_soilgrids.py) | Python (rasterio, geopandas) | EPSG:26191 | data/processed/sol_soilgrids |

## Limites et remarques
- Le MNT Copernicus est un modèle numérique de surface (DSM) : il inclut la canopée et le bâti, pas seulement le sol.
- Le Sebou est une zone test : les mêmes scripts seront ensuite appliqués à tout le Maroc.
- WorldClim donne des moyennes 1970-2000 à 1 km, pas des séries récentes ; une série plus récente (CHIRPS) pourra être ajoutée plus tard.
- SoilGrids est une estimation modélisée à 250 m, avec une incertitude marquée en zone de montagne ; le facteur K en découlera est donc approximatif.

## Références
- Lehner, B., Grill, G. (2013). Global river hydrography and network routing. Hydrological Processes, 27(15), 2171-2186. https://doi.org/10.1002/hyp.9740
- European Space Agency (2024). Copernicus Global Digital Elevation Model. Distribué par OpenTopography. https://doi.org/10.5069/G9028PQB
- Runfola, D. et al. (2020). geoBoundaries: A global database of political administrative boundaries. PLoS ONE 15(4): e0231866.
- Fick, S.E., Hijmans, R.J. (2017). WorldClim 2: new 1-km spatial resolution climate surfaces for global land areas. International Journal of Climatology, 37(12), 4302-4315. https://doi.org/10.1002/joc.5086
- Poggio, L., de Sousa, L.M., Batjes, N.H., Heuvelink, G.B.M., Kempen, B., Ribeiro, E., Rossiter, D. (2021). SoilGrids 2.0: producing soil information for the globe with quantified spatial uncertainty. SOIL, 7, 217-240. https://doi.org/10.5194/soil-7-217-2021