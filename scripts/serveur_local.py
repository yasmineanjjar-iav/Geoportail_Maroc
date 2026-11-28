"""Serveur local du géoportail : sert le dossier web/ et relaie /geoserver/ vers GeoServer (localhost:8080),
ce qui évite les blocages CORS du navigateur. Arrêt : Ctrl + C."""
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import requests

WEB = (Path(__file__).resolve().parents[1] / "web").resolve()
GEOSERVER = "http://localhost:8080"
PORT = 8000


class Gestionnaire(BaseHTTPRequestHandler):
    def relayer(self):
        longueur = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(longueur) if longueur else None
        entetes = {k: v for k, v in self.headers.items() if k.lower() in ("content-type", "accept", "authorization")}
        try:
            r = requests.request(self.command, GEOSERVER + self.path, data=corps, headers=entetes, timeout=600)
        except requests.RequestException as erreur:
            self.send_error(502, f"GeoServer injoignable : {erreur}")
            return
        self.send_response(r.status_code)
        for cle, valeur in r.headers.items():
            if cle.lower() in ("content-type", "cache-control") or cle.lower().startswith("geowebcache"):
                self.send_header(cle, valeur)
        self.send_header("X-Temps-GeoServer-ms", str(int(r.elapsed.total_seconds() * 1000)))
        self.send_header("Content-Length", str(len(r.content)))
        self.end_headers()
        self.wfile.write(r.content)

    def fichier(self):
        chemin = urlsplit(self.path).path
        if chemin.endswith("/"):
            chemin += "index.html"
        cible = (WEB / unquote(chemin).lstrip("/")).resolve()
        if WEB not in cible.parents or not cible.is_file():
            self.send_error(404, "Fichier introuvable")
            return
        contenu = cible.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(str(cible))[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(contenu)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(contenu)

    def do_GET(self):
        self.relayer() if self.path.startswith("/geoserver/") else self.fichier()

    def do_POST(self):
        if self.path.startswith("/geoserver/"):
            self.relayer()
        else:
            self.send_error(405)

    def log_message(self, format, *args):
        pass


print(f"Géoportail local : http://localhost:{PORT}/   (GeoServer relayé sur /geoserver/)   Arrêt : Ctrl + C")
ThreadingHTTPServer(("127.0.0.1", PORT), Gestionnaire).serve_forever()