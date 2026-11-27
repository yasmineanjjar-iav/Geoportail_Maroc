"""Étape 20 : métadonnées ISO 19115 (encodage ISO 19139) de toutes les couches du géoportail.
Génère une fiche XML par couche (geoserver/metadata_iso), les copie dans le dossier www de GeoServer, relie chaque couche
à sa fiche (lien de métadonnées ISO19115:2003), ajoute mots-clés et attribution, puis vérifie le résultat."""
import getpass
import re
import shutil
import sys
import uuid
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
import requests

# ============ les coordonnées du responsable des données ============
CONTACT = dict(
    nom="Anjjar Yasmine",
    organisation="Institut Agronomique et Vétérinaire Hassan II (IAV)",
    courriel="yasmine.anjjar@iav.ac.ma",
    ville="Rabat",
    pays="Maroc",
)
# ================================================================================

BASE = "http://localhost:8080/geoserver"
WS = "geoportail"
RACINE = Path(__file__).resolve().parents[2]
XML_DIR = RACINE / "geoserver" / "metadata_iso"
TAB = RACINE / "docs" / "rapport" / "tableaux"
WWW = Path(r"C:\ProgramData\Boundless\OpenGeo\geoserver\www\metadata")
XML_DIR.mkdir(parents=True, exist_ok=True)
TAB.mkdir(parents=True, exist_ok=True)
AUJOURDHUI = date.today().isoformat()
BBOX_G = (-6.7755, -3.7731, 33.0144, 35.1483)        # ouest, est, sud, nord (grille des cartes d'érosion et d'AGB)
BBOX_C = (-7.0, -3.5, 32.75, 35.5)                   # grille des projections climatiques

# ------------------------------------------------------------------ sources
SRC = dict(
    dem=dict(nom="Copernicus DEM GLO-30 (COP30), distribué par OpenTopography", annee="2021",
             url="https://doi.org/10.5069/G9028PQB", licence="Licence Copernicus DEM, citation de l'ESA et de Copernicus obligatoire"),
    worldclim=dict(nom="WorldClim 2.1 (Fick et Hijmans, 2017), moyennes mensuelles 1970-2000", annee="2017",
                   url="https://doi.org/10.1002/joc.5086", licence="Usage académique et non commercial, citation obligatoire"),
    soilgrids=dict(nom="SoilGrids 2.0 (Poggio et al., 2021)", annee="2021", url="https://doi.org/10.5194/soil-7-217-2021",
                   licence="CC BY 4.0"),
    worldcover=dict(nom="ESA WorldCover 2021 v200 (Zanaga et al., 2022)", annee="2022",
                    url="https://doi.org/10.5281/zenodo.7254221", licence="CC BY 4.0"),
    s2=dict(nom="Sentinel-2 L2A 2025 via le catalogue Earth Search (Element84)", annee="2025",
            url="https://earth-search.aws.element84.com/v1", licence="Données Copernicus Sentinel, accès libre"),
    hydrobasins=dict(nom="HydroBASINS, niveau 8 (Lehner et Grill, 2013)", annee="2013", url="https://doi.org/10.1002/hyp.9740",
                     licence="Licence HydroSHEDS, usage libre avec citation"),
    power=dict(nom="NASA POWER, pluie quotidienne PRECTOTCORR 2015-2024", annee="2024", url="https://power.larc.nasa.gov",
               licence="Données ouvertes de la NASA, citation du projet POWER"),
    cci=dict(nom="ESA Biomass CCI v6.0, année 2022 (Santoro et Cartus, 2025)", annee="2025",
             url="https://doi.org/10.5285/95913ffb6467447ca72c4e9d8cf30501",
             licence="Conditions d'utilisation ESA CCI Biomass, citation obligatoire"),
    gddp=dict(nom="NEX-GDDP-CMIP6 (Thrasher et al., 2022)", annee="2022", url="https://doi.org/10.1038/s41597-022-01393-4",
              licence="CC0"),
)
LICENCE_DERIVEE = ("Données dérivées produites dans un cadre pédagogique (projet de web mapping, 2026) ; usage académique et non "
                   "commercial ; citation des sources listées dans la généalogie obligatoire.")
LIM_EROSION = ("Estimation modélisée, sans validation par des mesures de terrain ; incertitude liée aux facteurs d'entrée ; "
               "périodes de référence hétérogènes (climat 1970-2000, occupation du sol 2021, NDVI 2025). Zone test : bassin du Sebou.")

E_R = "Facteur R : méthode de Renard et Freimund (1994) à partir de la pluie annuelle WorldClim (R = 0,0483 P^1,61 si P < 850 mm, sinon R = 587,8 - 1,219 P + 0,004105 P²)."
E_K = "Facteur K : équation de Williams (1995) à partir du sable, du limon, de l'argile et du carbone organique SoilGrids moyennés sur 0-30 cm (unités SI, x 0,1317)."
E_LS = ("Facteur LS : pente de Horn sur le MNT, remplissage des dépressions et accumulation des flux D8 (WhiteboxTools), L de Desmet et "
        "Govers (1996), S de McCool et al. (1987), longueur de pente limitée à 333 m, LS limité à 50.")
E_CT = ("Facteur C par table selon la classe WorldCover (variante centrale : arbres 0,01 ; arbustes 0,10 ; prairies 0,12 ; cultures "
        "0,25 ; sol nu 0,50 ; zones humides 0,01) ; facteur P = 1.")
