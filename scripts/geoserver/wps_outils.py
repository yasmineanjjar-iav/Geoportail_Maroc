"""Outils pour appeler le traitement WPS ras:RasterZonalStatistics de GeoServer.
Les pixels « sans données » (-9999) sont exclus grâce à une couche de classes (entrée classification) :
les lignes de la classe 0 sont écartées puis les classes 1 à n sont regroupées."""
import json
import re
from urllib.parse import quote
from xml.sax.saxutils import escape

import requests

BASE = "http://localhost:8080/geoserver"
WS = "geoportail"
BBOX = (-6.7755, 33.0144, -3.7731, 35.1483)      # ouest, sud, est, nord
LARGEUR, HAUTEUR = 1000, 711                     # raster ramené à environ 300 m (lit les pyramides, peu de mémoire)
CLASSES = {"erosion_rusle_t_ha_an": "erosion_rusle_classes",
           "erosion_gavrilovic_m3_km2_an": "erosion_gavrilovic_classes"}


def _attr(texte):
    return escape(texte, {'"': "&quot;"})


def url_wcs(couche):
    return (f"http://geoserver/wcs?service=WCS&version=1.0.0&request=GetCoverage&coverage={WS}:{couche}"
            f"&crs=EPSG:4326&bbox={BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]}&width={LARGEUR}&height={HAUTEUR}&format=GeoTIFF")


def url_wfs(filtre_cql):
    url = (f"http://geoserver/wfs?service=WFS&version=1.0.0&request=GetFeature"
           f"&typeName={WS}:erosion_sousbassins&outputFormat=GML2")
    if filtre_cql:
        url += "&CQL_FILTER=" + quote(filtre_cql, safe="")
    return url


def requete_xml(couche, filtre_cql=None, geojson=None):
    """Requête WPS Execute. Les zones viennent d'un filtre sur les sous-bassins (ou d'un GeoJSON, non accepté
    par le GeoServer 2.8 utilisé)."""
    if geojson is None:
        zones = ('<wps:Reference mimeType="text/xml; subtype=wfs-collection/1.0" '
                 f'xlink:href="{_attr(url_wfs(filtre_cql))}" method="GET"/>')
    else:
        zones = ('<wps:Data><wps:ComplexData mimeType="application/json"><![CDATA['
                 + json.dumps(geojson) + ']]></wps:ComplexData></wps:Data>')
    classes = ""
    if couche in CLASSES:
        classes = ('<wps:Input><ows:Identifier>classification</ows:Identifier>'
                   f'<wps:Reference mimeType="image/tiff" xlink:href="{_attr(url_wcs(CLASSES[couche]))}" method="GET"/>'
                   '</wps:Input>')
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<wps:Execute version="1.0.0" service="WPS" xmlns:wps="http://www.opengis.net/wps/1.0.0" '
            'xmlns:ows="http://www.opengis.net/ows/1.1" xmlns:xlink="http://www.w3.org/1999/xlink">'
            '<ows:Identifier>ras:RasterZonalStatistics</ows:Identifier><wps:DataInputs>'
            '<wps:Input><ows:Identifier>data</ows:Identifier>'
            f'<wps:Reference mimeType="image/tiff" xlink:href="{_attr(url_wcs(couche))}" method="GET"/></wps:Input>'
            f'<wps:Input><ows:Identifier>zones</ows:Identifier>{zones}</wps:Input>{classes}'
            '</wps:DataInputs><wps:ResponseForm><wps:RawDataOutput mimeType="application/json">'
            '<ows:Identifier>statistics</ows:Identifier></wps:RawDataOutput></wps:ResponseForm></wps:Execute>')


def fusionner(lignes, filtrer_classes):
    """Regroupe les lignes (une par classe) en une seule statistique, en écartant la classe 0 (sans données)."""
    utiles = []
    for p in lignes:
        cle = next((k for k in p if k.lower().startswith("class")), None)
        if filtrer_classes and cle is not None:
            if p[cle] is None or float(p[cle]) == 0:
                continue
        utiles.append(p)
    if not utiles:
        raise RuntimeError("aucune valeur valide dans la zone")
    n = sum(float(p["count"]) for p in utiles)
    somme = sum(float(p["sum"]) for p in utiles)
    moyenne = somme / n
    variance = sum(float(p["count"]) * (float(p["stddev"]) ** 2 + float(p["avg"]) ** 2) for p in utiles) / n - moyenne ** 2
    return dict(count=n, min=min(float(p["min"]) for p in utiles), max=max(float(p["max"]) for p in utiles),
                sum=somme, avg=moyenne, stddev=max(variance, 0.0) ** 0.5)


def zonal_stats(couche, filtre_cql=None, geojson=None, session=None):
    """Renvoie [statistique] (count, min, max, sum, avg, stddev) de la zone décrite par le filtre CQL."""
    envoyeur = session if session is not None else requests
    r = envoyeur.post(f"{BASE}/wps", data=requete_xml(couche, filtre_cql, geojson).encode("utf-8"),
                      headers={"Content-Type": "text/xml"}, timeout=600)
    try:
        lignes = [e["properties"] for e in r.json()["features"]]
    except Exception:
        texte = re.sub(r"\s+", " ", r.text)[:300]
        raise RuntimeError(f"WPS : code {r.status_code} {texte}")
    return [fusionner(lignes, couche in CLASSES)]