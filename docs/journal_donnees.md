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
| Occupation du sol 2021 | ESA WorldCover 2021 v200 | https://worldcover2021.esa.int/download | 15/11/2026 | 10 m, 11 classes | CC BY 4.0 | récupérée en ligne par script (tuiles AWS), voir ci-dessous |
| Images Sentinel-2 L2A 2025 (rouge, proche infrarouge, classification des scènes) | Copernicus Sentinel-2 via le catalogue Earth Search (Element84, AWS) | https://earth-search.aws.element84.com/v1 | 18/11/2026 | 10 à 20 m, la scène la moins nuageuse de chaque mois et de chaque tuile | libre (données Copernicus Sentinel) | lues en ligne par script |

## Données produites ou dérivées

| Donnée | Obtenue à partir de | Méthode | Outil | SCR | Fichier |
|---|---|---|---|---|---|
| Zone test (bassin du Sebou) | HydroBASINS niveau 6 | sélection par l'expression "MAIN_BAS" = 1060029700 (somme de SUB_AREA vérifiée, environ 38 000 km2), export | QGIS | EPSG:26191 | data/processed/zone_etude/zone_test_sebou.gpkg |
| MNT découpé | mnt_sebou_cop30.tif + zone_test_sebou | découpage selon masque, NoData -9999 | QGIS (GDAL) | EPSG:4326 | data/processed/zone_etude/mnt_sebou_decoupe_4326.tif |
| MNT reprojeté | mnt_sebou_decoupe_4326.tif | reprojection, rééchantillonnage bilinéaire, pixel 30 m | QGIS (GDAL Warp) | EPSG:26191 | data/processed/zone_etude/mnt_sebou_26191.tif |
| Pluie et température découpées sur le Sebou | rasters WorldClim + zone_test_sebou | découpage par masque (script 01_decouper_worldclim.py) | Python (rasterio, geopandas) | EPSG:4326 | data/processed/climat_worldclim |
| Sol découpé et reprojeté sur le Sebou (12 couches) | SoilGrids 2.0 | extraction sur la zone, reprojection bilinéaire, pixel 250 m (script 02_telecharger_soilgrids.py) | Python (rasterio, geopandas) | EPSG:26191 | data/processed/sol_soilgrids |
| Occupation du sol sur le Sebou | WorldCover 2021 | extraction sur la zone, reprojection EPSG:26191, passage de 10 m à 30 m par classe majoritaire, alignement sur la grille du MNT (script 03_occupation_du_sol_worldcover.py) | Python (rasterio, geopandas) | EPSG:26191 | data/processed/occupation_sol/sebou_worldcover_2021_30m.tif |
| NDVI moyen annuel 2025 et nombre d'observations valides | Sentinel-2 L2A | masque nuages/ombres (SCL 4 et 5), NDVI par scène, moyenne annuelle, minimum 3 observations, grille du MNT 30 m (script 04_ndvi_sentinel2.py) | Python (rasterio, pystac-client) | EPSG:26191 | data/processed/vegetation/sebou_ndvi_moyen_2025_30m.tif |
| Pluie annuelle, température moyenne annuelle et indice de Fournier modifié (30 m) | WorldClim 2.1 découpé | somme et moyenne des 12 mois, MFI = somme(pluie_mois²)/pluie annuelle, ré-échantillonnage bilinéaire (script 05_facteur_R_et_climat.py) | Python (rasterio, scipy) | EPSG:26191 | data/processed/erosion/facteurs/ (precip_annuelle_mm_30m, temperature_moyenne_c_30m, mfi_30m) |
| Facteur R (érosivité des pluies) | pluie annuelle | Renard et Freimund (1994) : R = 0,0483 P^1,61 si P < 850 mm, R = 587,8 - 1,219 P + 0,004105 P² sinon | Python | EPSG:26191 | data/processed/erosion/facteurs/facteur_R_30m.tif |
| Facteur K (érodibilité du sol) | SoilGrids 0-30 cm (moyenne pondérée) | équation de Williams (1995), × 0,1317 (unités SI), valeurs manquantes comblées par le plus proche voisin, 250 m vers 30 m bilinéaire (script 06_facteur_K.py) | Python | EPSG:26191 | data/processed/erosion/facteurs/facteur_K_30m.tif |