E_A = "Perte de sol A = R x K x LS x C x P à 30 m (EPSG:26191), puis reprojection en EPSG:4326 (pixel de 0,0003 degré)."
E_G = ("Méthode de Gavrilović : Z = Y x X x (phi + racine(I)) et W = T x H x pi x Z^1,5 (m3/km2/an) ; X par table de Gavrilović (1988) selon "
       "WorldCover (variante centrale), Y mis à l'échelle de 0,2 à 0,9 à partir de K, phi = 0,9 - 1,6 x NDVI, pente lissée sur 150 m ; "
       "reprojection en EPSG:4326.")
E_GCL = "Classes de W : <= 50 ; 50-500 ; 500-1500 ; 1500-5000 ; 5000-20000 ; > 20000 m3/km2/an."
E_ACL = "Classes de A : < 5 ; 5-10 ; 10-20 ; 20-50 ; > 50 t/ha/an."


def couche(nom, titre, resume, mots, cat, resolution, unite, sources, etapes, limites, bbox=BBOX_G, temporel=None, fmt="GeoTIFF",
           genre="raster", licence=LICENCE_DERIVEE, attribution=None, store=None):
    return dict(nom=nom, store=store or nom, titre=titre, resume=resume, mots=mots, cat=cat, resolution=resolution, unite=unite,
                sources=[SRC[s] for s in sources], etapes=etapes, limites=limites, bbox=bbox, temporel=temporel, fmt=fmt,
                genre=genre, licence=licence, attribution=attribution)


