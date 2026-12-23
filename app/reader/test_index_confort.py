"""Pruebas de integracion de index.html con comfort.js: la pagina real, en Chrome, con un servidor simulado.

comfort.js tiene sus pruebas de logica (test_comfort.py). Esta cubre el pegamento dentro de index.html:
  - una task con "Todos los detalles" abre con esa parte plegada; la voz no lee lo plegado y si lo lee al abrirlo;
  - "siguiente" en Decisiones salta a un tema dentro de lo plegado y lo despliega;
  - cambiar de documento abre la micro-pausa (la primera apertura no), y se puede saltar;
  - modo foco con el boton y con la tecla F (escribiendo en las notas, la F no cuenta);
  - tema, regla de lectura y bloques tematicos desde la barra;
  - la palabra que anuncia la voz queda marcada en la pagina.
Los timers de 20-20-20 y de la racha no se esperan aqui (20 minutos y 4 horas): su logica esta en test_comfort.py.

Igual que test_index_decisiones.py: la pagina se copia a una carpeta temporal, se le antepone un fetch falso y una
voz falsa (registra lo que se le pide leer y anuncia una palabra), y se le pospone un guion que hace los clics.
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

FOLDED = """# Task plegada

> **Tarjeta**
> - **Estado:** corto.

## Resumen visual

Resumen breve.

## Todos los detalles

## 1. Problema

Texto escondido del problema.
"""
PLAIN = "# Otra\n\nUn parrafo visible.\n"
WITH_TOPIC = """# Con tema

## Resumen visual

Arriba.

## Todos los detalles

