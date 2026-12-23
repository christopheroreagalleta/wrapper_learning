"""Pruebas de comfort.js (lectura con menos carga en el lector).

Como en test_breaks.py, la logica pura corre en Chrome headless: una sola pagina, cada caso es un fragmento de JS
que devuelve un valor JSON. El tiempo lo manda la prueba (el parametro `now`), no el reloj real.

Tiempos de prueba (ms): 20-20-20 cada 10000 con 2000 de pausa; racha de 30000, hueco maximo por tick 5000,
una ausencia de mas de 20000 corta la racha y posponerla da 6000 mas.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chrome_harness  # noqa: E402

COMFORT_JS = Path(__file__).resolve().parent / "comfort.js"

PRELUDE = r"""
var C = ReaderComfort;
// la misma limpieza que hace index.html antes de leer en voz alta: el texto del mapa debe ser identico
function stripEmoji(s) {
  return s.replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2190}-\u{21FF}]/gu, "").replace(/\s+/g, " ").trim();
}
function eyes(o) { return C.createEyeTimer(Object.assign({intervalMs: 10000, durationMs: 2000, maxGapMs: 5000}, o || {})); }
function streak(o) {
  return C.createStreak(Object.assign({thresholdMs: 30000, maxGapMs: 5000, resetGapMs: 20000, snoozeMs: 6000}, o || {}));
}
function run(t, from, to, step, extra) {  // eventos no nulos de los ticks from..to
  var ev = [];
  for (var n = from; n <= to; n += step) { var e = t.tick(n, extra); if (e) ev.push([n, e]); }
  return ev;
}
// el mapa apunta, para cada caracter del texto limpio, al caracter de origen: reconstruirlo debe dar el mismo texto
function rebuild(segs, r) {
  return r.map.map(function (m, i) { var ch = segs[m[0]].charAt(m[1]); return /\s/.test(ch) ? " " : ch; }).join("");
}
"""

# nombre -> (js que hace `return` de un valor JSON, valor esperado)
CASES = {
    # ---- 1. abrir con la tarjeta: desde "Todos los detalles" se pliega ----
    "fold_finds_the_details_heading": (
        "return C.foldStart(['Resumen visual', 'Todos los detalles', '1. Problema']);", 1),
    "fold_ignores_case_accents_and_spaces": (
        "return [C.foldStart(['  TODOS   los detalles ']), C.foldStart(['Tódos los detálles'])];", [0, 0]),
    "fold_takes_the_first_of_two": (
        "return C.foldStart(['A', 'Todos los detalles', 'Todos los detalles']);", 1),
    "fold_needs_the_exact_heading": (
        "return [C.foldStart(['Todos los detalles extra']), C.foldStart(['Detalles']), C.foldStart([]),"
        " C.foldStart(null)];", [-1, -1, -1, -1]),

    # ---- 2. modo foco ----
    "focus_hides_both_panels_and_remembers_them": (
        "return C.enterFocus({sidebarOpen: true, footerOpen: true});",
        {"sidebarOpen": False, "footerOpen": False, "saved": {"sidebarOpen": True, "footerOpen": True}}),
    "focus_exit_restores_what_was_there": (
        "return C.exitFocus({sidebarOpen: false, footerOpen: true});", {"sidebarOpen": False, "footerOpen": True}),
    "focus_exit_without_memory_uses_the_defaults": (
        "return [C.exitFocus(null), C.exitFocus({sidebarOpen: 'si'})];",
        [{"sidebarOpen": False, "footerOpen": True}, {"sidebarOpen": False, "footerOpen": True}]),
    "shortcuts_do_not_fire_while_typing": (
        "return [C.isTypingTarget('INPUT', false), C.isTypingTarget('textarea', false), C.isTypingTarget('SELECT', false),"
        " C.isTypingTarget('DIV', true), C.isTypingTarget('MAIN', false), C.isTypingTarget(undefined, false)];",
        [True, True, True, True, False, False]),

    # ---- 3. micro-pausa al cambiar de documento ----
    "micro_pause_on_a_different_document": (
        "return C.shouldMicroPause({enabled: true, prevKey: 'tasks/a.md', nextKey: 'tasks/b.md', now: 100000,"
        " lastAt: null, minGapMs: 60000});", True),
    "micro_pause_not_on_first_open_same_doc_live_reload_or_when_off": (
        "var b = {enabled: true, prevKey: 'tasks/a.md', nextKey: 'tasks/b.md', now: 100000, lastAt: null, minGapMs: 60000};"
        "function w(p) { return C.shouldMicroPause(Object.assign({}, b, p)); }"
        "return [w({prevKey: ''}), w({nextKey: 'tasks/a.md'}), w({live: true}), w({enabled: false}), w({busy: true})];",
        [False, False, False, False, False]),
    "micro_pause_not_twice_within_the_gap": (
        "var b = {enabled: true, prevKey: 'a', nextKey: 'b', minGapMs: 60000};"
        "return [C.shouldMicroPause(Object.assign({}, b, {now: 100000, lastAt: 50000})),"
        " C.shouldMicroPause(Object.assign({}, b, {now: 110000, lastAt: 50000}))];",
        [False, True]),

    # ---- 4. 20-20-20 ----
    "eyes_start_after_the_interval_and_end_after_the_pause": (
        "return run(eyes(), 0, 14000, 1000);", [[10000, "eyes_start"], [12000, "eyes_end"]]),
    "eyes_view_counts_down": (
        "var t = eyes(); run(t, 0, 10000, 1000); t.tick(10500);"
        "return [t.getView(10500).phase, t.getView(10500).leftMs, t.getView(13000).phase];", ["eyes", 1500, "eyes"]),
    "eyes_cap_a_long_gap": (
        "var t = eyes(); t.tick(0); return [t.tick(60000), t.getView(60000).leftMs];", [None, 5000]),
    "eyes_do_not_count_while_paused_and_a_big_break_rests_them": (
        "var t = eyes(); run(t, 0, 8000, 1000); var during = run(t, 9000, 20000, 1000, true);"
        "return [during, run(t, 21000, 29000, 1000), t.tick(30000)];", [[], [], "eyes_start"]),
    "eyes_pause_mid_reminder_ends_it": (
        "var t = eyes(); run(t, 0, 10000, 1000); return [t.tick(10500, true), t.getView(10500).phase];",
        ["eyes_end", "working"]),
    "eyes_off_does_nothing": (
        "var t = eyes(); t.setEnabled(false, 0); return [run(t, 0, 30000, 1000), t.getView(30000).phase];",
        [[], "off"]),

    # ---- 5. cierre de racha ----
    "streak_alerts_once_at_the_threshold": (
        "var t = streak(); return [run(t, 0, 40000, 1000), t.getView().alerted];", [[[30000, "streak"]], True]),
    "streak_long_absence_starts_over": (
        "var t = streak(); run(t, 0, 25000, 1000); t.tick(46000);"
        "return [t.getView().workedMs, run(t, 47000, 70000, 1000)];", [0, []]),
    "streak_short_gap_is_capped_not_lost": (
        "var t = streak(); run(t, 0, 10000, 1000); t.tick(20000); return t.getView().workedMs;", 15000),
    "streak_snooze_gives_more_time_and_alerts_again": (
        "var t = streak(); run(t, 0, 30000, 1000); t.snooze(30000);"
        "return [t.getView().workedMs, run(t, 31000, 37000, 1000)];", [24000, [[36000, "streak"]]]),
    "streak_reset_starts_from_zero": (
        "var t = streak(); run(t, 0, 30000, 1000); t.reset(30000); return [t.getView(), run(t, 31000, 40000, 1000)];",
        [{"workedMs": 0, "alerted": False}, []]),
    "streak_survives_a_reload_but_not_a_long_absence": (
        "var a = streak(); run(a, 0, 20000, 1000); var saved = JSON.parse(JSON.stringify(a.serialize()));"
        "var b = streak(); b.restore(saved, 22000); var c = streak(); c.restore(saved, 90000);"
        "var d = streak(); d.restore({workedMs: 'x', lastTickAt: 20000}, 21000);"
        "var e = streak(); e.restore(null, 21000);"
        "return [b.getView().workedMs, c.getView().workedMs, d.getView().workedMs, e.getView().workedMs];",
        [22000, 0, 0, 0]),

    # ---- 6. temas ----
    "theme_cycles_and_sanitizes": (
        "return [C.nextTheme('auto'), C.nextTheme('sepia'), C.nextTheme('carbon'), C.nextTheme('raro'),"
        " C.sanitizeTheme('sepia'), C.sanitizeTheme(null), C.sanitizeTheme('blanco')];",
        ["sepia", "carbon", "auto", "sepia", "sepia", "auto", "auto"]),

    # ---- 7. regla de lectura ----
    "ruler_band_is_centered_on_the_line": (
        "return C.rulerBands(500, 120, 0, 1000);", {"top": 440, "bottom": 560}),
    "ruler_band_stays_inside_the_view": (
        "return [C.rulerBands(10, 120, 50, 1000), C.rulerBands(995, 120, 50, 1000), C.rulerBands(300, 2000, 50, 1000),"
        " C.rulerBands(NaN, 100, 0, 1000)];",
        [{"top": 50, "bottom": 170}, {"top": 880, "bottom": 1000}, {"top": 50, "bottom": 1000},
         {"top": 450, "bottom": 550}]),

    # ---- 8. bloques tematicos ----
    "blocks_parse_name_and_minutes": (
        "return C.parseBlocks('Correos = 60\\nRedactar: 45\\n  Lectura densa 50 min \\n');",
        [{"name": "Correos", "min": 60}, {"name": "Redactar", "min": 45}, {"name": "Lectura densa", "min": 50}]),
    "blocks_skip_bad_lines_and_clamp_minutes": (
        "return C.parseBlocks('sin minutos\\n= 30\\nLargo = 999\\nCero = 0\\n\\nBien = 20');",
        [{"name": "Largo", "min": 240}, {"name": "Cero", "min": 1}, {"name": "Bien", "min": 20}]),
    "blocks_round_trip_to_text": (
        "var b = [{name: 'A', min: 10}, {name: 'B c', min: 5}]; return C.parseBlocks(C.blocksToText(b));",
        [{"name": "A", "min": 10}, {"name": "B c", "min": 5}]),
    "blocks_default_has_four": ("return C.DEFAULT_BLOCKS.length;", 4),
    "block_at_finds_the_current_one": (
        "var b = [{name: 'A', min: 1}, {name: 'B', min: 2}];"
        "return [C.blockAt(b, 0), C.blockAt(b, 59999), C.blockAt(b, 60000), C.blockAt(b, 179999)];",
        [{"index": 0, "name": "A", "leftMs": 60000, "done": False},
         {"index": 0, "name": "A", "leftMs": 1, "done": False},
         {"index": 1, "name": "B", "leftMs": 120000, "done": False},
         {"index": 1, "name": "B", "leftMs": 1, "done": False}]),
    "block_at_end_and_edges": (
        "var b = [{name: 'A', min: 1}];"
        "return [C.blockAt(b, 60000), C.blockAt(b, -5), C.blockAt([], 0), C.blockAt(null, 0)];",
        [{"index": 1, "name": None, "leftMs": 0, "done": True},
         {"index": 0, "name": "A", "leftMs": 60000, "done": False}, None, None]),

    # ---- 9. palabra por palabra ----
    "map_text_matches_what_is_read_aloud": (
        "var cases = [['Hola ', 'mundo'], ['  \\u{1F4CA} Dominio  ', ' y\\tmas '], ['a\\u00a0b', '\\n\\nc'], ['\\u{1F7E2} **16**'],"
        " ['', ' '], ['flecha \\u2192 fin']];"
        "return cases.map(function (s) { var r = C.normalizeWithMap(s); return [r.text === stripEmoji(s.join('')),"
        " r.text.length === r.map.length, rebuild(s, r) === r.text]; });",
        [[True, True, True]] * 6),
    "map_points_into_the_right_segment": (
        "var r = C.normalizeWithMap(['Hola ', 'mundo']); return [r.text, r.map[0], r.map[5], r.map[9]];",
        ["Hola mundo", [0, 0], [1, 0], [1, 4]]),
    "map_keeps_utf16_offsets_after_an_emoji": (
        "var r = C.normalizeWithMap(['\\u{1F4CA}ab']); return [r.text, r.map[0], r.map[1]];", ["ab", [0, 2], [0, 3]]),
    "word_range_at_a_word": (
        "var t = 'uno dos tres'; return [C.wordRangeAt(t, 0), C.wordRangeAt(t, 4), C.wordRangeAt(t, 6), C.wordRangeAt(t, 8)];",
        [{"start": 0, "end": 3}, {"start": 4, "end": 7}, {"start": 4, "end": 7}, {"start": 8, "end": 12}]),
    "word_range_on_space_moves_to_the_next_word_and_rejects_bad_input": (
        "var t = 'uno dos '; return [C.wordRangeAt(t, 3), C.wordRangeAt(t, 7), C.wordRangeAt(t, -1), C.wordRangeAt(t, 99),"
        " C.wordRangeAt(t, 1.5), C.wordRangeAt('', 0)];",
        [{"start": 4, "end": 7}, None, None, None, None, None]),
}


@pytest.fixture(scope="module")
def results():
    return chrome_harness.run_cases([COMFORT_JS], PRELUDE, {name: js for name, (js, _) in CASES.items()})


@pytest.mark.parametrize("name", list(CASES))
def test_comfort_case(results, name):
    got = results[name]
    assert got["ok"], "el JS lanzo: %s" % got.get("error")
    assert got["value"] == CASES[name][1]