M_ER = ["érosion des sols", "perte de sol", "bassin du Sebou", "Maroc"]
M_CL = ["changement climatique", "projections climatiques", "CMIP6", "bassin du Sebou", "Maroc"]
M_AGB = ["biomasse aérienne", "AGB", "forêt", "carbone", "bassin du Sebou", "Maroc"]
CAT = []
CAT += [
    couche("erosion_rusle_t_ha_an", "Érosion RUSLE (t/ha/an), bassin du Sebou",
           "Perte de sol annuelle estimée par l'équation RUSLE (facteur C par table d'occupation du sol, variante centrale), à 30 m, en "
           "t/ha/an ; moyenne du bassin 24 t/ha/an (de 13 à 45 selon le facteur C).", M_ER + ["RUSLE"], "geoscientificInformation", 30,
           "t/ha/an", ["worldclim", "soilgrids", "dem", "worldcover"], [E_R, E_K, E_LS, E_CT, E_A], LIM_EROSION),
    couche("erosion_rusle_classes", "Classes d'érosion RUSLE, bassin du Sebou",
           "Classes d'érosion déduites de la carte RUSLE : 1 très faible (< 5 t/ha/an), 2 faible (5-10), 3 modérée (10-20), 4 forte "
           "(20-50), 5 très forte (> 50).", M_ER + ["RUSLE", "classes"], "geoscientificInformation", 30, "classes 1 à 5",
           ["worldclim", "soilgrids", "dem", "worldcover"], [E_R, E_K, E_LS, E_CT, E_A, E_ACL], LIM_EROSION),
    couche("erosion_gavrilovic_m3_km2_an", "Production de sédiments de Gavrilović (m3/km2/an), bassin du Sebou",
           "Production de sédiments estimée par la méthode de Gavrilović (Erosion Potential Method), variante centrale, à 30 m ; "
           "moyenne 2 483 m3/km2/an (de 1 595 à 3 523 selon le coefficient X).", M_ER + ["Gavrilović", "EPM"],
           "geoscientificInformation", 30, "m3/km2/an", ["worldclim", "soilgrids", "dem", "worldcover", "s2"], [E_G], LIM_EROSION),
    couche("erosion_gavrilovic_classes", "Classes d'érosion de Gavrilović, bassin du Sebou",
           "Classes de production de sédiments de la méthode de Gavrilović : 1 négligeable à 6 très forte.",
           M_ER + ["Gavrilović", "classes"], "geoscientificInformation", 30, "classes 1 à 6",
           ["worldclim", "soilgrids", "dem", "worldcover", "s2"], [E_G, E_GCL], LIM_EROSION),
    couche("facteur_R", "Facteur R de RUSLE (érosivité des pluies)",
           "Facteur R (MJ mm ha-1 h-1 an-1) estimé à partir de la pluie annuelle WorldClim ; résolution native de 1 km ré-échantillonnée "
           "sur la grille de 30 m.", M_ER + ["facteur R", "érosivité des pluies"], "climatologyMeteorologyAtmosphere", 1000,
           "MJ mm ha-1 h-1 an-1", ["worldclim"], [E_R],
           "Les équations de Renard et Freimund ont été calibrées aux États-Unis ; pluie moyenne 1970-2000 sans données d'intensité.",
           attribution=("WorldClim 2.1", "https://worldclim.org")),
    couche("facteur_K", "Facteur K de RUSLE (érodibilité du sol)",
           "Facteur K (t ha h ha-1 MJ-1 mm-1) calculé à partir de la texture et du carbone organique SoilGrids (0-30 cm) ; résolution "
           "native de 250 m ré-échantillonnée sur la grille de 30 m.", M_ER + ["facteur K", "érodibilité", "sol"],
           "geoscientificInformation", 250, "t ha h ha-1 MJ-1 mm-1", ["soilgrids"], [E_K],
           "SoilGrids est une estimation modélisée, peu précise en montagne ; les pixels sans valeur (eau, bâti) sont comblés par le plus proche voisin.",
           attribution=("SoilGrids 2.0 (ISRIC)", "https://soilgrids.org")),
    couche("facteur_LS", "Facteur LS de RUSLE (longueur et inclinaison de pente)",
           "Facteur LS (sans unité) calculé sur le MNT à 30 m.", M_ER + ["facteur LS", "pente"], "elevation", 30, "sans unité",
           ["dem"], [E_LS], "Calculé sur un modèle de surface (inclut la canopée) ; écoulement D8 ; valeurs supérieures à 50 écrêtées."),
    couche("facteur_C_ndvi", "Facteur C de RUSLE déduit du NDVI",
           "Facteur C (0 à 1) calculé à partir du NDVI moyen 2025 (Van der Knijff et al., 2000).", M_ER + ["facteur C", "végétation", "NDVI"],
           "imageryBaseMapsEarthCover", 30, "sans unité (0 à 1)", ["s2", "worldcover"],
           ["Facteur C = exp(-2 NDVI / (1 - NDVI)), NDVI limité à 0-0,85, C limité à 0,001-1 ; pixels sans NDVI comblés par la moyenne de leur classe ; eau et bâti non modélisés."],
           "Surestime C en climat semi-aride avec un NDVI annuel moyen (C moyen de 0,41, supérieur aux valeurs de la littérature).",
           temporel=("2025-01-01", "2025-12-31")),
    couche("ndvi_moyen_2025", "NDVI moyen annuel 2025 (Sentinel-2), bassin du Sebou",
           "NDVI moyen de l'année 2025 à 30 m, construit à partir de la scène Sentinel-2 la moins nuageuse de chaque mois et de chaque tuile.",
           ["NDVI", "végétation", "Sentinel-2", "bassin du Sebou", "Maroc"], "imageryBaseMapsEarthCover", 30, "sans unité (-1 à 1)", ["s2"],
           ["Scènes Sentinel-2 L2A (nuages < 40 %), une par mois et par tuile ; masque SCL (classes 4 et 5) ; NDVI par scène puis moyenne annuelle (au moins 3 observations par pixel) ; grille de 30 m."],
           "Moyenne annuelle qui masque la saisonnalité ; masque de nuages imparfait.", temporel=("2025-01-01", "2025-12-31"),
           attribution=("Contains modified Copernicus Sentinel data (2025)", "https://sentinels.copernicus.eu")),
    couche("occupation_sol_2021", "Occupation du sol 2021 (ESA WorldCover), bassin du Sebou",
           "Occupation du sol WorldCover 2021 (10 m) ramenée à 30 m par classe majoritaire : 10 arbres, 20 arbustes, 30 prairies, 40 cultures, "
           "50 zones bâties, 60 sol nu, 80 eau, 90 zones humides.", ["occupation du sol", "WorldCover", "bassin du Sebou", "Maroc"],
           "imageryBaseMapsEarthCover", 30, "codes WorldCover", ["worldcover"],
           ["Carte WorldCover 2021 (10 m) lue sur le stockage AWS, ré-échantillonnée à 30 m par classe majoritaire sur la grille du MNT, puis reprojetée en EPSG:4326."],
           "Classification automatique : confusions fréquentes entre cultures, prairies et arbustes.", temporel=("2021-01-01", "2021-12-31"),
           licence="CC BY 4.0 ; citation : ESA WorldCover project 2021, Zanaga et al. (2022).",
           attribution=("© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium",
                        "https://esa-worldcover.org")),
    couche("mnt_altitude_m", "Altitude (MNT Copernicus GLO-30), bassin du Sebou",
           "Modèle numérique de surface de 30 m, découpé sur le bassin du Sebou.", ["altitude", "MNT", "bassin du Sebou", "Maroc"],
           "elevation", 30, "m", ["dem"],
           ["MNT Copernicus GLO-30 découpé selon le bassin du Sebou (HydroBASINS niveau 6), reprojeté en EPSG:26191 (bilinéaire, 30 m) puis en EPSG:4326."],
           "Modèle de surface : inclut la canopée et le bâti.", licence=SRC["dem"]["licence"],
           attribution=("Copernicus DEM GLO-30 © ESA, via OpenTopography", "https://doi.org/10.5069/G9028PQB")),
    couche("erosion_sousbassins", "Sous-bassins : érosion par trois méthodes (RUSLE, Gavrilović, MUSLE)",
           "41 sous-bassins du bassin du Sebou avec l'érosion moyenne (t/ha/an) par RUSLE, Gavrilović et MUSLE, les classes, les rangs et le "
           "nombre de méthodes qui placent le sous-bassin parmi les 10 plus érodés.", M_ER + ["RUSLE", "Gavrilović", "MUSLE", "sous-bassins"],
           "geoscientificInformation", None, "t/ha/an", ["hydrobasins", "worldclim", "soilgrids", "worldcover", "power", "dem"],
           ["Sous-bassins HydroBASINS niveau 8 couvrant au moins 50 % de la zone ; moyennes de K, LS, C, pluie et courbe-nombre ; érosion moyenne RUSLE et Gavrilović issue des cartes à 30 m.",
            "MUSLE (Williams, 1975) simulée au jour le jour sur 10 ans de pluies NASA POWER mises à l'échelle de WorldClim, ruissellement par SCS-CN, débit de pointe par la formule rationnelle modifiée, temps de concentration de Kirpich.",
            "Classes, rangs et indice de consensus (nombre de méthodes plaçant le sous-bassin parmi les 10 plus érodés)."],
           LIM_EROSION + " La MUSLE estime la production de sédiments et non l'érosion brute : ses valeurs sont plus faibles.",
           fmt="Shapefile", genre="vector"),
    couche("agb_methode2_rf", "Biomasse aérienne (AGB), méthode 2 : forêt aléatoire",
           "AGB (t/ha) des arbres et arbustes, estimée à 30 m par une forêt aléatoire calibrée sur ESA CCI Biomass ; validation croisée "
           "spatiale : R2 = 0,41 et RMSE = 21 t/ha.", M_AGB, "biota", 30, "t/ha", ["cci", "s2", "dem", "worldclim", "worldcover"],
           ["Échantillon d'un pixel sur 10 (60 000 points) des arbres et arbustes ; forêt aléatoire de 100 arbres (scikit-learn) sur NDVI 2025, altitude, pente, pluie, température et type de couvert, calibrée sur l'AGB CCI 2022.",
            "Validation croisée spatiale en 5 plis par blocs de 25 km : R2 = 0,41, RMSE = 20,9 t/ha ; cartographie à 30 m des classes 10 et 20 de WorldCover."],
           "Calibrée sur un produit existant et non sur des inventaires ; surestime les faibles biomasses et sous-estime les fortes (saturation) ; classes WorldCover 2021, NDVI 2025, AGB CCI 2022.",
           temporel=("2022-01-01", "2022-12-31"), licence=SRC["cci"]["licence"] + " " + LICENCE_DERIVEE,
           attribution=("Calibration : ESA Biomass CCI v6.0 (Santoro et Cartus, 2025)", "https://doi.org/10.5285/95913ffb6467447ca72c4e9d8cf30501")),
    couche("agb_methode1_ndvi", "Biomasse aérienne (AGB), méthode 1 : relation NDVI",
           "AGB (t/ha) des arbres et arbustes, estimée à 30 m par une relation entre le NDVI et l'AGB ajustée par classe ; R2 = 0,22 et RMSE = 24 t/ha.",
           M_AGB, "biota", 30, "t/ha", ["cci", "s2", "worldcover"],
           ["Relation AGB = a x (1 - exp(-k x NDVI)) ajustée par classe (arbres, arbustes) sur un échantillon de l'AGB CCI 2022 ; validation croisée spatiale par blocs de 25 km : R2 = 0,22, RMSE = 24,1 t/ha."],
           "Pour les arbres l'ajustement atteint la borne du paramètre : relation quasi linéaire et peu explicative (R2 = 0,16).",
           temporel=("2022-01-01", "2022-12-31"), licence=SRC["cci"]["licence"] + " " + LICENCE_DERIVEE,
           attribution=("Calibration : ESA Biomass CCI v6.0 (Santoro et Cartus, 2025)", "https://doi.org/10.5285/95913ffb6467447ca72c4e9d8cf30501")),
    couche("agb_cci_reference", "Biomasse aérienne (AGB), référence ESA CCI Biomass v6.0 (2022)",
           "AGB (t/ha) du produit ESA CCI Biomass v6.0 pour 2022, ré-échantillonnée de 100 m à 30 m sur le rectangle englobant le bassin du Sebou.",
           M_AGB + ["ESA CCI"], "biota", 100, "t/ha", ["cci"],
           ["Produit ESA CCI Biomass v6.0 (2022, 100 m) récupéré sur Google Earth Engine pour le rectangle englobant le Sebou, ré-échantillonné à 30 m (bilinéaire)."],
           "Produit de référence avec une incertitude annoncée de l'ordre de 17 t/ha pour les arbres.", temporel=("2022-01-01", "2022-12-31"),
           licence=SRC["cci"]["licence"],
           attribution=("© ESA Biomass CCI v6.0 (Santoro et Cartus, 2025)", "https://doi.org/10.5285/95913ffb6467447ca72c4e9d8cf30501")),
    couche("agb_methode2_classes", "Classes de biomasse aérienne (méthode 2)",
           "Classes d'AGB de la méthode 2 : 1 moins de 10 t/ha, 2 de 10 à 30, 3 de 30 à 60, 4 de 60 à 100, 5 plus de 100.", M_AGB + ["classes"],
           "biota", 30, "classes 1 à 5", ["cci", "s2", "dem", "worldclim", "worldcover"],
           ["Classes d'AGB (< 10, 10-30, 30-60, 60-100, > 100 t/ha) déduites de la carte de la méthode 2."],
           "Mêmes limites que la méthode 2.", temporel=("2022-01-01", "2022-12-31"), licence=SRC["cci"]["licence"] + " " + LICENCE_DERIVEE),
]
NOMS_VAR = {"dT": ("variation de la température moyenne annuelle", "°C"), "dP": ("variation de la pluie annuelle", "%"),
            "secheresse": ("fréquence des années sèches (SPI annuel <= -1)", "% des années")}
