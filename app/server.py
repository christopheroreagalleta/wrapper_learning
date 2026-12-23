#!/usr/bin/env python3
"""The Flask app: just the notes/tasks/pres reader. Built by exec.py (the
root entry point) -- see its docstring for the CLI side of this.

Which folders it shows (collections), where the decisions and the know-how
live, and where it listens come from a Config (see configuracion.py): from a
lector.yaml if there is one, otherwise the usual notes/tasks/pres under app/.

By default binds to every interface (0.0.0.0) so the reader opens from a phone on the
same Wi-Fi: index.html, breaks.js, mastery.js, dashboard.js, decisiones.js, vendor/mermaid.min.js,
GET /api/config (las colecciones de la barra lateral, sin sus rutas en disco), GET /api/decisiones
(las decisiones abiertas de cada task, ver decisiones.py), GET /api/version (huella
de los archivos, para que el lector detecte cambios sin F5), GET /api/knowhow (el
puntaje de tus notas contra el know-how, ver scorer.py), POST /api/knowhow/check
(puntua una respuesta escrita, sin guardar nada), GET /api/data (reads each
collection folder live off disk on every request -- there is no build step and
no notes_data.js), and the .html files under those folders.

Never serves app/private_data or app/private_data.zip (sensitive
data); no directory listing; 404 for anything not on
the allow-list. The allow-list is the collections of the config, and
configuracion.py refuses a collection inside private_data (or whatever the yaml
puts in excluir).

"""
import hashlib
import os
import socket
import threading
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory, send_file, abort, redirect
from urllib.parse import quote

import configuracion
import decisiones
import scorer

APP_DIR = Path(__file__).resolve().parent
READER_DIR = APP_DIR / "reader"

CATEGORIES = ("notes", "tasks", "pres")  # las colecciones de siempre, sin lector.yaml
READER_SCRIPTS = ("breaks.js", "mastery.js", "dashboard.js", "decisiones.js", "comfort.js", "byt-chat.js", "mobile-qr.js", "sw.js")  # lista cerrada: nada mas se sirve desde reader/
IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".webp")  # lista cerrada, sin svg (puede traer scripts)
KNOWHOW_MAX_ANSWER = 20000  # caracteres de una respuesta libre en /api/knowhow/check
FUENTES_EXTS = {".md", ".html", ".pdf", ".py", ".txt", ".json", ".yaml", ".yml", ".png", ".jpg", ".jpeg", ".svg", ".ipynb"}
FUENTES_TEXT_EXTS = {".md", ".py", ".txt", ".yaml", ".yml"}
_knowhow_cache = {"key": None, "payload": None}


def _default_config():
    # se arma en cada llamada: las pruebas cambian APP_DIR y la configuracion tiene que seguirlo
    return configuracion.por_defecto(APP_DIR)


def _collect(folder):
    """(md_files, html_files) de la carpeta de una coleccion, leidos en vivo del disco."""
    folder = Path(folder)
    md_files, html_files = [], []
    if not folder.is_dir():
        return md_files, html_files
    for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if p.is_dir() and (p / "SKILL.md").is_file():
            md_files.append({"name": p.name + ".md", "content": (p / "SKILL.md").read_text(encoding="utf-8")})
            continue
        if not p.is_file():
            continue
        if p.suffix.lower() == ".md":
            md_files.append({"name": p.name, "content": p.read_text(encoding="utf-8")})
        elif p.suffix.lower() == ".html":
            html_files.append({"name": p.name})
    return md_files, html_files


