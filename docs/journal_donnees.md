# Journal des données

## Données téléchargées (brutes)

| Donnée | Source | Lien | Date de téléchargement | Résolution / échelle | Licence | Fichier |
|---|---|---|---|---|---|---|
| Limites administratives du Maroc (régions et provinces) | geoBoundaries | https://www.geoboundaries.org | 10/11/2026 | vecteur, ADM1 et ADM2 | Open Data Commons Open Database License 1.0 | data/raw/limites/geoBoundaries-MAR-ADM1 et data/raw/limites/geoBoundaries-MAR-ADM2 |
| Bassins versants d'Afrique | HydroBASINS (HydroSHEDS), version Standard, Africa | https://hydrosheds.org/page/hydrobasins | 10/11/2026 | vecteur, niveaux 1 à 12 (niveau 6 utilisé) | licence HydroSHEDS : usage libre avec citation | data/raw/limites/hybas_af_lev01-12_v1c |
| MNT (relief) | Copernicus GLO-30 (COP30) via l'API OpenTopography | https://portal.opentopography.org | 10/11/2026 | 30 m, rectangle S 32.8 / N 35.3 / O -7.0 / E -3.5 | licence Copernicus, citation obligatoire | data/raw/mnt/mnt_sebou_cop30.tif |

## Données produites ou dérivées

| Donnée | Obtenue à partir de | Méthode | Outil | SCR | Fichier |
|---|---|---|---|---|---|
| Zone test (bassin du Sebou) | HydroBASINS niveau 6 | sélection par l'expression "MAIN_BAS" = 1060029700 (somme de SUB_AREA vérifiée, environ 38 000 km2), export | QGIS | EPSG:26191 | data/processed/zone_etude/zone_test_sebou.gpkg |
| MNT découpé | mnt_sebou_cop30.tif + zone_test_sebou | découpage selon masque, NoData -9999 | QGIS (GDAL) | EPSG:4326 | data/processed/zone_etude/mnt_sebou_decoupe_4326.tif |
| MNT reprojeté | mnt_sebou_decoupe_4326.tif | reprojection, rééchantillonnage bilinéaire, pixel 30 m | QGIS (GDAL Warp) | EPSG:26191 | data/processed/zone_etude/mnt_sebou_26191.tif |

## Limites et remarques
- Le MNT Copernicus est un modèle numérique de surface (DSM) : il inclut la canopée et le bâti, pas seulement le sol.
- Le Sebou est une zone test : les mêmes scripts seront ensuite appliqués à tout le Maroc.

## Références
- Lehner, B., Grill, G. (2013). Global river hydrography and network routing. Hydrological Processes, 27(15), 2171-2186. https://doi.org/10.1002/hyp.9740
- European Space Agency (2024). Copernicus Global Digital Elevation Model. Distribué par OpenTopography. https://doi.org/10.5069/G9028PQB
- Runfola, D. et al. (2020). geoBoundaries: A global database of political administrative boundaries. PLoS ONE 15(4): e0231866.