NOMS_SC = {"ssp245": "SSP2-4.5", "ssp585": "SSP5-8.5"}
for v, (lib, unite) in NOMS_VAR.items():
    for s, nom_s in NOMS_SC.items():
        CAT.append(couche(
            f"proj_{v}_{s}", f"Projections climatiques : {lib}, {nom_s}",
            f"{lib[0].upper() + lib[1:]} ({unite}) du bassin du Sebou selon le scénario {nom_s}, moyenne de 3 modèles NEX-GDDP-CMIP6 ; fenêtres de 30 "
            "ans par rapport à 1985-2014. Dimension TIME : 1er juillet de l'année centrale (2000-07-01 : période de référence 1985-2014 ; "
            "2035-07-01 : 2021-2050 ; 2055-07-01 : 2041-2070 ; 2085-07-01 : 2071-2100).", M_CL + [nom_s], "climatologyMeteorologyAtmosphere", 25000,
            unite, ["gddp"],
            ["Séries annuelles de pluie (somme) et de température (moyenne) de 3 modèles pour 1985-2014 (historique) et 2015-2100 (scénarios), calculées par Google Earth Engine.",
             "Fenêtres de 30 ans tous les 5 ans comparées à 1985-2014 ; SPI annuel (loi gamma ajustée sur 1985-2014) ; moyenne des modèles ; interpolation bilinéaire de 0,25 à 0,0125 degré ; ImageMosaic avec dimension TIME."],
            "Seulement 3 modèles et 2 scénarios ; résolution d'origine de 25 km interpolée à l'affichage ; SPI annuel uniquement.",
            bbox=BBOX_C, temporel=("1985-01-01", "2100-12-31"), licence="CC0 ; " + LICENCE_DERIVEE,
            attribution=("NASA NEX-GDDP-CMIP6 (Thrasher et al., 2022)", "https://doi.org/10.1038/s41597-022-01393-4")))