def _fingerprint(cfg=None):
    """Huella de lo que el lector muestra: coleccion, nombre, mtime y tamano de
    cada .md/.html de cada coleccion y cada .json del know-how. Cambia al editar, agregar, borrar o
    renombrar; no incluye nombres ni contenido en lo que devuelve (es un hash).
    Es barata (solo stat), pensada para consultarla cada pocos segundos."""
    cfg = cfg or _default_config()
    h = hashlib.sha1()
    watched = [(c.id, c.ruta, (".md", ".html")) for c in cfg.colecciones]
    if cfg.knowhow is not None:
        watched.append((scorer.KNOWHOW_DIRNAME, cfg.knowhow, (".json",)))
    for label, folder, suffixes in watched:
        if not folder.is_dir():
            continue
        for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
            if p.is_dir() and (p / "SKILL.md").is_file():
                try:
                    st = (p / "SKILL.md").stat()
                except OSError:
                    continue
                h.update(("%s/%s|%d|%d\n" % (label, p.name, st.st_mtime_ns, st.st_size)).encode("utf-8"))
                continue
            if not p.is_file() or p.suffix.lower() not in suffixes:
                continue
            try:
                st = p.stat()
            except OSError:  # borrado entre el listado y el stat
                continue
            h.update(("%s/%s|%d|%d\n" % (label, p.name, st.st_mtime_ns, st.st_size)).encode("utf-8"))
    return h.hexdigest()


def _corpus(cfg):
    """(coleccion, carpeta) de lo que lee el comparador: la evidencia sale como coleccion/archivo."""
    return [(c, cfg.coleccion(c).ruta) for c in cfg.corpus]


def _knowhow_payload(cfg=None):
    """El puntaje de tus notas contra el know-how. Se recalcula solo cuando cambia algun archivo
    (misma huella que /api/version): comparar cientos de hechos contra todas las notas tarda unos
    segundos y no hace falta repetirlo en cada consulta."""
    cfg = cfg or _default_config()
    key = (cfg, _fingerprint(cfg))
    if _knowhow_cache["key"] != key:
        _knowhow_cache["payload"] = scorer.payload_from(cfg.knowhow, _corpus(cfg))
        _knowhow_cache["key"] = key
    return _knowhow_cache["payload"]


