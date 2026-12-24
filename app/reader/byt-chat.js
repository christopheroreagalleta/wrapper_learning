/* Bring Your Own Token (BYT) AI Assistant + MCP-style local tools for School of Thought Reader.
   Mirrors the mcp_memoria tools (listar, buscar, leer, documento_actual) directly in the browser
   against the static ./data.json corpus — zero backend, zero token cost to the host.
*/
(function (root) {
  "use strict";

  var STORAGE_KEY = "school-byt-prefs";
  var MAX_TOOL_ROUNDS = 10;
  var chatHistory = [];
  var SYSTEM_PROMPT = [
    "You are the Study Assistant for Christopher Orea's Philosophy & School of Thought.",
    "You have MCP-compatible tools (listar, buscar, leer, documento_actual) over his architecture notes and enterprise case studies.",
    "Always ground your answers in the documents retrieved via tools. Cite the exact document name and key metrics.",
    "Format responses cleanly using Markdown headings, bullet lists, and tables when comparing items.",
    "Answer concisely in the same language the user asks in (Spanish or English)."
  ].join(" ");

  function getData() {
    return root.__SCHOOL_DATA__ || { philosophy: [], cases: [] };
  }

  function getCurrentDoc() {
    return root.__SCHOOL_ACTIVE_DOC__ || null;
  }

  // ---------- MCP-equivalent local tools ----------
  function toolListar() {
    var d = getData();
    var out = [];
    ["philosophy", "cases"].forEach(function (cat) {
      (d[cat] || []).forEach(function (entry) {
        out.push({ collection: cat, name: entry.name });
      });
    });
    return { documents: out };
  }

  function toolBuscar(args) {
    var q = String((args && args.query) || "").trim().toLowerCase();
    if (!q) return { matches: [] };
    var d = getData();
    var terms = q.split(/\s+/).filter(Boolean);
    var matches = [];
    ["philosophy", "cases"].forEach(function (cat) {
      (d[cat] || []).forEach(function (entry) {
        var text = entry.content || "";
        var lower = text.toLowerCase();
        var score = 0;
        terms.forEach(function (t) {
          if (lower.indexOf(t) >= 0) score += 1;
        });
        if (score > 0) {
          var firstIdx = lower.indexOf(terms[0]);
          var start = Math.max(0, firstIdx - 120);
          var snippet = text.slice(start, start + 360).replace(/\s+/g, " ").trim();
          matches.push({
            collection: cat,
            name: entry.name,
            score: score,
            snippet: snippet
          });
        }
      });
    });
    matches.sort(function (a, b) { return b.score - a.score; });
    return { matches: matches.slice(0, 6) };
  }

  function toolLeer(args) {
    var cat = String((args && args.collection) || "").trim();
    var name = String((args && args.name) || "").trim();
    var d = getData();
    var list = d[cat] || [];
    var found = list.filter(function (e) { return e.name === name; })[0];
    if (!found) {
      ["philosophy", "cases"].some(function (c) {
        var hit = (d[c] || []).filter(function (e) { return e.name === name; })[0];
        if (hit) { found = hit; cat = c; return true; }
        return false;
      });
    }
    if (!found) return { error: "Document not found: " + name };
    return { collection: cat, name: found.name, content: found.content.slice(0, 14000) };
  }

  function toolDocumentoActual() {
    var cur = getCurrentDoc();
    if (!cur || !cur.name) return { active: false };
    return {
      active: true,
      collection: cur.collection,
      name: cur.name,
      content: (cur.content || "").slice(0, 14000)
    };
  }

  function runTool(name, args) {
    if (name === "listar") return toolListar();
    if (name === "buscar") return toolBuscar(args);
    if (name === "leer") return toolLeer(args);
    if (name === "documento_actual") return toolDocumentoActual();
    return { error: "Unknown tool: " + name };
  }

  var TOOL_DEFS = [
    {
      name: "listar",
      description: "List all available philosophy documents and case studies in the reader.",
      parameters: { type: "object", properties: {}, required: [] }
    },
    {
      name: "buscar",
      description: "Search across all philosophy notes and case studies by keyword.",
      parameters: {
        type: "object",
        properties: { query: { type: "string", description: "Keywords to search for" } },
        required: ["query"]
      }
    },
    {
      name: "leer",
      description: "Read the full markdown content of a specific document.",
      parameters: {
        type: "object",
        properties: {
          collection: { type: "string", description: "philosophy or cases" },
          name: { type: "string", description: "Exact filename, e.g. 01_deterministic-ontology-engine.md" }
        },
        required: ["name"]
      }
    },
    {
      name: "documento_actual",
      description: "Read the document currently open in the user's reader.",
      parameters: { type: "object", properties: {}, required: [] }
    }
  ];

  // ---------- Provider adapters (BYT direct from browser) ----------
  function callGemini(apiKey, historyMsgs, onToolLog) {
    var contents = historyMsgs.map(function (m) {
      return { role: m.role === "assistant" ? "model" : "user", parts: [{ text: String(m.content || "") }] };
    });
    var tools = [{ functionDeclarations: TOOL_DEFS }];
    var url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key=" + encodeURIComponent(apiKey);

    function step(depth) {
      var allowTools = depth < MAX_TOOL_ROUNDS;
      var payload = {
        systemInstruction: { parts: [{ text: SYSTEM_PROMPT }] },
        contents: contents
      };
      if (allowTools) {
        payload.tools = tools;
      } else {
        contents.push({
          role: "user",
          parts: [{ text: "Tool call limit reached. Synthesize a complete, well-structured final answer now using only the information already gathered." }]
        });
      }
      return fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      }).then(function (r) {
        return r.json().then(function (j) {
          if (!r.ok) throw new Error((j.error && j.error.message) || ("Gemini HTTP " + r.status));
          var cand = j.candidates && j.candidates[0];
          var parts = (cand && cand.content && cand.content.parts) || [];
          var fnCalls = allowTools ? parts.filter(function (p) { return !!p.functionCall; }) : [];
          if (!fnCalls.length) {
            return parts.map(function (p) { return p.text || ""; }).join("").trim() || "(Empty response)";
          }
          contents.push({ role: "model", parts: parts });
          var responseParts = fnCalls.map(function (p) {
            var fc = p.functionCall;
            if (onToolLog) onToolLog(fc.name, fc.args || {});
            var result = runTool(fc.name, fc.args || {});
            return { functionResponse: { name: fc.name, response: result } };
          });
          contents.push({ role: "user", parts: responseParts });
          return step(depth + 1);
        });
      });
    }
    return step(0);
  }

  function callOpenAI(apiKey, historyMsgs, onToolLog) {
    var messages = [{ role: "system", content: SYSTEM_PROMPT }].concat(
      historyMsgs.map(function (m) { return { role: m.role, content: String(m.content || "") }; })
    );
    var tools = TOOL_DEFS.map(function (t) { return { type: "function", function: t }; });

    function step(depth) {
      var allowTools = depth < MAX_TOOL_ROUNDS;
      var payload = { model: "gpt-4o-mini", messages: messages };
      if (allowTools) {
        payload.tools = tools;
      } else {
        messages.push({
          role: "user",
          content: "Tool call limit reached. Synthesize a complete, well-structured final answer now using only the information already gathered."
        });
      }
      return fetch("https://api.openai.com/v1/chat/completions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": "Bearer " + apiKey
        },
        body: JSON.stringify(payload)
      }).then(function (r) {
        return r.json().then(function (j) {
          if (!r.ok) throw new Error((j.error && j.error.message) || ("OpenAI HTTP " + r.status));
          var msg = j.choices && j.choices[0] && j.choices[0].message;
          if (!msg) return "(Empty response)";
          if (!allowTools || !msg.tool_calls || !msg.tool_calls.length) {
            return (msg.content || "").trim();
          }
          messages.push(msg);
          msg.tool_calls.forEach(function (tc) {
            var args = {};
            try { args = JSON.parse(tc.function.arguments || "{}"); } catch (e) {}
            if (onToolLog) onToolLog(tc.function.name, args);
            var res = runTool(tc.function.name, args);
            messages.push({ role: "tool", tool_call_id: tc.id, content: JSON.stringify(res) });
          });
          return step(depth + 1);
        });
      });
    }
    return step(0);
  }

  function callClaude(apiKey, historyMsgs, onToolLog) {
    var messages = historyMsgs.map(function (m) {
      return { role: m.role === "assistant" ? "assistant" : "user", content: String(m.content || "") };
    });
    var tools = TOOL_DEFS.map(function (t) {
      return { name: t.name, description: t.description, input_schema: t.parameters };
    });

    function step(depth) {
      var allowTools = depth < MAX_TOOL_ROUNDS;
      var payload = {
        model: "claude-sonnet-4-20250514",
        max_tokens: 1536,
        system: SYSTEM_PROMPT,
        messages: messages
      };
      if (allowTools) {
        payload.tools = tools;
      } else {
        messages.push({
          role: "user",
          content: "Tool call limit reached. Synthesize a complete, well-structured final answer now using only the information already gathered."
        });
      }
      return fetch("https://api.anthropic.com/v1/messages", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-api-key": apiKey,
          "anthropic-version": "2023-06-01",
          "anthropic-dangerous-direct-browser-access": "true"
        },
        body: JSON.stringify(payload)
      }).then(function (r) {
        return r.json().then(function (j) {
          if (!r.ok) throw new Error((j.error && j.error.message) || ("Claude HTTP " + r.status));
          var content = j.content || [];
          var uses = allowTools ? content.filter(function (b) { return b.type === "tool_use"; }) : [];
          if (!uses.length) {
            return content.filter(function (b) { return b.type === "text"; }).map(function (b) { return b.text; }).join("\n").trim();
          }
          messages.push({ role: "assistant", content: content });
          var results = uses.map(function (u) {
            if (onToolLog) onToolLog(u.name, u.input || {});
            var res = runTool(u.name, u.input || {});
            return { type: "tool_result", tool_use_id: u.id, content: JSON.stringify(res) };
          });
          messages.push({ role: "user", content: results });
          return step(depth + 1);
        });
      });
    }
    return step(0);
  }

  function simpleMarkdown(md) {
    var esc = String(md || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    var codeBlocks = [];
    esc = esc.replace(/```([\w-]*)[\r\n]+([\s\S]*?)```/g, function (_, _lang, code) {
      var idx = codeBlocks.length;
      codeBlocks.push("<pre><code>" + code.replace(/[\r\n]+$/, "") + "</code></pre>");
      return "@@CODEBLOCK_" + idx + "@@";
    });
    function inlineFmt(s) {
      return s
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\*([^*]+)\*/g, "<em>$1</em>")
        .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    }
    var lines = esc.split(/\r?\n/);
    var out = [], inTable = false, inUl = false, inOl = false;
    function closeLists() {
      if (inUl) { out.push("</ul>"); inUl = false; }
      if (inOl) { out.push("</ol>"); inOl = false; }
    }
    function closeTable() {
      if (inTable) { out.push("</table></div>"); inTable = false; }
    }
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i].trim();
      if (/^@@CODEBLOCK_\d+@@$/.test(line)) {
        closeTable(); closeLists();
        out.push(line);
        continue;
      }
      if (line.indexOf("|") === 0 && line.lastIndexOf("|") === line.length - 1 && line.length > 1) {
        closeLists();
        if (/^\|[\s\-:|]+\|$/.test(line)) continue;
        if (!inTable) { out.push('<div class="table-wrap"><table>'); inTable = true; }
        var cells = line.slice(1, -1).split("|").map(function (c) { return inlineFmt(c.trim()); });
        var isHeader = (i + 1 < lines.length && /^\|[\s\-:|]+\|$/.test(lines[i + 1].trim()));
        var tag = isHeader ? "th" : "td";
        out.push("<tr>" + cells.map(function (c) { return "<" + tag + ">" + c + "</" + tag + ">"; }).join("") + "</tr>");
        continue;
      }
      closeTable();
      if (/^###\s+/.test(line)) { closeLists(); out.push("<h3>" + inlineFmt(line.slice(4)) + "</h3>"); continue; }
      if (/^##\s+/.test(line)) { closeLists(); out.push("<h2>" + inlineFmt(line.slice(3)) + "</h2>"); continue; }
      if (/^[-*]\s+/.test(line)) {
        if (inOl) { out.push("</ol>"); inOl = false; }
        if (!inUl) { out.push("<ul>"); inUl = true; }
        out.push("<li>" + inlineFmt(line.replace(/^[-*]\s+/, "")) + "</li>");
        continue;
      }
      if (/^\d+\.\s+/.test(line)) {
        if (inUl) { out.push("</ul>"); inUl = false; }
        if (!inOl) { out.push("<ol>"); inOl = true; }
        out.push("<li>" + inlineFmt(line.replace(/^\d+\.\s+/, "")) + "</li>");
        continue;
      }
      closeLists();
      if (line) out.push("<p>" + inlineFmt(line) + "</p>");
    }
    closeTable();
    closeLists();
    return out.join("").replace(/@@CODEBLOCK_(\d+)@@/g, function (_, idx) {
      return codeBlocks[Number(idx)] || "";
    });
  }

  // ---------- UI Drawer ----------
  function initUI() {
    var btnOpen = document.getElementById("btn-byt-chat");
    var drawer = document.getElementById("byt-drawer");
    var btnClose = document.getElementById("byt-close");
    var selProvider = document.getElementById("byt-provider");
    var inKey = document.getElementById("byt-key");
    var inPrompt = document.getElementById("byt-prompt");
    var btnSend = document.getElementById("byt-send");
    var logEl = document.getElementById("byt-log");
    var btnMcp = document.getElementById("byt-mcp-toggle");
    var btnClear = document.getElementById("byt-clear");
    var mcpBox = document.getElementById("byt-mcp-box");

    if (!btnOpen || !drawer) return;

    var initialBotHtml = logEl && logEl.firstElementChild ? logEl.firstElementChild.outerHTML : "";

    try {
      var saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
      if (saved.provider) selProvider.value = saved.provider;
      if (saved.key) inKey.value = saved.key;
    } catch (e) {}

    function savePrefs() {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({
          provider: selProvider.value,
          key: inKey.value
        }));
      } catch (e) {}
    }

    selProvider.addEventListener("change", savePrefs);
    inKey.addEventListener("input", savePrefs);

    btnOpen.addEventListener("click", function () {
      drawer.classList.toggle("open");
    });
    btnClose.addEventListener("click", function () {
      drawer.classList.remove("open");
    });
    if (btnMcp && mcpBox) {
      btnMcp.addEventListener("click", function () {
        mcpBox.style.display = mcpBox.style.display === "none" ? "block" : "none";
      });
    }
    if (btnClear && logEl) {
      btnClear.addEventListener("click", function () {
        chatHistory = [];
        logEl.innerHTML = initialBotHtml;
      });
    }

    function appendMsg(cls, text, toolsUsed) {
      var div = document.createElement("div");
      div.className = "byt-msg " + cls;
      if (cls === "byt-bot") {
        var badges = "";
        if (toolsUsed && toolsUsed.length) {
          var uniq = [];
          toolsUsed.forEach(function (t) { if (uniq.indexOf(t) < 0) uniq.push(t); });
          badges = '<div class="byt-tools">' + uniq.map(function (t) {
            return '<span class="byt-tool-badge">Tool: ' + t + '</span>';
          }).join("") + "</div>";
        }
        div.innerHTML = badges + simpleMarkdown(text);
      } else {
        div.textContent = text;
      }
      logEl.appendChild(div);
      logEl.scrollTop = logEl.scrollHeight;
      return div;
    }

    function send() {
      var key = (inKey.value || "").trim();
      var q = (inPrompt.value || "").trim();
      if (!key) {
        appendMsg("byt-err", "Paste your Gemini, OpenAI, or Claude API Key first (Bring Your Own Token).");
        inKey.focus();
        return;
      }
      if (!q) return;
      inPrompt.value = "";
      appendMsg("byt-user", q);
      chatHistory.push({ role: "user", content: q });
      var thinking = appendMsg("byt-tool", "Thinking...");
      btnSend.disabled = true;

      var toolsUsed = [];
      var onTool = function (name) {
        toolsUsed.push(name);
        if (thinking) thinking.textContent = "Reading notes (" + name + ")...";
      };

      var provider = selProvider.value;
      var call = provider === "openai"
        ? callOpenAI(key, chatHistory, onTool)
        : provider === "claude"
          ? callClaude(key, chatHistory, onTool)
          : callGemini(key, chatHistory, onTool);

      call.then(function (ans) {
        if (thinking && thinking.parentNode) thinking.parentNode.removeChild(thinking);
        chatHistory.push({ role: "assistant", content: ans });
        appendMsg("byt-bot", ans, toolsUsed);
      }).catch(function (err) {
        if (thinking && thinking.parentNode) thinking.parentNode.removeChild(thinking);
        appendMsg("byt-err", "Error: " + (err.message || err));
      }).then(function () {
        btnSend.disabled = false;
      });
    }

    btnSend.addEventListener("click", send);
    inPrompt.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        send();
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initUI);
  } else {
    initUI();
  }
})(window);
