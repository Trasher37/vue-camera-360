"""
Serveur local pour vue_camera.html.

Sert l'interface et ajoute /api/pano?url=<lien> qui telecharge le panorama le plus proche
(Apple Plans Look Around ou Google Street View, selon le lien), l'assemble en image 360
equirectangulaire et renvoie l'orientation de la vue du lien.

Lancer :  python serveur.py   puis ouvrir http://localhost:8360
Mode app : pythonw serveur.py --app   (sans console ; ouvre une fenetre d'application Chrome
ou Edge et s'arrete tout seul quelques minutes apres la fermeture de la fenetre)
"""
import base64
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests
from PIL import Image
import pillow_heif
from streetlevel import lookaround

try:
    import pyexiv2  # noqa: F401
except ImportError:
    # streetlevel.streetview importe pyexiv2 (ecriture EXIF) qu'on n'utilise pas et qui
    # demande un compilateur C++ : on le remplace par un module vide.
    import types
    _stub = types.ModuleType("pyexiv2")
    _stub.ImageData = object
    sys.modules["pyexiv2"] = _stub
from streetlevel import streetview

pillow_heif.register_heif_opener()

PORT = 8360
ROOT = Path(__file__).resolve().parent
PANOS_DIR = ROOT / "panos"
PANOS_DIR.mkdir(exist_ok=True)

_auth = lookaround.Authenticator()
_locks = {}
_locks_guard = threading.Lock()


# ---------- lecture du lien ----------

