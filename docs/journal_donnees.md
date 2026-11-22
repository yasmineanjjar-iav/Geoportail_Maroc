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
| Pluies quotidiennes 2015-2024 (PRECTOTCORR) | NASA POWER, API daily/point, communauté AG | https://power.larc.nasa.gov | (date du jour) | 0,5 x 0,625 degré, quotidien | libre, citation NASA POWER | data/raw/climat/power/ (une série par cellule) |
| Sous-bassins niveau 8 | HydroBASINS (déjà téléchargé) | https://hydrosheds.org/page/hydrobasins | 10/11/2026 | vecteur | CC BY 4.0 / licence HydroSHEDS | data/raw/limites/hybas_af_lev08_v1c.shp |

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
| Facteur LS (relief) | MNT Copernicus 30 m | pente (méthode de Horn), remplissage des dépressions, accumulation des flux D8 (WhiteboxTools), L de Desmet et Govers (1996), S de McCool et al. (1987), longueur de pente limitée à 333 m (script 07_facteur_LS.py) | Python (rasterio, numpy), WhiteboxTools | EPSG:26191 | data/processed/erosion/facteurs/facteur_LS_30m.tif |
| Facteur C (végétation) | NDVI moyen 2025 + occupation du sol 2021 | C = exp(-2 NDVI / (1 - NDVI)) (Van der Knijff et al. 2000), NDVI limité à 0-0,85, C limité à 0,001-1, pixels sans NDVI comblés par la moyenne de leur classe, eau et bâti non modélisés (script 08_facteur_C.py) | Python (rasterio, numpy) | EPSG:26191 | data/processed/erosion/facteurs/facteur_C_30m.tif |
| Carte d'érosion RUSLE (4 variantes du facteur C) et classes d'érosion | facteurs R, K, LS, C (étapes 7 et 8), occupation du sol | A = R x K x LS x C x P, P = 1, LS limité à 50 ; variantes : C par NDVI, C par table d'occupation du sol (bas, central, haut) ; classes < 5, 5-10, 10-20, 20-50, > 50 t/ha/an (script 09_carte_erosion_rusle.py) | Python (rasterio, numpy) | EPSG:26191 | data/processed/erosion/rusle/ |
| Carte d'érosion de Gavrilović (EPM), 3 variantes du coefficient X | température, pluie annuelle, pente (MNT lissé sur 150 m), occupation du sol, facteur K, NDVI | Z = Y x X x (phi + racine(I)) ; W = T x H x pi x Z^1,5 ; X par table de Gavrilović (1988) selon l'occupation du sol (bornes basse, centrale, haute) ; Y = 0,2 à 0,9 mis à l'échelle du facteur K ; phi = 0,9 - 1,6 x NDVI limité à 0,1-0,9 ; classes de W d'après la littérature marocaine (script 10_gavrilovic.py) | Python (rasterio, numpy, scipy) | EPSG:26191 | data/processed/erosion/gavrilovic/ |
| Attributs des sous-bassins | facteurs K, LS, C, occupation du sol, texture du sol, pluie, MNT, cartes RUSLE et Gavrilović | moyennes par sous-bassin (K, LS, C et produit K x LS x C), CN par occupation du sol et groupe hydrologique (texture SoilGrids), relief et longueur (script 11a_sousbassins_attributs.py) | Python (geopandas, rasterio) | EPSG:26191 | data/processed/erosion/musle/sousbassins_attributs.gpkg |
| Carte d'érosion MUSLE par sous-bassin (3 configurations) | attributs des sous-bassins, pluies NASA POWER | MUSLE de Williams (1975) en jours : Q par SCS-CN, débit de pointe par la formule rationnelle modifiée de SWAT, temps de concentration de Kirpich, pluie mise à l'échelle sur WorldClim (script 11b_musle.py) | Python (numpy) | EPSG:26191 | data/processed/erosion/musle/erosion_musle_sousbassins.gpkg et .csv |
| Comparaison des trois méthodes d'érosion et analyse de sensibilité | cartes RUSLE (4 variantes de C), Gavrilović (3 variantes de X), MUSLE (3 configurations) | tableaux par sous-bassin (corrélations, accord des classes), matrice de confusion à 30 m (RUSLE / Gavrilović, indice kappa), tests de sensibilité (C, X, Y, Ia, alpha) (script 12_comparaison_methodes.py) | Python (geopandas, rasterio, scipy, matplotlib) | EPSG:26191 | docs/rapport/tableaux/ et docs/rapport/figures/ |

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
- Le MNT Copernicus est un modèle de surface (il inclut arbres et bâtiments) à 30 m : les pentes sont lissées et la longueur de pente est limitée à 333 m ; l'écoulement est calculé en D8 (un seul sens par pixel).
- Le facteur C est dérivé d'un NDVI moyen annuel : il ne rend pas compte de la saisonnalité (cultures et prairies nues une partie de l'année) et surestime sans doute C en zone de prairie et de culture.
- Le facteur P est pris égal à 1 partout, faute de données sur les pratiques de conservation (terrasses, labour en courbes de niveau).
- Le facteur C calculé à partir du NDVI moyen annuel (C moyen de 0,41 sur le bassin ; 0,125 sous forêt et 0,49 sur prairie) est plus élevé que les valeurs de la littérature. Il a été comparé à un facteur C par table d'occupation du sol (voir étape 9).
- Le facteur LS est calculé sur un MNT de surface à 30 m : il contient du bruit de pente sous forêt et quelques valeurs extrêmes (maximum 117), limitées à l'étape 9.
- L'érosion est calculée avec le modèle RUSLE à l'échelle du pixel de 30 m : il estime la perte de sol par érosion en nappe et en rigoles, pas les glissements, les ravines profondes ni le dépôt. Aucune validation par des mesures de terrain (parcelles, envasement de barrages) n'a été faite à ce stade.
- Le facteur P est pris égal à 1 (aucune pratique de conservation), ce qui surestime l'érosion là où il existe des terrasses ou un labour en courbes de niveau.
- La variante C par NDVI annuel moyen donne un facteur C nettement plus élevé que les valeurs de la littérature ; la variante par table dépend de la précision de la classification WorldCover (confusion entre cultures et prairies) et des valeurs choisies.
- Le facteur LS est limité à 50 : les quelques valeurs supérieures (falaises, bruit du MNT de surface) sont écrêtées.
- Le coefficient Y d'érodibilité des roches, normalement déduit de la lithologie, est remplacé par un indicateur dérivé du facteur K (donc de SoilGrids) : il ne tient pas compte de la nature des roches (marnes, schistes) qui domine l'érosion dans le Prérif.
- Le coefficient phi (type et étendue de l'érosion), normalement issu d'observations de terrain ou d'images, est estimé à partir du NDVI : il traduit la couverture végétale plutôt que l'érosion observée.
- La méthode a été conçue pour des bassins entiers (coefficients moyens) ; son application pixel par pixel à 30 m est une adaptation SIG courante mais plus bruitée. La pente est lissée sur 150 m pour s'approcher d'une pente moyenne d'unité.
- Aucune validation par des mesures de terrain (envasement de barrages, stations hydrométriques) n'a été faite.
- La MUSLE est une équation d'événement, conçue pour des bassins de petite taille et calée sur des données de terrain ; son application à des sous-bassins de plusieurs centaines de km2, sur des pluies quotidiennes très lissées (0,5 degré, rééchelonnées sur WorldClim), est une approximation.
- Les groupes hydrologiques du sol sont déduits de la texture SoilGrids (sans mesure d'infiltration) et la condition d'humidité est supposée normale. Les CN viennent de tables américaines (TR-55) appliquées au Maroc.
- Le temps de concentration est estimé avec la formule de Kirpich à partir de la longueur du sous-bassin (rectangle englobant) et de son dénivelé : il peut être éloigné du cheminement réel de l'eau. Le facteur de fragments grossiers (CFRG) est pris égal à 1.
- Le résultat est une érosion moyenne par sous-bassin, et non une carte à 30 m.
- Les trois méthodes ne mesurent pas exactement la même chose : RUSLE et Gavrilović donnent une érosion brute (sol arraché), la MUSLE une production de sédiments par sous-bassin. Leur écart de niveau (rapport d'environ 0,2 entre MUSLE et RUSLE) est donc attendu ; l'accord se juge surtout sur la répartition spatiale des sous-bassins les plus érodés.
- Aucune des trois méthodes n'a été validée par des mesures (envasement de barrages, transport solide aux stations hydrométriques) : cette validation reste à faire et constitue la principale limite.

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
- Desmet, P.J.J., Govers, G. (1996). A GIS procedure for automatically calculating the USLE LS factor on topographically complex landscape units. Journal of Soil and Water Conservation, 51(5), 427-433.
- McCool, D.K., Brown, L.C., Foster, G.R., Mutchler, C.K., Meyer, L.D. (1987). Revised slope steepness factor for the Universal Soil Loss Equation. Transactions of the ASAE, 30(5), 1387-1396.
- Panagos, P., Borrelli, P., Meusburger, K. (2015). A new European slope length and steepness factor (LS-factor) for modeling soil erosion by water. Geosciences, 5(2), 117-126.
- Van der Knijff, J.M., Jones, R.J.A., Montanarella, L. (2000). Soil erosion risk assessment in Europe. EUR 19044 EN, Office for Official Publications of the European Communities.
- Lindsay, J.B. (2016). Whitebox GAT: A case study in geomorphometric analysis. Computers & Geosciences, 95, 75-84.
- Renard, K.G., Foster, G.R., Weesies, G.A., McCool, D.K., Yoder, D.C. (1997). Predicting soil erosion by water: a guide to conservation planning with the Revised Universal Soil Loss Equation (RUSLE). USDA Agriculture Handbook 703.
- Panagos, P., Borrelli, P., Meusburger, K., Alewell, C., Lugato, E., Montanarella, L. (2015). Estimating the soil erosion cover-management factor at the European scale. Land Use Policy, 48, 38-50. https://doi.org/10.1016/j.landusepol.2015.05.021
- Gavrilović, Z. (1988). Use of an empirical method (erosion potential method) for calculating sediment production and transportation in unstudied or torrential streams. International Conference on River Regime, 411-422.
- Dragičević, N., Karleuša, B., Ožanić, N. (2016). A review of the Gavrilović method (Erosion Potential Method) application. Građevinar, 68(9), 715-725.
- El Motaki, H., El-Fengour, A., Ouiaboub, L., El-Fengour, M. (2025). Soil erosion assessment using EPM model in Onsar Wadi basin in the Prerif mountains, Morocco. Cadernos de Geografia, 52. https://dx.doi.org/10.14195/0871-1623_52_5
- Williams, J.R. (1975). Sediment-yield prediction based on watershed hydrology. Transactions of the ASAE, 18(6), 1100-1104.
- Neitsch, S.L., Arnold, J.G., Kiniry, J.R., Williams, J.R. (2011). Soil and Water Assessment Tool Theoretical Documentation, Version 2009. Texas Water Resources Institute.
- USDA Soil Conservation Service (1986). Urban Hydrology for Small Watersheds (TR-55).
- Kirpich, Z.P. (1940). Time of concentration of small agricultural watersheds. Civil Engineering, 10(6), 362.
- NASA Langley Research Center, POWER Project. https://power.larc.nasa.gov