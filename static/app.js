/* Book chatbot web page: plain JS, no build step. Server text only ever goes in as text nodes. */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const [log, emptyState, form, input, sendBtn, pill] = ["#log", "#empty", "#ask-form", "#question", "#send", "#health"].map($);
  const [evidencePanel, evidenceBox, evidenceFor, metricsBox] = ["#evidence-panel", "#evidence", "#evidence-for", "#metrics"].map($);
  const evidenceHint = evidenceBox.firstElementChild;
  const SESSION_KEY = "mle-book-chatbot-session";

  let sessionId = loadSession();
  let busy = false, controller = null, activeMsg = null;

  // ---- helpers
  /** Build an element. Children that are strings become text nodes, never parsed HTML. */
  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value == null || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children) if (child != null) node.append(child);
    return node;
  }

  const fmtMs = (ms) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`);
  const fmtInt = (n) => Number(n || 0).toLocaleString("en-US");
  const fmtCost = (usd) => {
    const c = Number(usd || 0);
    return c === 0 ? "$0" : c < 0.0001 ? "<$0.0001" : `$${c.toFixed(4)}`;
  };
  const safeType = (t) => (/^[a-z]+$/.test(t) ? t : "text");
  const media = (q) => window.matchMedia(q).matches;
  const hint = (text) => el("p", { class: "hint", text });
  const scrollLog = () => { log.scrollTop = log.scrollHeight; };
  /** "p.33 · Figure 7.1.1 · 7.1 Decision Trees" or "p.16 · text · 3.2 Fitting by Least Squares" */
  const sourceText = (s) => [`p.${s.page}`, s.label || s.type, s.section].filter(Boolean).join(" · ");

  // ---- session (kept in localStorage so follow-up questions survive a reload)
  function newSessionId() {
    const bytes = crypto.getRandomValues(new Uint8Array(16)); // unlike randomUUID, works on plain http
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  function saveSession(id) {
    try { localStorage.setItem(SESSION_KEY, id); } catch { /* private mode: memory only */ }
  }

  function loadSession() {
    let id = null;
    try { id = localStorage.getItem(SESSION_KEY); } catch { /* ignore */ }
    if (id && /^[A-Za-z0-9_-]{1,64}$/.test(id)) return id;
    id = newSessionId();
    saveSession(id);
    return id;
  }

  // ---- health pill and usage panel
  function setPill(state, label, detail) {
    pill.className = `pill pill-${state}`;
    pill.textContent = label;
    pill.title = detail;
    pill.setAttribute("aria-label", `Status: ${label}. ${detail}`);
  }

  async function checkHealth() {
    try {
      const h = await (await fetch("/health", { cache: "no-store" })).json();
      if (h.status === "ok") {
        const vision = h.vision ? ` · pictures read by: ${h.vision}` : "";
        setPill("ok", "Ready", `Book index: ${fmtInt(h.chunks)} passages · LLM: ${h.llm}${vision}`);
      }
      else setPill("degraded", "Degraded", h.problem || "Part of the chatbot is not configured");
    } catch {
      setPill("down", "Offline", "The server cannot be reached");
    }
  }

  async function refreshMetrics() {
    try {
      const res = await fetch("/metrics", { cache: "no-store" });
      if (!res.ok) throw new Error(String(res.status));
      const m = await res.json();
      const lat = m.latency_ms || {};
      const rows = [
        ["Questions answered", fmtInt(m.requests)],
        ["LLM calls", fmtInt(m.llm_calls)],
        ["“I don’t know” answers", fmtInt(m.dont_know_answers)],
        ["Errors", fmtInt(m.errors)],
        ["Tokens in / out", `${fmtInt(m.input_tokens)} / ${fmtInt(m.output_tokens)}`],
        ["Estimated cost", fmtCost(m.estimated_cost_usd)],
        ["Latency p50 / p95", `${fmtMs(lat.p50 || 0)} / ${fmtMs(lat.p95 || 0)}`],
        ["Slowest answer", fmtMs(lat.max || 0)],
      ];
      metricsBox.replaceChildren(el("dl", {}, ...rows.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })])));
    } catch {
      metricsBox.replaceChildren(hint("Usage figures are not available yet."));
    }
  }

  // ---- markdown pipe tables -> <table>
  /** Split one table row into cells; "\|" is a literal pipe inside a cell. */
  function splitRow(line) {
    let s = line.trim();
    if (s.startsWith("|")) s = s.slice(1);
    if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
    const cells = [];
    let cur = "";
    for (let i = 0; i < s.length; i++) {
      if (s[i] === "\\" && s[i + 1] === "|") { cur += "|"; i++; }
      else if (s[i] === "|") { cells.push(cur.trim()); cur = ""; }
      else cur += s[i];
    }
    cells.push(cur.trim());
    return cells;
  }

  function renderTable(md, label, caption) {
    const lines = String(md).split(/\r?\n/).filter((l) => l.trim());
    if (lines.length < 2) return el("pre", { text: md });
    const isSeparator = /^[\s|:-]+$/.test(lines[1]) && lines[1].includes("-");
    const header = splitRow(lines[0]);
    const rows = lines.slice(isSeparator ? 2 : 1).map(splitRow);
    const width = Math.max(header.length, ...rows.map((r) => r.length));
    const pad = (r) => r.concat(Array(width - r.length).fill(""));
    return el("div", { class: "table-wrap", tabindex: "0", role: "region", "aria-label": label || "Table" },
      el("table", {},
        caption ? el("caption", { text: caption }) : null,
        el("thead", {}, el("tr", {}, ...pad(header).map((h) => el("th", { scope: "col", text: h })))),
        el("tbody", {}, ...rows.map((r) => el("tr", {}, ...pad(r).map((c) => el("td", { text: c })))))));
  }

  // ---- evidence panel
  function renderEvidence(ev) {
    const card = el("article", { class: `ev ev-${safeType(ev.type)}`, "data-label": ev.label || "" },
      el("header", { class: "ev-head" },
        el("h3", { text: ev.label || "From the book" }),
        el("span", { class: "ev-page", text: `p.${ev.page}` })));
    const url = typeof ev.image_url === "string" && /^\/(?!\/)/.test(ev.image_url) ? ev.image_url : null;
    if (ev.type === "figure" && url) {
      card.append(el("figure", {},
        el("a", { class: "ev-img", href: url, target: "_blank", rel: "noopener", title: "Open the full-size figure" },
          el("img", { src: url, alt: ev.label || "Figure from the book", loading: "lazy" })),
        ev.caption ? el("figcaption", { text: ev.caption }) : null));
    } else if (ev.markdown) {
      card.append(renderTable(ev.markdown, ev.label, ev.caption));
    } else if (ev.caption) {
      card.append(hint(ev.caption));
    }
    return card;
  }

  /** Show one answer's evidence; focusLabel highlights the item a clicked source chip points at. */
  function showEvidence(m, focusLabel = "", fromClick = false) {
    if (activeMsg) activeMsg.msg.classList.remove("is-active");
    activeMsg = m;
    m.msg.classList.add("is-active");
    evidenceFor.textContent = `For: “${m.question}”`;
    evidenceFor.title = m.question;
    let items;
    if (!m.answerable) items = [hint("The book does not cover this question, so there is nothing to show.")];
    else if (m.evidence === null) items = [hint("Tables and figures are not kept for earlier sessions. Ask again to see them.")];
    else if (!m.evidence.length) items = [hint("This answer comes from the text of the book; no table or figure was needed.")];
    else items = m.evidence.map(renderEvidence);
    evidenceBox.replaceChildren(...items);

    const target = focusLabel ? [...evidenceBox.children].find((n) => n.dataset.label === focusLabel) : null;
    if (fromClick) (target || evidencePanel).scrollIntoView({ block: "nearest", behavior: media("(prefers-reduced-motion: reduce)") ? "auto" : "smooth" });
    if (target) {
      target.classList.remove("flash");
      void target.offsetWidth; // restart the highlight animation
      target.classList.add("flash");
    }
  }

  function resetEvidence() {
    activeMsg = null;
    evidenceFor.textContent = "";
    evidenceFor.removeAttribute("title");
    evidenceBox.replaceChildren(evidenceHint);
  }

  // ---- chat messages
  function addUserMessage(text) {
    emptyState.hidden = true;
    log.append(el("article", { class: "msg msg-user" },
      el("p", { class: "bubble" }, el("span", { class: "sr-only", text: "You: " }), text)));
    scrollLog();
  }

  function addBotMessage(question) {
    const m = { question, text: "", evidence: null, answerable: true };
    m.stage = el("span", { text: "Sending" });
    m.status = el("p", { class: "status" }, el("span", { class: "dots", "aria-hidden": "true" }, el("span"), el("span"), el("span")), m.stage);
    m.body = el("div", { class: "answer" });
    m.looking = el("div", { class: "looking", hidden: true });
    m.foot = el("div", { class: "foot" });
    m.msg = el("article", { class: "msg msg-bot" },
      el("div", { class: "bubble" }, el("span", { class: "sr-only", text: "Chatbot: " }), m.body, m.status, m.looking, m.foot));
    log.append(m.msg);
    scrollLog();
    return m;
  }

  /** Answer text; the calculator's "Working ..." block goes into its own monospace box. */
  function renderAnswer(m, text) {
    m.text = text;
    const cut = text.indexOf("\n\nWorking");
    m.body.replaceChildren(el("div", { class: "answer-text", text: (cut >= 0 ? text.slice(0, cut) : text).trim() }));
    if (cut >= 0) m.body.append(el("pre", { class: "working", text: text.slice(cut + 2).trimEnd() }));
    scrollLog();
  }

  function showLooking(m, passages) {
    const names = [...new Set(passages.map((p) => `p.${p.page} ${p.label || p.section}`))];
    if (!names.length) return;
    m.looking.replaceChildren(el("span", { text: "Looking at:" }),
      el("ul", { class: "chips" }, ...names.map((t) => el("li", {}, el("span", { class: "chip chip-faint", text: t })))));
    m.looking.hidden = false;
    scrollLog();
  }

  function metaLine(data) {
    const t = data.timings_ms || {};
    const u = data.usage || {};
    const tokens = Number(u.input_tokens || 0) + Number(u.output_tokens || 0);
    const parts = [
      t.retrieval != null && `retrieval ${fmtMs(t.retrieval)}`,
      t.llm > 0 ? `LLM ${fmtMs(t.llm)}` : "no LLM call",
      Array.isArray(data.images_read) && data.images_read.length > 0 &&
        `looked at the picture of ${data.images_read.map(String).join(", ")}`,
      tokens > 0 && `${fmtInt(tokens)} tokens`,
      u.cost_usd != null && fmtCost(u.cost_usd),
    ];
    const title = [u.model && `model ${u.model}`, t.total != null && `total ${fmtMs(t.total)}`].filter(Boolean).join(" · ");
    return el("p", { class: "meta", title: title || null, text: parts.filter(Boolean).join(" · ") });
  }

  /** live: answered in this page session (has evidence and timings); otherwise restored from history. */
  function finishAnswer(m, data, live = true) {
    m.status.remove();
    m.looking.remove();
    renderAnswer(m, data.answer || "");
    m.answerable = data.answerable !== false;
    m.evidence = live ? data.evidence || [] : null;
    const chip = (s) => el("li", {}, el("button", {
      type: "button",
      class: `chip chip-${safeType(s.type)}`,
      title: "Show the evidence for this answer",
      onclick: () => showEvidence(m, s.label, true),
    }, sourceText(s)));
    m.foot.replaceChildren(m.answerable
      ? el("ul", { class: "chips", "aria-label": "Sources" }, ...(data.sources || []).map(chip))
      : el("span", { class: "badge", text: "Not in the book" }));
    if (live) {
      m.foot.append(metaLine(data));
      showEvidence(m);
      if (media("(min-width: 900px)")) $(".side").scrollTop = 0;
    }
  }

  function showFailure(m, text) {
    m.status.remove();
    m.looking.remove();
    m.msg.classList.add("msg-error");
    m.body.replaceChildren(el("p", { class: "error-text", text }));
    scrollLog();
  }

  // ---- streaming: SSE over a POST, so fetch() + a stream reader instead of EventSource
  function parseBlock(block) {
    let event = "message";
    const data = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
    }
    if (!data.length) return null;
    try { return { event, data: JSON.parse(data.join("\n")) }; } catch { return null; }
  }

  async function* readEvents(stream) {
    const reader = stream.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    try {
      for (;;) {
        const { value, done } = await reader.read();
        buf += decoder.decode(value, { stream: !done }).replace(/\r/g, "");
        for (let i; (i = buf.indexOf("\n\n")) >= 0; ) {
          const ev = parseBlock(buf.slice(0, i));
          buf = buf.slice(i + 2);
          if (ev) yield ev;
        }
        if (done) break;
      }
      const last = parseBlock(buf);
      if (last) yield last;
    } finally {
      reader.cancel().catch(() => {});
    }
  }

  /** Non-200 replies carry {"detail": "..."} (422 bad question, 503 not ready). */
  async function errorDetail(res) {
    const detail = (await res.json().catch(() => null))?.detail;
    if (!detail) return `The server replied with an error (HTTP ${res.status}).`;
    return typeof detail === "string" ? detail : JSON.stringify(detail);
  }

  function setBusy(value) {
    busy = value;
    input.disabled = value;
    sendBtn.disabled = value;
    log.setAttribute("aria-busy", String(value));
    for (const b of document.querySelectorAll(".example")) b.disabled = value;
    if (!value && media("(pointer: fine)")) input.focus();
  }

  async function ask(rawQuestion) {
    const question = rawQuestion.trim();
    if (!question || busy) return;
    setBusy(true);
    addUserMessage(question);
    const m = addBotMessage(question);
    const ctrl = new AbortController();
    controller = ctrl;
    let finished = false;
    try {
      const res = await fetch("/ask/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({ question, session_id: sessionId }),
        signal: ctrl.signal,
      });
      if (!res.ok) throw new Error(await errorDetail(res));
      for await (const { event, data } of readEvents(res.body)) {
        if (event === "status") m.stage.textContent = data.stage || "Working";
        else if (event === "retrieved") showLooking(m, data.passages || []);
        else if (event === "answer") renderAnswer(m, m.text + (data.delta || ""));
        else if (event === "done") { finishAnswer(m, data); finished = true; }
        else if (event === "error") throw new Error(data.detail || "The chatbot could not answer.");
      }
      if (!finished) throw new Error("The connection closed before the answer was complete.");
    } catch (err) {
      showFailure(m, err.name === "AbortError" ? "Stopped." : err.message || "Something went wrong.");
      if (err.name !== "AbortError") checkHealth();
    } finally {
      if (controller === ctrl) {
        controller = null;
        setBusy(false);
      }
      refreshMetrics();
    }
  }

  /** Re-show the turns the server remembers for this session, so the screen matches the chat context. */
  async function restoreHistory() {
    try {
      const res = await fetch(`/history/${encodeURIComponent(sessionId)}`, { cache: "no-store" });
      if (!res.ok) return;
      const { turns = [] } = await res.json();
      if (busy || log.querySelector(".msg")) return;
      for (const t of turns) {
        addUserMessage(t.question);
        const sources = t.sources || [];
        finishAnswer(addBotMessage(t.question), { answer: t.answer, sources, answerable: sources.length > 0 }, false);
      }
    } catch { /* history is a nicety */ }
  }

  async function newChat() {
    if (controller) controller.abort();
    controller = null;
    setBusy(false);
    const old = sessionId;
    sessionId = newSessionId();
    saveSession(sessionId);
    log.replaceChildren(emptyState);
    emptyState.hidden = false;
    resetEvidence();
    input.value = "";
    autoGrow();
    input.focus();
    try { await fetch(`/history/${encodeURIComponent(old)}`, { method: "DELETE" }); } catch { /* abandoned anyway */ }
  }

  function autoGrow() {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight + 2, 160)}px`;
  }

  function sendFromInput() {
    const q = input.value.trim();
    if (!q || busy) return;
    input.value = "";
    autoGrow();
    ask(q);
  }

  // ---- wiring
  form.addEventListener("submit", (e) => { e.preventDefault(); sendFromInput(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendFromInput(); }
  });
  input.addEventListener("input", autoGrow);

  for (const b of document.querySelectorAll(".example")) b.addEventListener("click", () => ask(b.textContent));
  $("#new-chat").addEventListener("click", newChat);

  checkHealth();
  refreshMetrics();
  restoreHistory();
  setInterval(checkHealth, 30000);
})();