def _parse_protobuf(buf):
    """Decodeur protobuf minimal : {numero_champ: [valeurs]}."""
    out, i = {}, 0
    while i < len(buf):
        key, i = _varint(buf, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            val, i = _varint(buf, i)
        elif wire == 1:
            val = struct.unpack("<d", buf[i:i + 8])[0]; i += 8
        elif wire == 2:
            n, i = _varint(buf, i)
            val = buf[i:i + n]; i += n
        elif wire == 5:
            val = struct.unpack("<f", buf[i:i + 4])[0]; i += 4
        else:
            raise ValueError("protobuf inattendu")
        out.setdefault(field, []).append(val)
    return out


def _varint(buf, i):
    shift = result = 0
    while True:
        b = buf[i]; i += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, i
        shift += 7


def _latlon(text):
    m = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*$", text or "")
    return (float(m.group(1)), float(m.group(2))) if m else None


def parse_link(text):
    """Renvoie dict(lat, lon, heading, pitch, target) depuis un lien Apple Plans ou 'lat, lon'."""
    text = text.strip()
    ll = _latlon(text)
    if ll:
        return {"lat": ll[0], "lon": ll[1], "heading": None, "pitch": 0.0, "target": None}

    url = urllib.parse.urlparse(text)
    q = urllib.parse.parse_qs(url.query)
    if "_mvs" not in q and not any(k in q for k in ("coordinate", "ll", "sll", "q")):
        # lien court (maps.apple/p/...) : on suit les redirections
        r = requests.get(text, allow_redirects=True, timeout=15)
        url = urllib.parse.urlparse(r.url)
        q = urllib.parse.parse_qs(url.query)

    target = None
    for key in ("coordinate", "ll", "sll", "q"):
        if key in q and _latlon(q[key][0]):
            target = _latlon(q[key][0])
            break

    if "_mvs" in q:
        mvs = q["_mvs"][0]
        mvs += "=" * (-len(mvs) % 4)
        state = _parse_protobuf(base64.b64decode(mvs))
        cam = _parse_protobuf(state[1][0])
        return {
            "lat": cam[1][0], "lon": cam[2][0],
            "heading": cam.get(4, [None])[0],          # cap boussole, sens horaire
            "pitch": -cam.get(5, [0.0])[0],            # positif = vers le haut
            "target": target,
        }
    if target:
        return {"lat": target[0], "lon": target[1], "heading": None, "pitch": 0.0, "target": target}
    raise ValueError("Lien non reconnu : il faut un lien Apple Plans (Look Around), Google Maps / Google Earth (Street View) ou des coordonnées « lat, lon ».")


# ---------- liens Google (Maps / Earth) ----------

def _is_google(text):
    host = urllib.parse.urlparse(text.strip()).netloc.lower()
    return "google." in host or host.endswith("goo.gl") or host == "g.co"


def _earth_pano_id(data):
    """Identifiant Street View dans le parametre data= d'un lien Google Earth (protobuf base64)."""
    try:
        data += "=" * (-len(data) % 4)
        top = _parse_protobuf(base64.urlsafe_b64decode(data))
        pid = _parse_protobuf(top[4][0])[1][0].decode()
        return pid if re.fullmatch(r"[\w-]{10,}", pid) else None
    except Exception:
        return None


def parse_google_link(text):
    """Lien Google Maps (Street View) ou Google Earth -> dict(lat, lon, heading, pitch, pano_id)."""
    text = text.strip()
    if "@" not in text:
        # lien court (maps.app.goo.gl/...) : on suit les redirections
        r = requests.get(text, allow_redirects=True, timeout=15,
                         headers={"User-Agent": "Mozilla/5.0"})
        text = r.url
        cont = urllib.parse.parse_qs(urllib.parse.urlparse(text).query).get("continue")
        if cont:  # page de consentement Google
            text = cont[0]
    text = urllib.parse.unquote(text)

    m = re.search(r"@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)((?:,-?\d+(?:\.\d+)?[a-z])*)", text)
    if not m:
        raise ValueError("Lien Google non reconnu : ouvrez Street View dans Google Maps ou Google Earth et copiez le lien.")
    lat, lon = float(m.group(1)), float(m.group(2))
    vals = {k: float(v) for v, k in re.findall(r",(-?\d+(?:\.\d+)?)([a-z])", m.group(3))}

    pano_id = None
    pm = re.search(r"!1s([^!]+)!2e\d", text)            # Google Maps : ...!3m4!1s<id>!2e0...
    if pm:
        pano_id = pm.group(1)
    else:
        dm = re.search(r"/data=([\w-]+)", text)          # Google Earth : data=<protobuf base64>
        if dm:
            pano_id = _earth_pano_id(dm.group(1))

    heading = vals.get("h")
    return {
        "lat": lat, "lon": lon,
        "heading": heading % 360 if heading is not None else None,   # cap boussole, sens horaire
        "pitch": vals["t"] - 90 if "t" in vals else 0.0,              # t = 90 : horizontal
        "pano_id": pano_id,
    }


def _sv_date(p):
    d = p.date
    if d is None:
        return "date ?"
    if hasattr(d, "strftime"):
        return d.strftime("%d/%m/%Y")
    return (f"{d.day:02d}/" if getattr(d, "day", None) else "") + f"{d.month:02d}/{d.year}"


def get_google_pano(params):
    text = params["url"]
    ll = _latlon(text)
    info = ({"lat": ll[0], "lon": ll[1], "heading": None, "pitch": 0.0, "pano_id": None}
            if ll else parse_google_link(text))
    level = 5 - max(0, min(int(params.get("zoom", 0)), 5))   # 0 = 16384 px chez Google c'est le niveau 5

    linked = None
    if info["pano_id"]:
        linked = streetview.find_panorama_by_id(info["pano_id"])
    if linked is None:
        linked = streetview.find_panorama(info["lat"], info["lon"], radius=50)
    if linked is None:
        raise ValueError("Aucune prise de vue Street View trouvée à cet endroit.")

    wanted = params.get("pano")
    pano = linked
    if wanted and wanted != linked.id:
        pano = streetview.find_panorama_by_id(wanted) or linked

    out = PANOS_DIR / f"gsv_{pano.id}_z{level}.jpg"
    with _locks_guard:
        lock = _locks.setdefault(out.name, threading.Lock())
    with lock:
        if not out.exists():
            print(f"  telechargement Street View {pano.id} (niveau {level})...", flush=True)
            img = streetview.get_panorama(pano, zoom=level, refetch=True)
            tmp = out.with_suffix(".tmp.jpg")
            img.convert("RGB").save(tmp, quality=95)
            tmp.replace(out)
            print(f"  -> {out.name} {img.size}", flush=True)

    # Le centre de l'image Street View regarde vers pano.heading (radians, sens horaire depuis le nord).
    # Direction dans le visualiseur = cap boussole - heading.
    offset = -math.degrees(pano.heading or 0.0)
    yaw = None
    if info["heading"] is not None:
        yaw = (info["heading"] + offset + 180) % 360 - 180

    seen, candidates = set(), []
    for p in [linked] + list(linked.historical) + list(linked.neighbors):
        if p.id in seen:
            continue
        seen.add(p.id)
        d = _dist(info["lat"], info["lon"], p.lat, p.lon)
        if d <= 60:
            candidates.append({"id": p.id, "date": _sv_date(p), "dist": round(d, 1)})
    candidates.sort(key=lambda c: c["dist"])
    candidates = candidates[:12]
    if pano.id not in seen:
        candidates.insert(0, {"id": pano.id, "date": _sv_date(pano),
                              "dist": round(_dist(info["lat"], info["lon"], pano.lat, pano.lon), 1)})

    return {
        "source": "StreetView",
        "image": f"panos/{out.name}",
        "pano": {"id": pano.id, "date": _sv_date(pano),
                 "dist": round(_dist(info["lat"], info["lon"], pano.lat, pano.lon), 1)},
        "yaw": yaw,
        "offset": offset,
        "pitch": info["pitch"] if yaw is not None else 0.0,
        "candidates": candidates,
    }


# ---------- recherche du panorama ----------

def _dist(a_lat, a_lon, b_lat, b_lon):
    return math.hypot(b_lat - a_lat, (b_lon - a_lon) * math.cos(math.radians(a_lat))) * 111_195


def _bearing(a_lat, a_lon, b_lat, b_lon):
    """Cap boussole (sens horaire, degres) de a vers b."""
    dn = b_lat - a_lat
    de = (b_lon - a_lon) * math.cos(math.radians(a_lat))
    return math.degrees(math.atan2(de, dn)) % 360


def nearby_panos(lat, lon):
    tile = lookaround.get_coverage_tile_by_latlon(lat, lon)
    panos = list(tile.panos)
    if not panos or min(_dist(lat, lon, p.lat, p.lon) for p in panos) > 15:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx or dy:
                    panos += lookaround.get_coverage_tile(tile.x + dx, tile.y + dy).panos
    panos.sort(key=lambda p: _dist(lat, lon, p.lat, p.lon))
    return panos


def stitch(pano, zoom):
    out = PANOS_DIR / f"{pano.id}_z{zoom}.jpg"
    with _locks_guard:
        lock = _locks.setdefault(out.name, threading.Lock())
    with lock:
        if not out.exists():
            print(f"  telechargement de {pano.id} (zoom {zoom})...", flush=True)
            faces = [Image.open(io.BytesIO(lookaround.get_panorama_face(pano, f, zoom, _auth))) for f in range(6)]
            img = lookaround.to_equirectangular(faces, pano.camera_metadata)
            tmp = out.with_suffix(".tmp.jpg")
            img.convert("RGB").save(tmp, quality=95)
            tmp.replace(out)
            print(f"  -> {out.name} {img.size}", flush=True)
    return out


def get_pano(params):
    text = params["url"].strip()
    if _is_google(text) or (params.get("source") == "google" and _latlon(text)):
        return get_google_pano(params)
    info = parse_link(text)
    zoom = max(0, min(int(params.get("zoom", 0)), 7))
    panos = nearby_panos(info["lat"], info["lon"])
    if not panos:
        raise ValueError("Aucune prise de vue Look Around trouvée à cet endroit.")

    wanted = params.get("pano")
    pano = next((p for p in panos if str(p.id) == wanted), panos[0])
    path = stitch(pano, zoom)

    # Le centre de l'image assemblee regarde a l'oppose du sens de marche.
    # pano.heading est en radians, sens anti-horaire depuis le nord.
    # Direction dans le visualiseur = cap boussole + heading + 180.
    heading = info["heading"]
    if heading is None and info["target"] and _dist(pano.lat, pano.lon, *info["target"]) > 3:
        heading = _bearing(pano.lat, pano.lon, *info["target"])
    yaw = None
    if heading is not None:
        yaw = (heading + math.degrees(pano.heading) + 180 + 180) % 360 - 180

    candidates = []
    for p in panos:
        d = _dist(info["lat"], info["lon"], p.lat, p.lon)
        if d > 60 or len(candidates) >= 12:
            break
        candidates.append({"id": str(p.id), "date": p.date.strftime("%d/%m/%Y"), "dist": round(d, 1)})

    return {
        "source": "LookAround",
        "image": f"panos/{path.name}",
        "pano": {"id": str(pano.id), "date": pano.date.strftime("%d/%m/%Y"),
                 "dist": round(_dist(info["lat"], info["lon"], pano.lat, pano.lon), 1)},
        "yaw": yaw,
        "offset": math.degrees(pano.heading) + 180,   # direction visualiseur = cap boussole + offset
        "pitch": info["pitch"] if yaw is not None else 0.0,
        "candidates": candidates,
    }


# ---------- serveur HTTP ----------

_activity = {"last": time.time(), "busy": 0}


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".webmanifest": "application/manifest+json", ".js": "text/javascript"}

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def do_GET(self):
        _activity["last"] = time.time()
        u = urllib.parse.urlparse(self.path)
        if u.path == "/":
            self.path = "/vue_camera.html"
            return super().do_GET()
        if u.path == "/api/ping":
            return self._json(200, {"ok": True})
        if u.path == "/api/pano":
            params = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            _activity["busy"] += 1
            try:
                self._json(200, get_pano(params))
            except Exception as e:
                traceback.print_exc()
                self._json(400, {"error": str(e)})
            finally:
                _activity["busy"] -= 1
                _activity["last"] = time.time()
            return
        return super().do_GET()

    def end_headers(self):
        # autorise la page ouverte comme fichier (ou dans un apercu) a appeler le serveur
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def _json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        if args and "/api/" in str(args[0]):
            super().log_message(fmt, *args)


