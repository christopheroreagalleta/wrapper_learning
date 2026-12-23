"""Pruebas de integracion de index.html con las colecciones de /api/config: la pagina real, en Chrome, con un
servidor simulado (mismo arnes que test_index_decisiones.py).

  - la barra lateral se arma con las colecciones que manda el servidor (orden, titulo, color, cuenta, archivos,
    enlaces a los .html), y no muestra notes/tasks/pres si el yaml no las declara;
  - el buscador filtra todas las colecciones, no solo las tres de siempre;
  - un clic en "siguiente" de Decisiones abre la task en la coleccion que el yaml le asigna;
  - sin /api/config (servidor viejo) quedan las tres de siempre.
READER_INDEX apunta a una copia de index.html con un defecto metido a proposito, para comprobar que da rojo.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import chrome_harness  # noqa: E402
import decisiones as D  # noqa: E402

INDEX = Path(os.environ.get("READER_INDEX", HERE / "index.html"))

TASK = "# Caso\n\n<orden>\nUnir primero o arreglar primero.\n</orden>\n"
CONFIG = {"colecciones": [{"id": "inv", "titulo": "Investigaciones", "color": "#123456"},
                          {"id": "apuntes", "titulo": "Apuntes", "color": None}],
          "decisiones": "inv"}
DATA = {"generated_at": "2026-11-02 10:00:00",
        "inv": [{"name": "52_caso.md", "content": TASK}], "inv_html": [{"name": "deck.html"}],
        "apuntes": [{"name": "a.md", "content": '# A\n\nhola mundo\n\n![Mapa "uno" <b>](img/mapa.png)\n\n'
                                                 '![externa](http://ejemplo.test/x.png)\n\n![fuera](../secreto.png)\n'},
                    {"name": "b.md", "content": "# B\n\notra cosa"}],
        "apuntes_html": []}
DEFAULT_DATA = {"generated_at": "2026-11-02 10:00:00", "notes": [{"name": "1.0_A.md", "content": "# A"}],
                "tasks": [], "pres": [], "notes_html": [], "tasks_html": [], "pres_html": [{"name": "deck.html"}]}
KNOWHOW = {"available": False, "errors": [], "generated_at": "", "files": [], "meta": {}, "concepts": [],
           "domains": [], "overall": {}, "corpus": {}, "reading_list": [], "work_notes": []}


def _decisions_payload():
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "tasks").mkdir()
        (Path(tmp) / "tasks" / "52_caso.md").write_text(TASK, encoding="utf-8")
        return D.build_payload(tmp)


def _safe(obj):
    return json.dumps(obj).replace("</", "<\\/")


def _stub(config, data):
    stub = {"/api/data": data, "/api/version": {"version": "v1"}, "/api/decisiones": _decisions_payload(),
            "/api/knowhow": KNOWHOW}
    if config is not None:
        stub["/api/config"] = config
    return ("<script>\n"
            "window.requestAnimationFrame = function (cb) { return setTimeout(function () { cb(performance.now()); }, 0); };\n"
            "var STUB = %s;\n"
            "window.fetch = function (url) { var k = String(url).split('?')[0]; "
            "return k in STUB ? Promise.resolve({ok: true, status: 200, json: function () { return Promise.resolve(STUB[k]); }}) "
            ": Promise.resolve({ok: false, status: 404, json: function () { return Promise.resolve({}); }}); };\n"
            "try { localStorage.clear(); } catch (e) {}\n"
            "</script>\n") % _safe(stub)


DRIVER = r"""
<script>
(async function () {
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function q(s) { return document.querySelector(s); }
  function qa(s) { return Array.prototype.slice.call(document.querySelectorAll(s)); }
  function txt(s) { var e = q(s); return e ? e.textContent.replace(/\s+/g, ' ').trim() : null; }
  function shown(s) { var e = q(s); return !!e && e.style.display === 'block'; }
  var R = {};
  var pageErrors = []; window.addEventListener('error', function (e) { pageErrors.push(String(e.message)); });
  await sleep(300);
  Element.prototype.scrollIntoView = function () {};
  R.groups = qa('.group-title').map(function (e) { return [e.getAttribute('data-cat'), e.children[1].textContent, e.style.color]; });
  R.counts = qa('.group-title .count').map(function (e) { return e.textContent; });
  if (MODE === 'default' || !q('.group-title[data-cat="inv"]')) {
    R.page_errors = pageErrors;
    console.log('HARNESSRESULT:' + JSON.stringify(R));
    return;
  }
  R.closed_at_start = [shown('#list-inv'), shown('#list-apuntes')];
  q('.group-title[data-cat="inv"]').click(); await sleep(50);
  R.inv_open = [shown('#list-inv'), shown('#list-apuntes')];
  R.inv_items = qa('#list-inv .file-item').map(function (e) { return e.textContent; });
  R.html_link = q('#list-inv a.file-item').getAttribute('href');
  q('.group-title[data-cat="apuntes"]').click(); await sleep(50);
  qa('#list-apuntes .file-item')[0].click(); await sleep(50);
  R.opened = [txt('#current-file'), txt('#doc h1')];
  R.images = qa('#doc img').map(function (e) { return [e.getAttribute('src'), e.getAttribute('alt')]; });
  var box = q('#search-box');
  box.value = 'mundo'; box.dispatchEvent(new Event('input')); await sleep(300);
  R.search = qa('.file-item').filter(function (e) { return e.style.display !== 'none'; }).map(function (e) { return e.textContent; });
  box.value = ''; box.dispatchEvent(new Event('input')); await sleep(300);
  q('#btn-decisiones').click(); await sleep(100);
  q('.dec-nextbtn').click(); await sleep(150);
  R.next_opens_in_its_collection = [txt('#current-file'), qa('#doc .tema').length];
  R.page_errors = pageErrors;
  console.log('HARNESSRESULT:' + JSON.stringify(R));
})().catch(function (e) { console.log('HARNESSRESULT:' + JSON.stringify({driver_error: String(e)})); });
</script>
"""


def _run_page(config, data, mode):
    if chrome_harness.CHROME is None:
        pytest.skip("Chrome no encontrado (definir CHROME_PATH)")
    work = Path(tempfile.gettempdir()) / ("index_" + uuid.uuid4().hex[:8])
    work.mkdir()
    try:
        for js in HERE.glob("*.js"):
            shutil.copy(js, work / js.name)
        shutil.copytree(HERE / "vendor", work / "vendor")
        html = INDEX.read_text(encoding="utf-8")
        html = html.replace("<head>", "<head>\n" + _stub(config, data), 1)
        html = html.replace("</body>", "<script>var MODE = %s;</script>\n%s</body>" % (json.dumps(mode), DRIVER), 1)
        (work / "index.html").write_text(html, encoding="utf-8")
        log = work / "chrome.log"
        subprocess.run(
            [chrome_harness.CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--enable-logging", "--v=0",
             "--log-file=" + str(log), "--user-data-dir=" + str(work / "profile"), "--virtual-time-budget=20000",
             "--dump-dom", (work / "index.html").as_uri()],
            capture_output=True, text=True, timeout=90)
        text, deadline = "", time.time() + 20
        while time.time() < deadline:
            text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
            m = re.search(r'CONSOLE:\d+\] "HARNESSRESULT:(.*)", source:', text)
            if m:
                return json.loads(m.group(1))
            time.sleep(0.3)
        pytest.fail("la pagina no devolvio resultados; log:\n" + text[-1200:])
    finally:
        shutil.rmtree(work, ignore_errors=True)


@pytest.fixture(scope="module")
def page():
    out = _run_page(CONFIG, DATA, "yaml")
    assert "driver_error" not in out, out.get("driver_error")
    return out


@pytest.fixture(scope="module")
def default_page():
    out = _run_page(None, DEFAULT_DATA, "default")
    assert "driver_error" not in out, out.get("driver_error")
    return out


EXPECTED = {
    "page_errors": [],
    "groups": [["inv", "Investigaciones", "rgb(18, 52, 86)"], ["apuntes", "Apuntes", ""]],
    "counts": ["(2)", "(2)"],
    "closed_at_start": [False, False],
    "inv_open": [True, False],
    "inv_items": ["52_caso.md", "deck.html  ↗"],
    "html_link": "../inv/deck.html",
    "opened": ["(apuntes) a.md", "A"],
    # solo img/ de su propia coleccion; el alt con comillas y etiquetas no rompe el atributo; nada externo
    "images": [["../apuntes/img/mapa.png", 'Mapa "uno" <b>']],
    "search": ["a.md"],
    "next_opens_in_its_collection": ["(inv) 52_caso.md", 1],
}


@pytest.mark.parametrize("name", list(EXPECTED))
def test_index_with_yaml_collections(page, name):
    assert page.get(name) == EXPECTED[name]  # si la barra no armo las colecciones, el resto no se llega a medir


def test_without_api_config_the_usual_three_groups_stay(default_page):
    assert default_page["page_errors"] == []
    assert default_page["groups"] == [["notes", "Notes", ""], ["tasks", "Tasks", ""], ["pres", "Presentaciones", ""]]
    assert default_page["counts"] == ["(1)", "", "(1)"]
