/* Bring Your Own Token (BYT) AI Assistant + MCP-style local tools for School of Thought Reader.
   Mirrors the mcp_memoria tools (listar, buscar, leer, documento_actual) directly in the browser
   against the static ./data.json corpus — zero backend, zero token cost to the host.
*/
(function (root) {
  "use strict";

  var STORAGE_KEY = "school-byt-prefs";
  var SYSTEM_PROMPT = [
    "You are the Study Assistant for Christopher Orea's Philosophy & School of Thought.",
    "You have MCP-compatible tools (listar, buscar, leer, documento_actual) over his architecture notes and enterprise case studies.",
    "Always ground your answers in the documents retrieved via tools. Cite the exact document name and key metrics.",
    "Answer concisely in the same language the user asks in (Spanish or English)."
  ].join(" ");

  function getData() {
    return root.__SCHOOL_DATA__ || { philosophy: [], cases: [] };
  }

  function getCurrentDoc() {
    return root.__SCHOOL_ACTIVE_DOC__ || null;
  }

  function collectionNames(d) {
    return Object.keys(d || {}).filter(function (k) {
      return k !== "generated_at" && !/_html$/.test(k) && Array.isArray(d[k]);
    });
  }

  // ---------- MCP-equivalent local tools ----------
  function toolListar() {
    var d = getData();
    var out = [];
    collectionNames(d).forEach(function (cat) {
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
    collectionNames(d).forEach(function (cat) {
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
      collectionNames(d).some(function (c) {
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
  function callGemini(apiKey, userPrompt, onToolLog) {
    var contents = [{ role: "user", parts: [{ text: userPrompt }] }];
    var tools = [{ functionDeclarations: TOOL_DEFS }];
    var url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key=" + encodeURIComponent(apiKey);

    function step(depth) {
      if (depth > 4) return Promise.resolve("Reached maximum tool call depth.");
      return fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          systemInstruction: { parts: [{ text: SYSTEM_PROMPT }] },
          contents: contents,
          tools: tools
        })
      }).then(function (r) {
        return r.json().then(function (j) {
          if (!r.ok) throw new Error((j.error && j.error.message) || ("Gemini HTTP " + r.status));
          var cand = j.candidates && j.candidates[0];
          var parts = (cand && cand.content && cand.content.parts) || [];
          var fnCalls = parts.filter(function (p) { return !!p.functionCall; });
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

  function callOpenAI(apiKey, userPrompt, onToolLog) {
    var messages = [
      { role: "system", content: SYSTEM_PROMPT },
      { role: "user", content: userPrompt }
    ];
    var tools = TOOL_DEFS.map(function (t) { return { type: "function", function: t }; });

    function step(depth) {
      if (depth > 4) return Promise.resolve("Reached maximum tool call depth.");
      return fetch("https://api.openai.com/v1/chat/completions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": "Bearer " + apiKey
        },
        body: JSON.stringify({
          model: "gpt-4o-mini",
          messages: messages,
          tools: tools
        })
      }).then(function (r) {
        return r.json().then(function (j) {
          if (!r.ok) throw new Error((j.error && j.error.message) || ("OpenAI HTTP " + r.status));
          var msg = j.choices && j.choices[0] && j.choices[0].message;
          if (!msg) return "(Empty response)";
          if (!msg.tool_calls || !msg.tool_calls.length) {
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

  function callClaude(apiKey, userPrompt, onToolLog) {
    var messages = [{ role: "user", content: userPrompt }];
    var tools = TOOL_DEFS.map(function (t) {
      return { name: t.name, description: t.description, input_schema: t.parameters };
    });

    function step(depth) {
      if (depth > 4) return Promise.resolve("Reached maximum tool call depth.");
      return fetch("https://api.anthropic.com/v1/messages", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-api-key": apiKey,
          "anthropic-version": "2023-06-01",
          "anthropic-dangerous-direct-browser-access": "true"
        },
        body: JSON.stringify({
          model: "claude-sonnet-4-20250514",
          max_tokens: 1024,
          system: SYSTEM_PROMPT,
          messages: messages,
          tools: tools
        })
      }).then(function (r) {
        return r.json().then(function (j) {
          if (!r.ok) throw new Error((j.error && j.error.message) || ("Claude HTTP " + r.status));
          var content = j.content || [];
          var uses = content.filter(function (b) { return b.type === "tool_use"; });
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
    var mcpBox = document.getElementById("byt-mcp-box");

    if (!btnOpen || !drawer) return;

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

    function appendMsg(cls, text) {
      var div = document.createElement("div");
      div.className = "byt-msg " + cls;
      div.textContent = text;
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
      var thinking = appendMsg("byt-tool", "Thinking with MCP tools...");
      btnSend.disabled = true;

      var onTool = function (name, args) {
        appendMsg("byt-tool", "MCP Tool: " + name + "(" + JSON.stringify(args) + ")");
      };

      var provider = selProvider.value;
      var call = provider === "openai"
        ? callOpenAI(key, q, onTool)
        : provider === "claude"
          ? callClaude(key, q, onTool)
          : callGemini(key, q, onTool);

      call.then(function (ans) {
        if (thinking && thinking.parentNode) thinking.parentNode.removeChild(thinking);
        appendMsg("byt-bot", ans);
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