# ------------------------------------------------------------------ construction du XML ISO 19139
CL = "http://standards.iso.org/ittf/PubliclyAvailableStandards/ISO_19139_Schemas/resources/codelist/ML_gmxCodelists.xml"


def cs(t):
    return f"<gco:CharacterString>{escape(str(t))}</gco:CharacterString>"


def code(element, valeur):
    return f'<gmd:{element} codeList="{CL}#{element}" codeListValue="{valeur}">{valeur}</gmd:{element}>'


def partie(role):
    c = CONTACT
    return ("<gmd:CI_ResponsibleParty>"
            f"<gmd:individualName>{cs(c['nom'])}</gmd:individualName><gmd:organisationName>{cs(c['organisation'])}</gmd:organisationName>"
            "<gmd:contactInfo><gmd:CI_Contact><gmd:address><gmd:CI_Address>"
            f"<gmd:city>{cs(c['ville'])}</gmd:city><gmd:country>{cs(c['pays'])}</gmd:country>"
            f"<gmd:electronicMailAddress>{cs(c['courriel'])}</gmd:electronicMailAddress>"
            "</gmd:CI_Address></gmd:address></gmd:CI_Contact></gmd:contactInfo>"
            f"<gmd:role>{code('CI_RoleCode', role)}</gmd:role></gmd:CI_ResponsibleParty>")


def en_ligne(url, protocole, nom, description, fonction):
    return ("<gmd:onLine><gmd:CI_OnlineResource>"
            f"<gmd:linkage><gmd:URL>{escape(url)}</gmd:URL></gmd:linkage><gmd:protocol>{cs(protocole)}</gmd:protocol>"
            f"<gmd:name>{cs(nom)}</gmd:name><gmd:description>{cs(description)}</gmd:description>"
            f"<gmd:function>{code('CI_OnLineFunctionCode', fonction)}</gmd:function></gmd:CI_OnlineResource></gmd:onLine>")


