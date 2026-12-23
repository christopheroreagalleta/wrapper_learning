/* Lectura con menos carga: logica pura (sin DOM), probada en test_comfort.py. index.html la usa y solo agrega
   la interfaz. Cubre:
   - abrir una task o nota con la tarjeta y el resumen, y "Todos los detalles" plegado (foldStart);
   - modo foco (enterFocus, exitFocus) y atajos de teclado que no se disparan escribiendo (isTypingTarget);
   - micro-pausa de 20 s al cambiar de documento (shouldMicroPause);
   - recordatorio 20-20-20 (createEyeTimer) y cierre de racha a las 4 h (createStreak);
   - temas sepia y gris carbon (sanitizeTheme, nextTheme) y regla de lectura (rulerBands);
   - bloques tematicos (parseBlocks, blocksToText, blockAt);
   - resaltado palabra por palabra al leer en voz alta (normalizeWithMap, wordRangeAt).
*/
(function (root) {
  "use strict";

  var MIN = 60000;

  function isNum(n) { return typeof n === "number" && isFinite(n); }

  // ---------- 1. plegado: desde el encabezado "Todos los detalles" ----------
  function normHeading(s) {
    return String(s).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, " ").trim();
  }
  function foldStart(texts) {
    if (!Array.isArray(texts)) return -1;
    for (var i = 0; i < texts.length; i++) {
      if (texts[i] != null && normHeading(texts[i]) === "todos los detalles") return i;
    }
    return -1;
  }

  // ---------- 2. modo foco ----------
  var FOCUS_DEFAULTS = { sidebarOpen: false, footerOpen: true };
  function enterFocus(state) {
    var s = state || {};
    return { sidebarOpen: false, footerOpen: false, saved: { sidebarOpen: !!s.sidebarOpen, footerOpen: !!s.footerOpen } };
  }
  function exitFocus(saved) {
    if (!saved || typeof saved.sidebarOpen !== "boolean" || typeof saved.footerOpen !== "boolean") {
      return { sidebarOpen: FOCUS_DEFAULTS.sidebarOpen, footerOpen: FOCUS_DEFAULTS.footerOpen };
    }
    return { sidebarOpen: saved.sidebarOpen, footerOpen: saved.footerOpen };
  }
  function isTypingTarget(tag, editable) {
    if (editable === true) return true;
    var t = String(tag || "").toUpperCase();
    return t === "INPUT" || t === "TEXTAREA" || t === "SELECT";
  }

  // ---------- 3. micro-pausa al cambiar de documento ----------
  // No en la primera apertura, ni al volver a dibujar el mismo archivo (cambio en disco), ni con otra pausa
  // en curso (busy), ni dos veces seguidas dentro de minGapMs (saltar entre archivos rapido no debe cansar).
  function shouldMicroPause(o) {
    if (!o || !o.enabled || o.live || o.busy) return false;
    if (!o.prevKey || !o.nextKey || o.prevKey === o.nextKey) return false;
    if (isNum(o.lastAt) && isNum(o.now) && o.now - o.lastAt < (o.minGapMs || 0)) return false;
    return true;
  }

  // ---------- 4. 20-20-20 ----------
  // Cuenta tiempo con la pagina abierta (un hueco por tick vale como mucho maxGapMs, igual que breaks.js).
  // Con paused=true (descanso grande o micro-pausa en curso) no cuenta: los ojos ya descansan, asi que el
  // conteo vuelve a cero, y un aviso en curso se cierra.
  function createEyeTimer(opts) {
    opts = opts || {};
    var cfg = { intervalMs: opts.intervalMs || 20 * MIN, durationMs: opts.durationMs || 20000,
                maxGapMs: opts.maxGapMs || 2 * MIN };
    var phase = opts.enabled === false ? "off" : "working";
    var workedMs = 0, endsAt = 0, lastTickAt = null;

    function tick(now, paused) {
      var prev = lastTickAt;
      lastTickAt = now;
      if (phase === "off") return null;
      if (paused) {
        workedMs = 0;
        if (phase === "eyes") { phase = "working"; return "eyes_end"; }
        return null;
      }
      if (phase === "eyes") {
        if (now >= endsAt) { phase = "working"; workedMs = 0; return "eyes_end"; }
        return null;
      }
      if (prev !== null && now > prev) workedMs += Math.min(now - prev, cfg.maxGapMs);
      if (workedMs >= cfg.intervalMs) { phase = "eyes"; endsAt = now + cfg.durationMs; return "eyes_start"; }
      return null;
    }
    function getView(now) {
      if (phase === "eyes") return { phase: "eyes", leftMs: Math.max(0, endsAt - now) };
      if (phase === "off") return { phase: "off", leftMs: 0 };
      return { phase: "working", leftMs: Math.max(0, cfg.intervalMs - workedMs) };
    }
    function setEnabled(on, now) {
      lastTickAt = now;
      if (!on) { phase = "off"; workedMs = 0; return; }
      if (phase === "off") { phase = "working"; workedMs = 0; }
    }
    return { tick: tick, getView: getView, setEnabled: setEnabled };
  }

  // ---------- 5. cierre de racha ----------
  // Tiempo seguido con la pagina abierta. Una ausencia de mas de resetGapMs (la PC dormida, el lector cerrado)
  // termina la racha; un hueco mas corto cuenta como mucho maxGapMs. Avisa una sola vez al llegar al umbral.
  function createStreak(opts) {
    opts = opts || {};
    var cfg = { thresholdMs: opts.thresholdMs || 240 * MIN, maxGapMs: opts.maxGapMs || 2 * MIN,
                resetGapMs: opts.resetGapMs || 20 * MIN, snoozeMs: opts.snoozeMs || 30 * MIN };
    var workedMs = 0, alerted = false, lastTickAt = null;

    function credit(gap) {
      if (gap > cfg.resetGapMs) { workedMs = 0; alerted = false; }
      else if (gap > 0) workedMs += Math.min(gap, cfg.maxGapMs);
    }
    function tick(now) {
      if (lastTickAt !== null) credit(now - lastTickAt);
      lastTickAt = now;
      if (!alerted && workedMs >= cfg.thresholdMs) { alerted = true; return "streak"; }
      return null;
    }
    function getView() { return { workedMs: workedMs, alerted: alerted }; }
    function snooze(now) { alerted = false; workedMs = Math.max(0, cfg.thresholdMs - cfg.snoozeMs); lastTickAt = now; }
    function reset(now) { workedMs = 0; alerted = false; lastTickAt = now; }
    function serialize() { return { workedMs: workedMs, alerted: alerted, lastTickAt: lastTickAt }; }
    // un valor guardado roto arranca de cero; uno bueno suma el hueco hasta ahora como un tick mas
    function restore(saved, now) {
      reset(now);
      if (!saved || typeof saved !== "object" || !isNum(saved.workedMs) || saved.workedMs < 0 || !isNum(saved.lastTickAt)) return;
      workedMs = saved.workedMs;
      alerted = saved.alerted === true;
      credit(now - saved.lastTickAt);
      lastTickAt = now;
    }
    return { tick: tick, getView: getView, snooze: snooze, reset: reset, serialize: serialize, restore: restore };
  }

  // ---------- 6. temas ----------
  var THEMES = ["auto", "sepia", "carbon"];
  function sanitizeTheme(v) { return THEMES.indexOf(v) >= 0 ? v : "auto"; }
  function nextTheme(v) { return THEMES[(THEMES.indexOf(sanitizeTheme(v)) + 1) % THEMES.length]; }

  // ---------- 7. regla de lectura ----------
  // La franja clara de alto bandPx, centrada en anchorY y siempre dentro de [viewTop, viewBottom].
  function rulerBands(anchorY, bandPx, viewTop, viewBottom) {
    var h = viewBottom - viewTop;
    if (bandPx >= h) return { top: viewTop, bottom: viewBottom };
    var y = isNum(anchorY) ? anchorY : viewTop + h / 2;
    var top = Math.min(Math.max(y - bandPx / 2, viewTop), viewBottom - bandPx);
    return { top: top, bottom: top + bandPx };
  }

  // ---------- 8. bloques tematicos ----------
  var MAX_BLOCKS = 8;
  var DEFAULT_BLOCKS = [{ name: "Correos y datos", min: 60 }, { name: "Redactar y analizar", min: 60 },
                        { name: "Lectura densa", min: 60 }, { name: "Revisión final", min: 60 }];
  // Una linea por bloque: "Nombre = 60", "Nombre: 60" o "Nombre 60 min". Las lineas sin nombre o sin minutos
  // se saltan; los minutos quedan entre 1 y 240.
  function parseBlocks(text) {
    var out = [];
    String(text || "").split(/\r?\n/).forEach(function (line) {
      var m = /^(.*?)\s*[=:]?\s*(\d+)\s*(?:min)?\s*$/i.exec(line.trim());
      if (!m) return;
      var name = m[1].replace(/[=:\s]+$/, "").trim();
      if (!name || out.length >= MAX_BLOCKS) return;
      out.push({ name: name, min: Math.min(240, Math.max(1, parseInt(m[2], 10))) });
    });
    return out;
  }
  function blocksToText(blocks) {
    return (blocks || []).map(function (b) { return b.name + " = " + b.min; }).join("\n");
  }
  function blockAt(blocks, elapsedMs) {
    if (!Array.isArray(blocks) || !blocks.length) return null;
    var t = isNum(elapsedMs) && elapsedMs > 0 ? elapsedMs : 0;
    var end = 0;
    for (var i = 0; i < blocks.length; i++) {
      end += blocks[i].min * MIN;
      if (t < end) return { index: i, name: blocks[i].name, leftMs: end - t, done: false };
    }
    return { index: blocks.length, name: null, leftMs: 0, done: true };
  }

  // ---------- 9. palabra por palabra ----------
  // El mismo texto que index.html lee en voz alta (quita esos emoji, junta espacios, recorta), y para cada
  // caracter, de que segmento (nodo de texto) y en que posicion UTF-16 sale: asi una palabra que anuncia la voz
  // se puede marcar en la pagina sin tocar el HTML.
  var EMOJI = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2190}-\u{21FF}]/u;
  function normalizeWithMap(segments) {
    var text = "", map = [], pending = null;
    (segments || []).forEach(function (seg, si) {
      seg = String(seg);
      for (var i = 0; i < seg.length;) {
        var cp = seg.codePointAt(i), ch = String.fromCodePoint(cp), w = ch.length;
        if (EMOJI.test(ch)) { i += w; continue; }
        if (/\s/.test(ch)) { if (pending === null) pending = [si, i]; i += w; continue; }
        if (pending !== null && text.length) { text += " "; map.push(pending); }
        pending = null;
        for (var k = 0; k < w; k++) { map.push([si, i + k]); }
        text += ch;
        i += w;
      }
    });
    return { text: text, map: map };
  }
  function wordRangeAt(text, i) {
    var s = String(text || "");
    if (typeof i !== "number" || i % 1 !== 0 || i < 0 || i >= s.length) return null;
    while (i < s.length && /\s/.test(s.charAt(i))) i++;
    if (i >= s.length) return null;
    var start = i, end = i;
    while (start > 0 && !/\s/.test(s.charAt(start - 1))) start--;
    while (end < s.length && !/\s/.test(s.charAt(end))) end++;
    return { start: start, end: end };
  }

  root.ReaderComfort = {
    foldStart: foldStart, isTypingTarget: isTypingTarget, enterFocus: enterFocus, exitFocus: exitFocus,
    shouldMicroPause: shouldMicroPause, createEyeTimer: createEyeTimer, createStreak: createStreak,
    sanitizeTheme: sanitizeTheme, nextTheme: nextTheme, rulerBands: rulerBands, parseBlocks: parseBlocks,
    blocksToText: blocksToText, blockAt: blockAt, normalizeWithMap: normalizeWithMap, wordRangeAt: wordRangeAt,
    DEFAULT_BLOCKS: DEFAULT_BLOCKS
  };
})(typeof window !== "undefined" ? window : this);