# ---------- mode app ----------

IDLE_STOP = int(os.environ.get("VUE_CAMERA_IDLE", 180))   # s sans signal de la fenetre avant arret (onglet en arriere-plan : 1 signal/min)


def open_app_window(url):
    """Ouvre l'outil dans une fenetre d'application Chrome ou Edge (sans barre d'adresse)."""
    candidates = [
        shutil.which("chrome"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        shutil.which("msedge"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
    ]
    for exe in candidates:
        if exe and os.path.isfile(exe):
            subprocess.Popen([exe, f"--app={url}"])
            return
    webbrowser.open(url)


def stop_when_idle(srv):
    while True:
        time.sleep(15)
        if not _activity["busy"] and time.time() - _activity["last"] > IDLE_STOP:
            print("Fenêtre fermée : arrêt du serveur.", flush=True)
            srv.shutdown()
            return


if __name__ == "__main__":
    app = "--app" in sys.argv
    if sys.stdout is None or sys.stderr is None:
        # lance par pythonw (sans console) : messages dans serveur.log
        log = open(ROOT / "serveur.log", "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    url = f"http://localhost:{PORT}"
    show = open_app_window if app else webbrowser.open
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        # un serveur tourne deja sur ce port : on ouvre simplement l'outil
        print(f"Le serveur tourne déjà : {url}")
        if "--no-browser" not in sys.argv:
            show(url)
        sys.exit(0)
    print(f"Vue caméra 360 : {url}  (Ctrl+C pour arrêter)", flush=True)
    if "--no-browser" not in sys.argv:
        show(url)
    if app:
        threading.Thread(target=stop_when_idle, args=(srv,), daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