<mi-tema>
Pregunta del tema.
</mi-tema>
"""
TASKS = {"60_plegada.md": FOLDED, "61_otra.md": PLAIN, "62_tema.md": WITH_TOPIC}


def _safe(obj):
    return json.dumps(obj).replace("</", "<\\/")


def _decisions_payload():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "tasks"
        folder.mkdir()
        (folder / "62_tema.md").write_text(WITH_TOPIC, encoding="utf-8")
        return D.build_payload(tmp)


def _stub():
    data = {"generated_at": "2026-12-14 10:00:00", "notes": [], "pres": [], "notes_html": [], "tasks_html": [],
            "pres_html": [], "tasks": [{"name": n, "content": c} for n, c in TASKS.items()]}
    knowhow = {"available": False, "errors": [], "generated_at": "", "files": [], "meta": {}, "concepts": [],
               "domains": [], "overall": {}, "corpus": {}, "reading_list": [], "work_notes": []}
    return ("<script>\n"
            "window.requestAnimationFrame = function (cb) { return setTimeout(function () { cb(performance.now()); }, 0); };\n"
            "var STUB = {'/api/data': %s, '/api/version': {version: 'v1'}, '/api/decisiones': %s, '/api/knowhow': %s};\n"
            "window.fetch = function (url) { var k = String(url).split('?')[0]; "
            "return k in STUB ? Promise.resolve({ok: true, status: 200, json: function () { return Promise.resolve(STUB[k]); }}) "
            ": Promise.resolve({ok: false, status: 404, json: function () { return Promise.resolve({}); }}); };\n"
            "try { localStorage.clear(); } catch (e) {}\n"
            # voz falsa: registra cada texto, y en el parrafo 'Resumen breve.' anuncia la palabra que empieza en 8
            "window.__spoken = []; window.__words = [];\n"
            "if (!window.SpeechSynthesisUtterance) window.SpeechSynthesisUtterance = function (t) { this.text = t; };\n"
            "var fakeSynth = {speaking: false, paused: false, getVoices: function () { return []; },\n"
            "  addEventListener: function () {}, cancel: function () { this.speaking = false; }, pause: function () {},\n"
            "  resume: function () {}, speak: function (u) { this.speaking = true; __spoken.push(u.text);\n"
            "    if (u.onboundary && u.text.indexOf('Resumen breve') === 0) { u.onboundary({name: 'word', charIndex: 8});\n"
            "      var h = window.CSS && CSS.highlights && CSS.highlights.get('reader-word');\n"
            "      __words.push(h ? Array.from(h).map(String).join('|') : null); }\n"
            "    setTimeout(function () { if (u.onend) u.onend(); }, 0); }};\n"
            "Object.defineProperty(window, 'speechSynthesis', {configurable: true, get: function () { return fakeSynth; }});\n"
            "</script>\n") % (_safe(data), _safe(_decisions_payload()), _safe(knowhow))


DRIVER = r"""
<script>
(async function () {
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function q(s) { return document.querySelector(s); }
  function qa(s) { return Array.prototype.slice.call(document.querySelectorAll(s)); }
  function txt(s) { var e = q(s); return e ? e.textContent.replace(/\s+/g, ' ').trim() : null; }
  function click(s) { var e = q(s); if (e) e.click(); }
  function has(sel, cls) { var e = q(sel); return !!e && e.classList.contains(cls); }
  function shown(sel) { var e = q(sel); return !!e && getComputedStyle(e).display !== 'none'; }
  function openTask(name) {
    var b = qa('#list-tasks .file-item').filter(function (x) { return x.textContent === name; })[0];
    if (!b) throw new Error('no esta la task ' + name);
    b.click();
  }
  function ui() { try { return JSON.parse(localStorage.getItem('reader-ui-state') || '{}'); } catch (e) { return {}; } }
  var R = {};
  var pageErrors = []; window.addEventListener('error', function (e) { pageErrors.push(String(e.message)); });
  await sleep(300);

  // ---- 1. plegado ----
  openTask('60_plegada.md'); await sleep(80);
  var det = q('#doc details.fold');
  R.fold = [!!det, det ? det.open : null, txt('#doc details.fold > summary'),
            qa('#doc details.fold h2').map(function (e) { return e.textContent; }),
            !!q('#doc > blockquote'), qa('#doc details.fold').length];
  var bq = q('#doc > blockquote');
  R.card = [txt('#doc > blockquote'), bq ? bq.innerHTML.indexOf('<br>') >= 0 : null, q('#doc').textContent.indexOf('&gt;') >= 0,
            q('#doc').textContent.indexOf('>') >= 0];
  R.micro_first_open = has('#micro-overlay', 'open');

  // ---- 9 y la voz: lo plegado no se lee; la palabra anunciada se marca ----
  __spoken.length = 0;
  click('#btn-play'); await sleep(150);
  R.spoken_closed = [__spoken.indexOf('Texto escondido del problema.') >= 0, __spoken.indexOf('Resumen breve.') >= 0,
                     __spoken.indexOf('Todos los detalles') >= 0];
  R.word = __words.slice();
  click('#btn-stop'); await sleep(30);
  if (det) det.open = true; await sleep(80);
  __spoken.length = 0;
  click('#btn-play'); await sleep(150);
  R.spoken_open = __spoken.indexOf('Texto escondido del problema.') >= 0;
  click('#btn-stop'); await sleep(30);

  // ---- 3. micro-pausa al cambiar de documento ----
  openTask('61_otra.md'); await sleep(80);
  R.plain = [qa('#doc details.fold').length, txt('#doc p')];
  R.micro_on_switch = has('#micro-overlay', 'open');
  click('#micro-skip'); await sleep(30);
  R.micro_skipped = has('#micro-overlay', 'open');

  // ---- 2. modo foco ----
  var before = [has('#app', 'sidebar-collapsed'), has('#app', 'footer-collapsed')];
  click('#btn-focus'); await sleep(30);
  R.focus_on = [has('#app', 'focus'), has('#app', 'sidebar-collapsed'), has('#app', 'footer-collapsed'), shown('#scratch-wrap')];
  click('#btn-focus'); await sleep(30);
  R.focus_off = [has('#app', 'focus'), [has('#app', 'sidebar-collapsed'), has('#app', 'footer-collapsed')], before];
  document.dispatchEvent(new KeyboardEvent('keydown', {key: 'f', bubbles: true})); await sleep(30);
  R.focus_key = has('#app', 'focus');
  document.dispatchEvent(new KeyboardEvent('keydown', {key: 'f', bubbles: true})); await sleep(30);
  (q('#scratch') || document).dispatchEvent(new KeyboardEvent('keydown', {key: 'f', bubbles: true})); await sleep(30);
  R.focus_key_typing = has('#app', 'focus');

  // ---- 6, 7, 8. tema, regla y bloques ----
  click('#btn-theme'); await sleep(30);
  R.theme = [document.documentElement.getAttribute('data-theme'), (ui().comfort || {}).theme];
  click('#btn-ruler'); await sleep(30);
  R.ruler = [document.body.classList.contains('ruler-on'), shown('#ruler-top'), shown('#ruler-bottom')];
  click('#btn-ruler'); await sleep(30);
  R.ruler_off = [document.body.classList.contains('ruler-on'), shown('#ruler-top')];
  click('#blk-start'); await sleep(1200);
  R.blocks = [shown('#blocks-chip'), (txt('#blocks-chip') || '').indexOf('Correos y datos') >= 0];
  click('#blk-stop'); await sleep(30);
  R.blocks_stop = shown('#blocks-chip');

  // ---- el salto de Decisiones despliega lo plegado ----
  click('#btn-decisiones'); await sleep(150);
  var nb = q('.dec-nextbtn');
  if (nb) { nb.click(); await sleep(200); }
  var box = q('#doc .tema[data-tema="mi-tema"]');
  R.topic = [!!nb, txt('#current-file'), !!box, box ? !!box.closest('details.fold') : null,
             box && box.closest('details.fold') ? box.closest('details.fold').open : null];

  R.page_errors = pageErrors;
  console.log('HARNESSRESULT:' + JSON.stringify(R));
})().catch(function (e) { console.log('HARNESSRESULT:' + JSON.stringify({driver_error: String(e)})); });
</script>
"""


def _run_page():
    if chrome_harness.CHROME is None:
        pytest.skip("Chrome no encontrado (definir CHROME_PATH)")
    work = Path(tempfile.gettempdir()) / ("confort_" + uuid.uuid4().hex[:8])
    work.mkdir()
    try:
        for js in HERE.glob("*.js"):
            shutil.copy(js, work / js.name)
        shutil.copytree(HERE / "vendor", work / "vendor")
        html = INDEX.read_text(encoding="utf-8")
        html = html.replace("<head>", "<head>\n" + _stub(), 1)
        html = html.replace("</body>", DRIVER + "</body>", 1)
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
        raise AssertionError("la pagina no devolvio resultado; log:\n" + text[-3000:])
    finally:
        shutil.rmtree(work, ignore_errors=True)


@pytest.fixture(scope="module")
def page():
    r = _run_page()
    assert "driver_error" not in r, r.get("driver_error")
    return r


def test_task_opens_with_the_details_folded(page):
    assert page["fold"] == [True, False, "Todos los detalles", ["Todos los detalles", "1. Problema"], True, 1]


def test_the_card_renders_as_a_quote_one_line_per_row(page):
    # antes el renderer buscaba ">" en un texto ya escapado ("&gt;"), y ninguna cita se dibujaba como cita
    assert page["card"] == ["Tarjeta- Estado: corto.", True, False, False]


def test_voice_skips_what_is_folded_and_reads_it_once_opened(page):
    assert page["spoken_closed"] == [False, True, True]
    assert page["spoken_open"] is True


def test_the_announced_word_is_marked_on_the_page(page):
    assert page["word"] == ["breve."]


def test_a_document_without_the_heading_is_not_folded(page):
    assert page["plain"] == [0, "Un parrafo visible."]


def test_micro_pause_only_when_switching_documents_and_it_can_be_skipped(page):
    assert page["micro_first_open"] is False
    assert page["micro_on_switch"] is True
    assert page["micro_skipped"] is False


def test_focus_mode_hides_the_panels_and_restores_them(page):
    assert page["focus_on"] == [True, True, True, False]
    assert page["focus_off"][0] is False
    assert page["focus_off"][1] == page["focus_off"][2]


def test_focus_key_works_but_not_while_typing(page):
    assert page["focus_key"] is True
    assert page["focus_key_typing"] is False


def test_theme_ruler_and_blocks_from_the_bar(page):
    assert page["theme"] == ["sepia", "sepia"]
    assert page["ruler"] == [True, True, True]
    assert page["ruler_off"] == [False, False]
    assert page["blocks"] == [True, True]
    assert page["blocks_stop"] is False


def test_decisions_jump_unfolds_the_details(page):
    assert page["topic"] == [True, "(tasks) 62_tema.md", True, True, True]


def test_no_page_errors(page):
    assert page["page_errors"] == []