def xml_iso(c):
    ident = str(uuid.uuid5(uuid.NAMESPACE_URL, f"geoportail-maroc/{c['nom']}"))
    o, e, s, n = c["bbox"]
    temporel = ""
    if c["temporel"]:
        temporel = (f'<gmd:temporalElement><gmd:EX_TemporalExtent><gmd:extent><gml:TimePeriod gml:id="tp-{c["nom"]}">'
                    f'<gml:beginPosition>{c["temporel"][0]}</gml:beginPosition><gml:endPosition>{c["temporel"][1]}</gml:endPosition>'
                    "</gml:TimePeriod></gmd:extent></gmd:EX_TemporalExtent></gmd:temporalElement>")
    resolution = ""
    if c["resolution"]:
        resolution = (f'<gmd:spatialResolution><gmd:MD_Resolution><gmd:distance><gco:Distance uom="m">{c["resolution"]}</gco:Distance>'
                      "</gmd:distance></gmd:MD_Resolution></gmd:spatialResolution>")
    mots = "".join(f"<gmd:keyword>{cs(k)}</gmd:keyword>" for k in c["mots"])
    sources = "".join(
        "<gmd:source><gmd:LI_Source>" f"<gmd:description>{cs(x['nom'])}</gmd:description><gmd:sourceCitation><gmd:CI_Citation>"
        f"<gmd:title>{cs(x['nom'])}</gmd:title><gmd:date><gmd:CI_Date><gmd:date><gco:Date>{x['annee']}</gco:Date></gmd:date>"
        f"<gmd:dateType>{code('CI_DateTypeCode', 'publication')}</gmd:dateType></gmd:CI_Date></gmd:date>"
        f"<gmd:otherCitationDetails>{cs(x['url'] + ' ; ' + x['licence'])}</gmd:otherCitationDetails>"
        "</gmd:CI_Citation></gmd:sourceCitation></gmd:LI_Source></gmd:source>" for x in c["sources"])
    etapes = "".join(f"<gmd:processStep><gmd:LI_ProcessStep><gmd:description>{cs(t)}</gmd:description></gmd:LI_ProcessStep></gmd:processStep>"
                     for t in c["etapes"])
    wms = f"{BASE}/{WS}/wms?service=WMS&version=1.1.1&request=GetCapabilities"
    liens = en_ligne(wms, "OGC:WMS-1.1.1-http-get-capabilities", f"{WS}:{c['nom']}", f"Service WMS de GeoServer, couche {WS}:{c['nom']}", "download")
    if c["genre"] == "vector":
        liens += en_ligne(f"{BASE}/{WS}/wfs?service=WFS&version=1.1.0&request=GetCapabilities", "OGC:WFS-1.1.0-http-get-capabilities",
                          f"{WS}:{c['nom']}", "Service WFS de GeoServer (filtres CQL et BBOX)", "download")
    type_spatial = "vector" if c["genre"] == "vector" else "grid"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<gmd:MD_Metadata xmlns:gmd="http://www.isotc211.org/2005/gmd" xmlns:gco="http://www.isotc211.org/2005/gco" xmlns:gml="http://www.opengis.net/gml" xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.isotc211.org/2005/gmd http://schemas.opengis.net/iso/19139/20070417/gmd/gmd.xsd">