def create_app(config=None):
    cfg = config or _default_config()
    flask_app = Flask(__name__)

    @flask_app.get("/")
    def index():
        return send_from_directory(READER_DIR, "index.html")

    @flask_app.get("/favicon.svg")
    @flask_app.get("/favicon.ico")
    def favicon():
        return send_from_directory(READER_DIR, "favicon.svg", mimetype="image/svg+xml")

    @flask_app.get("/manifest.json")
    def manifest():
        return send_from_directory(READER_DIR, "manifest.json", mimetype="application/manifest+json")

    @flask_app.get("/vendor/mermaid.min.js")
    def vendor_mermaid():
        return send_from_directory(READER_DIR / "vendor", "mermaid.min.js")

    @flask_app.get("/vendor/qrcode.js")
    def vendor_qrcode():
        return send_from_directory(READER_DIR / "vendor", "qrcode.js")

    @flask_app.get("/<script>.js")
    def reader_script(script):
        name = script + ".js"
        if name not in READER_SCRIPTS:
            abort(404)
        return send_from_directory(READER_DIR, name)

    @flask_app.get("/api/config")
    def api_config():
        # Lo que la barra lateral necesita para armarse; las rutas en disco no salen del servidor.
        resp = jsonify({"colecciones": [{"id": c.id, "titulo": c.titulo, "color": c.color} for c in cfg.colecciones],
                        "decisiones": cfg.decisiones,
                        "fuentes_host_root": os.environ.get("FUENTES_HOST_ROOT", "").rstrip("/\\")})
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @flask_app.get("/api/version")
    def api_version():
        resp = jsonify({"version": _fingerprint(cfg)})
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @flask_app.get("/api/decisiones")
    def api_decisiones():
        # Las decisiones abiertas de cada task (etiquetas anidadas, ver decisiones.py). Se lee de
        # disco en cada consulta: es barato y asi el lector ve una decision recien resuelta.
        folder = cfg.coleccion(cfg.decisiones).ruta if cfg.decisiones else None
        payload = decisiones.payload_from(folder)
        payload["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        resp = jsonify(payload)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @flask_app.get("/api/knowhow")
    def api_knowhow():
        resp = jsonify(_knowhow_payload(cfg))
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @flask_app.post("/api/knowhow/check")
    def api_knowhow_check():
        # Sin estado: puntua una respuesta escrita contra los hechos de un
        # concepto y la devuelve. No guarda nada en disco.
        data = request.get_json(silent=True)
        if not (isinstance(data, dict) and isinstance(data.get("concept_id"), str)
                and isinstance(data.get("text"), str)):
            return jsonify(error="se espera JSON con concept_id y text (texto)"), 400
        if len(data["text"]) > KNOWHOW_MAX_ANSWER:
            return jsonify(error="la respuesta pasa de %d caracteres" % KNOWHOW_MAX_ANSWER), 413
        kh = scorer.load_knowhow(cfg.knowhow)
        result = scorer.score_text(kh, data["concept_id"], data["text"]) if kh["available"] else None
        if result is None:
            return jsonify(error="concepto desconocido"), 404
        return jsonify(result)

    @flask_app.get("/api/data")
    def api_data():
        data = {"generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        for c in cfg.colecciones:
            md_files, html_files = _collect(c.ruta)
            data[c.id] = md_files
            data[c.id + "_html"] = html_files
        return jsonify(data)

    @flask_app.get("/<category>/<name>")
    def category_html(category, name):
        col = cfg.coleccion(category)
        if col is None or "/" in name or "\\" in name or not name.endswith(".html"):
            abort(404)
        if not (col.ruta / name).is_file():
            abort(404)
        return send_from_directory(col.ruta, name)

    @flask_app.get("/fuente/<path:relpath>")
    def fuente_file(relpath):
        fuentes_dir = Path(os.environ.get("FUENTES_DIR", "/fuentes")).resolve()
        if not fuentes_dir.is_dir():
            abort(404)
        target = (fuentes_dir / relpath).resolve()
        if fuentes_dir not in target.parents or not target.is_file():
            abort(404)
        ext = target.suffix.lower()
        if ext not in FUENTES_EXTS:
            abort(404)
        if ext == ".md" and request.args.get("raw") != "1":
            resp = redirect("/?fuente=" + quote(relpath, safe="/"))
            resp.headers["Cache-Control"] = "no-store"
            return resp
        if ext in FUENTES_TEXT_EXTS:
            return send_file(target, mimetype="text/plain; charset=utf-8")
        return send_file(target)

    @flask_app.get("/<category>/img/<name>")
    def category_image(category, name):
        # Las imagenes de una nota viven en img/ dentro de su coleccion. Solo tipos de imagen sin
        # scripts (no svg), solo esa carpeta y solo colecciones declaradas.
        col = cfg.coleccion(category)
        if (col is None or "/" in name or "\\" in name or ".." in name
                or Path(name).suffix.lower() not in IMAGE_TYPES):
            abort(404)
        folder = col.ruta / "img"
        if not (folder / name).is_file():
            abort(404)
        return send_from_directory(folder, name)

    return flask_app


def _local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))  # no manda nada real, solo resuelve la interfaz de salida
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def run(config=None, port=None):
    """Levanta el lector con config (la de siempre si no hay); port, si viene de la consola, manda sobre el del yaml."""
    cfg = config or _default_config()
    port = port or cfg.puerto
    whole_network = cfg.host == "0.0.0.0"
    print("Sirviendo el lector (index.html, api/data, los *.html de cada coleccion) %s." % (
        "en toda la red" if whole_network else "solo en " + cfg.host))
    print("NO expone app/private_data ni app/private_data.zip -- eso nunca sale de este servidor.")
    print("Configuracion: %s" % (cfg.archivo or "la de siempre (notes, tasks y pres de app/; no hay lector.yaml)"))
    if cfg.archivo is None:
        print("AVISO: sin lector.yaml el lector solo mira app/notes, app/tasks y app/pres. Si tus carpetas estan en "
              "otro lado (por ejemplo docs/notas), no las vas a ver: corre `python instalar.py` para crearlo.")
    print("")
    if whole_network:
        print("En tu telefono, en la MISMA red Wi-Fi que esta PC:")
        print("  http://%s:%d/" % (_local_ip(), port))
    else:
        print("Abrir: http://%s:%d/" % (cfg.host, port))
    print("")
    print("Ctrl+C para detener.")
    # calcula el puntaje del dashboard en segundo plano: el primer clic ya lo encuentra listo
    threading.Thread(target=_knowhow_payload, args=(cfg,), daemon=True).start()
    create_app(cfg).run(host=cfg.host, port=port, debug=False)