## Limites et remarques
- Le MNT Copernicus est un modèle numérique de surface (DSM) : il inclut la canopée et le bâti, pas seulement le sol.
- Le Sebou est une zone test : les mêmes scripts seront ensuite appliqués à tout le Maroc.
- WorldClim donne des moyennes 1970-2000 à 1 km, pas des séries récentes ; une série plus récente (CHIRPS) pourra être ajoutée plus tard.
- SoilGrids est une estimation modélisée à 250 m, avec une incertitude marquée en zone de montagne ; le facteur K en découlera est donc approximatif.
- WorldCover (2021, 10 m) est une classification automatique : les confusions entre arbustes, prairies et cultures sont fréquentes ; le passage à 30 m par classe majoritaire lisse les petits éléments.
- Le NDVI est une moyenne annuelle construite avec une scène par mois et par tuile : elle masque la dynamique saisonnière de la végétation. Le masque de nuages (SCL) laisse passer quelques erreurs. Le NDVI à 30 m est ré-échantillonné depuis une résolution de 20 m.
- Les images Sentinel-2 L2A de 2025 (baseline 05.11) ont déjà le décalage de réflectance corrigé (indicateur earthsearch:boa_offset_applied). Le champ « offset » du catalogue est incohérent avec cet indicateur et n'a pas été utilisé.
- Pour un couple (tuile, mois) (30SVD, novembre 2025), la scène du 3 novembre a remplacé la scène du 28 novembre, illisible sur le serveur. Les pixels vus par deux tuiles (zones de chevauchement) comptent plus d'observations.
- Les données d'entrée ne portent pas sur la même période (de 1970-2000 pour le climat à 2025 pour la végétation) : les modèles décrivent une situation actuelle moyenne, pas une année précise.
- Le facteur R est estimé à partir de la pluie annuelle moyenne 1970-2000 (WorldClim, 1 km), sans données d'intensité des pluies. Les équations de Renard et Freimund ont été calibrées sur des stations des États-Unis : elles donnent un ordre de grandeur et non une valeur mesurée pour le Maroc. Une comparaison avec la carte mondiale d'érosivité (ESDAC, GloREDa) pourra être faite.
- Le facteur K dépend de SoilGrids (250 m, modélisé) : sa précision est limitée en montagne. Les pixels sans valeur de sol (barrages, bâti) sont comblés par le plus proche voisin.

## Références
- Lehner, B., Grill, G. (2013). Global river hydrography and network routing. Hydrological Processes, 27(15), 2171-2186. https://doi.org/10.1002/hyp.9740
- European Space Agency (2024). Copernicus Global Digital Elevation Model. Distribué par OpenTopography. https://doi.org/10.5069/G9028PQB
- Runfola, D. et al. (2020). geoBoundaries: A global database of political administrative boundaries. PLoS ONE 15(4): e0231866.
- Fick, S.E., Hijmans, R.J. (2017). WorldClim 2: new 1-km spatial resolution climate surfaces for global land areas. International Journal of Climatology, 37(12), 4302-4315. https://doi.org/10.1002/joc.5086
- Poggio, L., de Sousa, L.M., Batjes, N.H., Heuvelink, G.B.M., Kempen, B., Ribeiro, E., Rossiter, D. (2021). SoilGrids 2.0: producing soil information for the globe with quantified spatial uncertainty. SOIL, 7, 217-240. https://doi.org/10.5194/soil-7-217-2021
- Zanaga, D., Van De Kerchove, R., Daems, D., De Keersmaecker, W., Brockmann, C., Kirches, G., Wevers, J., Cartus, O., Santoro, M., Fritz, S., Lesiv, M., Herold, M., Tsendbazar, N.E., Xu, P., Ramoino, F., Arino, O. (2022). ESA WorldCover 10 m 2021 v200. https://doi.org/10.5281/zenodo.7254221
- Contains modified Copernicus Sentinel data (2025), traité à partir du catalogue Earth Search (Element84).
- Renard, K.G., Freimund, J.R. (1994). Using monthly precipitation data to estimate the R-factor in the revised USLE. Journal of Hydrology, 157, 287-306.
- Arnoldus, H.M.J. (1980). An approximation of the rainfall factor in the Universal Soil Loss Equation. In: De Boodt, M., Gabriels, D. (eds), Assessment of Erosion. Wiley, 127-132.
- Williams, J.R. (1995). The EPIC model. In: Singh, V.P. (ed.), Computer Models of Watershed Hydrology. Water Resources Publications, 909-1000.