<gmd:fileIdentifier>{cs(ident)}</gmd:fileIdentifier>
<gmd:language><gmd:LanguageCode codeList="http://www.loc.gov/standards/iso639-2/" codeListValue="fre">fre</gmd:LanguageCode></gmd:language>
<gmd:characterSet>{code('MD_CharacterSetCode', 'utf8')}</gmd:characterSet>
<gmd:hierarchyLevel>{code('MD_ScopeCode', 'dataset')}</gmd:hierarchyLevel>
<gmd:contact>{partie('pointOfContact')}</gmd:contact>
<gmd:dateStamp><gco:Date>{AUJOURDHUI}</gco:Date></gmd:dateStamp>
<gmd:metadataStandardName>{cs('ISO 19115:2003/19139')}</gmd:metadataStandardName>
<gmd:metadataStandardVersion>{cs('1.0')}</gmd:metadataStandardVersion>
<gmd:referenceSystemInfo><gmd:MD_ReferenceSystem><gmd:referenceSystemIdentifier><gmd:RS_Identifier><gmd:code>{cs('http://www.opengis.net/def/crs/EPSG/0/4326')}</gmd:code></gmd:RS_Identifier></gmd:referenceSystemIdentifier></gmd:MD_ReferenceSystem></gmd:referenceSystemInfo>
<gmd:identificationInfo><gmd:MD_DataIdentification>
<gmd:citation><gmd:CI_Citation><gmd:title>{cs(c['titre'])}</gmd:title><gmd:date><gmd:CI_Date><gmd:date><gco:Date>{AUJOURDHUI}</gco:Date></gmd:date><gmd:dateType>{code('CI_DateTypeCode', 'creation')}</gmd:dateType></gmd:CI_Date></gmd:date><gmd:identifier><gmd:MD_Identifier><gmd:code>{cs(f'{WS}:{c["nom"]}')}</gmd:code></gmd:MD_Identifier></gmd:identifier><gmd:citedResponsibleParty>{partie('author')}</gmd:citedResponsibleParty></gmd:CI_Citation></gmd:citation>
<gmd:abstract>{cs(c['resume'])}</gmd:abstract>
<gmd:purpose>{cs("Projet de web mapping : géoportail environnemental et climatique du Maroc (zone test : bassin du Sebou).")}</gmd:purpose>
<gmd:status>{code('MD_ProgressCode', 'completed')}</gmd:status>
<gmd:pointOfContact>{partie('pointOfContact')}</gmd:pointOfContact>
<gmd:descriptiveKeywords><gmd:MD_Keywords>{mots}<gmd:type>{code('MD_KeywordTypeCode', 'theme')}</gmd:type></gmd:MD_Keywords></gmd:descriptiveKeywords>
<gmd:resourceConstraints><gmd:MD_LegalConstraints><gmd:useLimitation>{cs('Données de démonstration issues d un projet pédagogique : à utiliser avec les limites indiquées.')}</gmd:useLimitation><gmd:accessConstraints>{code('MD_RestrictionCode', 'otherRestrictions')}</gmd:accessConstraints><gmd:otherConstraints>{cs(c['licence'])}</gmd:otherConstraints></gmd:MD_LegalConstraints></gmd:resourceConstraints>
<gmd:spatialRepresentationType>{code('MD_SpatialRepresentationTypeCode', type_spatial)}</gmd:spatialRepresentationType>
{resolution}
<gmd:language><gmd:LanguageCode codeList="http://www.loc.gov/standards/iso639-2/" codeListValue="fre">fre</gmd:LanguageCode></gmd:language>
<gmd:characterSet>{code('MD_CharacterSetCode', 'utf8')}</gmd:characterSet>
<gmd:topicCategory><gmd:MD_TopicCategoryCode>{c['cat']}</gmd:MD_TopicCategoryCode></gmd:topicCategory>
<gmd:extent><gmd:EX_Extent><gmd:geographicElement><gmd:EX_GeographicBoundingBox><gmd:westBoundLongitude><gco:Decimal>{o}</gco:Decimal></gmd:westBoundLongitude><gmd:eastBoundLongitude><gco:Decimal>{e}</gco:Decimal></gmd:eastBoundLongitude><gmd:southBoundLatitude><gco:Decimal>{s}</gco:Decimal></gmd:southBoundLatitude><gmd:northBoundLatitude><gco:Decimal>{n}</gco:Decimal></gmd:northBoundLatitude></gmd:EX_GeographicBoundingBox></gmd:geographicElement>{temporel}</gmd:EX_Extent></gmd:extent>
<gmd:supplementalInformation>{cs('Unité : ' + str(c['unite']) + '. Limites : ' + c['limites'])}</gmd:supplementalInformation>
</gmd:MD_DataIdentification></gmd:identificationInfo>
<gmd:distributionInfo><gmd:MD_Distribution><gmd:distributionFormat><gmd:MD_Format><gmd:name>{cs(c['fmt'])}</gmd:name><gmd:version>{cs('1.0')}</gmd:version></gmd:MD_Format></gmd:distributionFormat><gmd:transferOptions><gmd:MD_DigitalTransferOptions>{liens}</gmd:MD_DigitalTransferOptions></gmd:transferOptions></gmd:MD_Distribution></gmd:distributionInfo>
<gmd:dataQualityInfo><gmd:DQ_DataQuality><gmd:scope><gmd:DQ_Scope><gmd:level>{code('MD_ScopeCode', 'dataset')}</gmd:level></gmd:DQ_Scope></gmd:scope><gmd:lineage><gmd:LI_Lineage><gmd:statement>{cs(' '.join(c['etapes']))}</gmd:statement>{etapes}{sources}</gmd:LI_Lineage></gmd:lineage></gmd:DQ_DataQuality></gmd:dataQualityInfo>
</gmd:MD_Metadata>
"""


# ------------------------------------------------------------------ génération des fiches
print(f"Génération de {len(CAT)} fiches ISO 19115 dans {XML_DIR}")
if "exemple.ma" in CONTACT["courriel"]:
    print("ATTENTION : l'adresse e-mail du responsable est encore celle par défaut (modifie CONTACT en haut du script).")
for c in CAT:
    (XML_DIR / f"{c['nom']}.xml").write_text(xml_iso(c), encoding="utf-8")

# copie vers le dossier www de GeoServer (servi à l'adresse /geoserver/www/metadata/)
copie_ok = True
try:
    WWW.mkdir(parents=True, exist_ok=True)
    for c in CAT:
        shutil.copy2(XML_DIR / f"{c['nom']}.xml", WWW / f"{c['nom']}.xml")
    print(f"Fiches copiées dans {WWW}")
except PermissionError:
    copie_ok = False
    print(f"\nCOPIE REFUSÉE par Windows vers {WWW}.\nCopie à la main le contenu du dossier {XML_DIR} dans ce dossier "
          "(explorateur Windows : accepte la demande d'autorisation administrateur), puis relance ce script.")
URL = lambda nom: f"{BASE}/www/metadata/{nom}.xml"

# ------------------------------------------------------------------ liens dans GeoServer (REST)
mot_de_passe = getpass.getpass("\nMot de passe de l'utilisateur 'admin' de GeoServer : ")
session = requests.Session()
session.auth = ("admin", mot_de_passe)


def api(methode, chemin, **kw):
    kw.setdefault("timeout", 300)
    return session.request(methode, f"{BASE}/rest{chemin}", **kw)


try:
    r = api("GET", "/about/version.xml")
except requests.ConnectionError:
    sys.exit("GeoServer ne répond pas sur localhost:8080 : lance-le puis relance le script.")
if r.status_code == 401:
    sys.exit("Mot de passe refusé.")
echecs = []
print("\nLiens de métadonnées, mots-clés et attributions :")
for c in CAT:
    mots = "<keywords>" + "".join(f"<string>{escape(k)}</string>" for k in c["mots"]) + "</keywords>"
    liens = (f"<metadataLinks><metadataLink><type>text/xml</type><metadataType>ISO19115:2003</metadataType>"
             f"<content>{escape(URL(c['nom']))}</content></metadataLink></metadataLinks>")
    if c["genre"] == "vector":
        chemin = f"/workspaces/{WS}/datastores/{c['store']}/featuretypes/{c['nom']}"
        corps = f"<featureType>{mots}{liens}<enabled>true</enabled><advertised>true</advertised></featureType>"
    else:
        try:
            cov = api("GET", f"/workspaces/{WS}/coveragestores/{c['store']}/coverages.json").json()["coverages"]["coverage"][0]["name"]
        except Exception:
            print(f"  {c['nom']:<32}couche introuvable dans GeoServer")
            echecs.append(c["nom"])
            continue
        chemin = f"/workspaces/{WS}/coveragestores/{c['store']}/coverages/{cov}"
        corps = f"<coverage>{mots}{liens}<enabled>true</enabled><advertised>true</advertised></coverage>"
    r = api("PUT", chemin, data=corps.encode("utf-8"), headers={"Content-Type": "text/xml"})
    etat = "OK" if r.status_code == 200 else f"ÉCHEC {r.status_code} {r.text[:150]}"
    if r.status_code != 200:
        echecs.append(c["nom"])
    if c["attribution"]:
        xml = (f"<layer><enabled>true</enabled><attribution><title>{escape(c['attribution'][0])}</title>"
               f"<href>{escape(c['attribution'][1])}</href></attribution></layer>")
        r2 = api("PUT", f"/layers/{WS}:{c['nom']}", data=xml.encode("utf-8"), headers={"Content-Type": "text/xml"})
        etat += "" if r2.status_code == 200 else f" (attribution non posée : {r2.status_code})"
    print(f"  {c['nom']:<32}{etat}")

# ------------------------------------------------------------------ vérifications
print("\nVérification des fiches XML (lues par HTTP depuis GeoServer, sinon depuis le disque) :")
NS = {"gmd": "http://www.isotc211.org/2005/gmd", "gco": "http://www.isotc211.org/2005/gco"}
lignes, valides = [], 0
for c in CAT:
    source = "HTTP"
    r = requests.get(URL(c["nom"]), timeout=60)
    if r.status_code == 200:
        texte = r.content
    else:
        source = f"disque (HTTP {r.status_code})"
        texte = (XML_DIR / f"{c['nom']}.xml").read_bytes()
    try:
        racine = ET.fromstring(texte)
        titre = racine.findtext(".//gmd:identificationInfo//gmd:citation//gmd:title/gco:CharacterString", namespaces=NS)
        resume = racine.findtext(".//gmd:abstract/gco:CharacterString", namespaces=NS)
        boite = racine.find(".//gmd:EX_GeographicBoundingBox", NS) is not None
        lignee = racine.findtext(".//gmd:LI_Lineage/gmd:statement/gco:CharacterString", namespaces=NS)
        mots_n = len(racine.findall(".//gmd:keyword", NS))
        ok = bool(titre and resume and boite and lignee and mots_n >= 3)
    except ET.ParseError as erreur:
        ok, titre, mots_n = False, f"XML invalide : {erreur}", 0
    valides += ok
    lignes.append(dict(couche=f"{WS}:{c['nom']}", fichier=f"geoserver/metadata_iso/{c['nom']}.xml", url=URL(c["nom"]),
                       mots_cles=mots_n, fiche_complete="oui" if ok else "non", lue_par=source))
    if not ok:
        print(f"  {c['nom']:<32}INCOMPLÈTE : {titre}")
print(f"  {valides}/{len(CAT)} fiches complètes (titre, résumé, étendue, généalogie, au moins 3 mots-clés)")
pd.DataFrame(lignes).to_csv(TAB / "metadonnees_iso19115_couches.csv", index=False, sep=";")

caps = requests.get(f"{BASE}/wms", params=dict(service="WMS", version="1.1.1", request="GetCapabilities"), timeout=300).text
avec_lien, dates_ok = 0, 0
for c in CAT:
    seg = re.search(rf"<Name>{WS}:{re.escape(c['nom'])}</Name>(.*?)(?=<Name>{WS}:|</Capability>)", caps, re.S)
    seg = seg.group(1) if seg else ""
    if re.search(r'<MetadataURL type="ISO19115:2003">', seg):
        avec_lien += 1
    elif seg:
        print(f"  {c['nom']:<32}sans lien de métadonnées dans le WMS (ou lien d'un autre type)")
    if c["nom"].startswith("proj_"):
        m = re.search(r'<Extent name="time"[^>]*>([^<]+)</Extent>', seg)
        n = len([d for d in m.group(1).split(",") if d.strip()]) if m else 0
        dates_ok += (n == 13)
        if n != 13:
            print(f"  {c['nom']:<32}dates TIME annoncées : {n} (13 attendues)")
print(f"\nWMS GetCapabilities : {avec_lien}/{len(CAT)} couches avec un lien de métadonnées ISO19115:2003, "
      f"{dates_ok}/6 mosaïques avec 13 dates TIME")

r = requests.get(f"{BASE}/csw", params=dict(service="CSW", version="2.0.2", request="GetCapabilities"), timeout=60)
print(f"Service CSW (catalogue) : code {r.status_code}", end="")
if r.status_code == 200:
    g = requests.get(f"{BASE}/csw", params=dict(service="CSW", version="2.0.2", request="GetRecords", typeNames="csw:Record",
                                                resultType="results", elementSetName="brief", maxRecords=5), timeout=120)
    m = re.search(r'numberOfRecordsMatched="(\d+)"', g.text)
    print(f", GetRecords : {m.group(1) + ' enregistrements' if m else 'réponse sans compte (voir le service dans le navigateur)'}")
else:
    print()
print(f"\nFiches ISO : {XML_DIR}\nTableau    : {TAB / 'metadonnees_iso19115_couches.csv'}")
print("\nTout est en place." if (not echecs and valides == len(CAT) and avec_lien == len(CAT) and dates_ok == 6)
      else "\nPoints à vérifier : " + (", ".join(echecs) if echecs else "voir les messages ci-dessus"))