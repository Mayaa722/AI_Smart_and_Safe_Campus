"use strict";
/* SmartCampus study companion: talks to web/server.py. Model work runs as server jobs that we poll. */

const $ = (s, el = document) => el.querySelector(s);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const store = {
  get(k, d) { try { const v = localStorage.getItem("sc." + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("sc." + k, JSON.stringify(v)); } catch { /* private mode */ } },
};
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const icon = (id, cls = "") => `<svg class="ic ${cls}"><use href="#i-${id}"/></svg>`;
const MODE_LABELS = { direct: "Direct answer", hint: "Hint", socratic: "Socratic questions", practice: "Practice" };
const VERSION_HELP = { A: "A · direct rules", B: "B · evidence first (quotes, outline)" };
const prettyName = n => { const s = String(n || "").replace(/\.(pdf|pptx|docx)$/i, ""); return s.charAt(0).toUpperCase() + s.slice(1); };
const fmtDate = iso => { try { return new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); } catch { return ""; } };

const S = {
  lectures: [], models: [], generator: "", modes: ["direct", "hint", "socratic", "practice"],
  lectureId: null, info: null, version: store.get("version", "A"), verify: store.get("verify", false),
  mode: "direct", tab: "ask", view: "companion",
  chat: { session: null, turns: [] },
  summary: { state: "idle" },
  quiz: { phase: "setup" },
  slide: 1, pageCache: {}, modalPage: null, upload: null,
};

// ---------------- server ----------------
async function api(path, opts = {}) {
  let r;
  try { r = await fetch(path, opts); } catch { setOnline(false); throw new Error("The SmartCampus server is not reachable. Is it still running?"); }
  setOnline(true);
  let data = {};
  try { data = await r.json(); } catch { /* empty */ }
  if (!r.ok) throw new Error(data.error || `Request failed (${r.status}).`);
  return data;
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
async function runJob(started, onProgress) {
  const { job_id } = await started;
  for (;;) {
    await sleep(900);
    const job = await api("/api/jobs/" + job_id);
    if (onProgress) onProgress(job.progress || []);
    if (job.state === "done") return job.result;
    if (job.state === "error") throw new Error(job.error);
  }
}
function setOnline(ok) {
  const el = $("#server-status");
  el.textContent = ok ? "Connected" : "Server offline";
  el.classList.toggle("off", !ok);
}

// ---------------- rendering helpers ----------------
function md(text) {
  const math = [];
  let t = String(text || "");
  t = t.replace(/\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]/g, (m, a, b) => { math.push([a || b, true]); return `@@M${math.length - 1}@@`; });
  t = t.replace(/\\\(([\s\S]+?)\\\)|(?<![\\$\w])\$([^\s$](?:[^$\n]*?[^\s$])?)\$(?!\d)/g, (m, a, b) => { math.push([a || b, false]); return `@@M${math.length - 1}@@`; });
  let html;
  if (window.marked && window.DOMPurify) html = DOMPurify.sanitize(marked.parse(t, { breaks: true }));
  else html = "<p>" + esc(t).replace(/\n{2,}/g, "</p><p>").replace(/\n/g, "<br>") + "</p>";
  html = html.replace(/@@M(\d+)@@/g, (m, i) => {
    const [tex, display] = math[+i];
    if (window.katex) { try { return katex.renderToString(tex, { displayMode: display, throwOnError: false }); } catch { /* fall through */ } }
    return esc(display ? `$$${tex}$$` : `$${tex}$`);
  });
  return html.replace(/⟦([\d,\s]+)⟧/g, (m, pages) => pages.split(",").map(n => n.trim()).filter(Boolean)
    .map(n => `<button type="button" class="cite" data-action="slide" data-page="${n}">p. ${n}</button>`).join(""));
}
const sourceChips = list => (list || []).length
  ? `<div class="sources"><span>Sources</span>${list.map(s => `<button type="button" class="chip" data-action="slide" data-page="${s.page}" title="${esc(s.title)}">${icon("file")}[Slide ${s.page}]</button>`).join("")}</div>`
  : `<div class="sources"></div>`;
function groundedLabel(status) {
  if (status === "verified") return `<span class="grounded verified">${icon("check")}Checked against your slides</span>`;
  if (status === "unconfirmed") return `<span class="grounded unconfirmed">${icon("alert")}Part could not be confirmed. Check the slides.</span>`;
  return `<span class="grounded unchecked">${icon("book")}Based on your slides</span>`;
}
const thinking = (text, started) => `<div class="thinking"><div class="spinner"></div><span data-started="${started}" data-text="${esc(text)}">${esc(text)}</span></div>`;
setInterval(() => document.querySelectorAll("[data-started]").forEach(el => {
  const s = Math.round((Date.now() - +el.dataset.started) / 1000);
  el.textContent = el.dataset.text + (s >= 2 ? ` · ${s}s` : "");
}), 1000);
function toast(msg) {
  const el = document.createElement("div");
  el.className = "toast"; el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

// ---------------- lecture + layout ----------------
async function loadLectures(selectId) {
  const data = await api("/api/lectures");
  S.lectures = data.lectures; S.models = data.models; S.generator = data.generator; S.modes = data.modes;
  $("#lecture-count").textContent = `${S.lectures.length} lecture${S.lectures.length === 1 ? "" : "s"} in your library`;
  $("#model-line").textContent = `Answers written by ${S.generator}. Checks use a different model family.`;
  const want = selectId || store.get("lecture", null);
  const id = S.lectures.some(l => l.id === want) ? want : S.lectures[0]?.id;
  renderLibrary();
  if (id) await selectLecture(id); else renderAll();
}

async function selectLecture(id) {
  S.lectureId = id; store.set("lecture", id);
  S.chat = { session: null, turns: [] }; S.summary = { state: "idle" }; S.quiz = { phase: "setup" };
  S.slide = 1; S.pageCache = {};
  await refreshInfo();
}

async function refreshInfo() {
  if (!S.lectureId) return;
  try {
    S.info = await api(`/api/lectures/${S.lectureId}?version=${S.version}`);
  } catch (e) { toast(e.message); return; }
  if (S.summary.state !== "loading") S.summary = S.info.saved_summary ? { state: "done", data: S.info.saved_summary } : { state: "idle" };
  renderAll();
}

function renderAll() {
  renderCourse(); renderSideLecture(); renderOutline(); renderModes(); renderThread();
  renderSummary(); renderQuiz(); renderSlides(); renderSettings(); renderUpload(); renderLibrary();
}

function renderCourse() {
  const i = S.info;
  if (!i) { $("#course-card").innerHTML = `<div class="muted">No lecture yet. Add one on the right.</div>`; return; }
  const content = i.pages.filter(p => !["title", "agenda", "references", "closing"].includes(p.type)).length;
  $("#course-card").innerHTML = `
    <div class="course-top">
      <div class="course-icon">${icon("cap")}</div>
      <div style="min-width:0">
        <div class="eyebrow">Your lecture · ${i.page_count} slides</div>
        <div class="course-title">${esc(prettyName(i.name))}</div>
      </div>
      <div class="course-switch">
        <select id="lecture-select" aria-label="Switch lecture">
          ${S.lectures.map(l => `<option value="${l.id}" ${l.id === S.lectureId ? "selected" : ""}>${esc(prettyName(l.name))}</option>`).join("")}
        </select>${icon("down")}
      </div>
    </div>
    <div class="course-meta">
      <span>${i.sections.length} sections · ${content} content slides</span>
      <button class="link" data-action="tab" data-tab="slides">Course materials ${icon("ext")}</button>
    </div>
    ${(i.warnings || []).map(w => `<div class="warn-line">${icon("alert")} ${esc(w)}</div>`).join("")}`;
}

function renderSideLecture() {
  const i = S.info;
  $("#side-lecture").innerHTML = i ? `
    <div class="eyebrow">Studying now</div>
    <div class="side-title">${esc(prettyName(i.name))}</div>
    <div class="side-meta">${i.page_count} slides · ${i.sections.length} sections</div>
    <button class="side-link" data-action="tab" data-tab="slides">View slides ${icon("ext")}</button>` : "";
}

function renderOutline() {
  const i = S.info;
  // slide titles that are only a formula ("( ) ( )", "= cosh x+sinh x") are not useful as outline entries
  const MATH_WORDS = /^(sin|cos|tan|cot|sec|csc|sinh|cosh|tanh|coth|sech|csch|log|exp|lim|max|min)$/i;
  const wordy = s => (s.match(/[A-Za-z]{3,}/g) || []).filter(w => !MATH_WORDS.test(w)).length >= 1;
  const sections = i ? i.sections.filter(wordy) : [];
  if (!sections.length) { $("#outline").innerHTML = `<div class="muted small" style="padding:0 8px">No sections found.</div>`; return; }
  $("#outline").innerHTML = sections.map((sec, n) => {
    const first = i.pages.find(p => p.section === sec);
    return `<button data-action="ask-section" data-section="${esc(sec)}"><span class="n">${first ? first.page : n + 1}</span><span>${esc(sec)}</span></button>`;
  }).join("");
}

function renderSettings() {
  document.querySelectorAll("#version-seg button").forEach(b => b.classList.toggle("active", b.dataset.v === S.version));
  $("#version-help").textContent = VERSION_HELP[S.version];
  $("#verify-switch").setAttribute("aria-checked", String(S.verify));
}

function setTab(tab) {
  S.tab = tab;
  document.querySelectorAll(".tab").forEach(t => t.classList.toggle("active", t.dataset.tab === tab));
  ["ask", "summary", "quiz", "slides"].forEach(p => $("#panel-" + p).classList.toggle("hidden", p !== tab));
  if (tab === "slides") renderSlides();
  if (S.view !== "companion") setView("companion");
}
function setView(view) {
  S.view = view;
  document.querySelectorAll(".nav-item").forEach(n => n.classList.toggle("active", n.dataset.view === view));
  $("#view-companion").classList.toggle("hidden", view !== "companion");
  $("#view-library").classList.toggle("hidden", view !== "library");
  $("#crumb").textContent = view === "library" ? "Study library" : "Study companion";
  $("#sidebar").classList.remove("open");
  window.scrollTo({ top: 0 });
}

// ---------------- Ask AI ----------------
function renderModes() {
  $("#modes").innerHTML = S.modes.map(m => `<button type="button" class="mode ${m === S.mode ? "active" : ""}" data-action="mode" data-mode="${m}">${MODE_LABELS[m] || m}</button>`).join("");
}

function turnHTML(t) {
  const head = `<div class="turn-q"><span>${esc(t.message)}</span><span class="mode-tag">${MODE_LABELS[t.mode] || ""}</span></div>`;
  if (t.pending) return `<div class="turn">${head}${thinking("Finding the relevant slides and writing an answer", t.started)}</div>`;
  if (t.error) return `<div class="turn error">${head}<div class="turn-a">${esc(t.error)}</div></div>`;
  return `<div class="turn">${head}
    <div class="turn-a md">${md(t.answer)}</div>
    ${t.follow_up ? `<div class="next-ask">Next you could ask:<button type="button" data-action="suggest" data-text="${esc(t.follow_up)}">${esc(t.follow_up)}</button></div>` : ""}
    <div class="turn-foot">${sourceChips(t.sources)}${groundedLabel(t.status)}</div></div>`;
}

function renderThread() {
  const el = $("#thread");
  if (!S.chat.turns.length) {
    const secs = S.info ? S.info.sections.filter(s => !/intro|agenda|outline|reference|thank/i.test(s)) : [];
    const ideas = ["What are the main ideas of this lecture?"];
    if (secs[0]) ideas.push(`Explain "${secs[0]}" in simple words`);
    if (secs[1]) ideas.push(`Give me a practice question on "${secs[1]}"`);
    el.innerHTML = `<div class="empty"><div class="empty-title">Ask anything about this lecture</div>
      <div>Answers come only from the slides, with the slide numbers so you can check them.</div>
      <div class="suggestions">${ideas.map(q => `<button type="button" data-action="suggest" data-text="${esc(q)}">${esc(q)}</button>`).join("")}</div></div>`;
    return;
  }
  el.innerHTML = `<div class="thread-tools"><button class="link" data-action="new-chat">${icon("refresh")} New conversation</button></div>`
    + S.chat.turns.map(turnHTML).join("");
}

async function sendQuestion(ctx, message, mode, rerender) {
  const turn = { message, mode, pending: true, started: Date.now() };
  ctx.turns.push(turn); rerender();
  try {
    const res = await runJob(post("/api/ask", { lecture: S.lectureId, session_id: ctx.session, message, mode, version: S.version, verify: S.verify }));
    ctx.session = res.session_id;
    Object.assign(turn, res.turn, { pending: false });
  } catch (e) {
    Object.assign(turn, { pending: false, error: e.message });
  }
  rerender();
}

function autosize(ta) { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 180) + "px"; }

// ---------------- Summary ----------------
function renderSummary() {
  const el = $("#panel-summary"), s = S.summary;
  if (!S.info) { el.innerHTML = ""; return; }
  if (s.state === "loading") {
    el.innerHTML = `<div class="empty"><div class="empty-title">Writing your summary</div>${thinking(`Reading all ${S.info.page_count} slides and summarizing them`, s.started)}
      <div class="small" style="margin-top:8px">This usually takes under a minute.</div></div>`;
    el.querySelector(".thinking").style.justifyContent = "center";
    return;
  }
  const button = label => `<button class="btn ${s.state === "done" ? "btn-outline" : "btn-primary"}" data-action="summarize">${icon("sparkles")}${label}</button>`;
  if (s.state !== "done") {
    el.innerHTML = `<div class="empty"><div class="empty-title">One-page summary of the whole lecture</div>
      <div>Key ideas in the order they are taught, each with the slide it comes from.</div>
      ${s.state === "error" ? `<div class="note" style="text-align:left">${icon("alert")}<span>${esc(s.error)}</span></div>` : ""}
      <div class="row" style="justify-content:center;margin-top:18px">${button("Create summary")}</div></div>`;
    return;
  }
  const d = s.data;
  el.innerHTML = `<div class="summary-head">
      <div><h3>${icon("file", "accent")}Lecture summary</h3><div class="muted small">${d.created ? "Created " + esc(fmtDate(d.created)) + " · " : ""}prompt ${esc(d.version || S.version)}</div></div>
      <div class="row">${button("Write a new summary")}<button class="btn btn-outline" data-action="download-summary">${icon("download")}Download</button></div>
    </div>
    <div class="summary-body md">${md(d.body)}</div>
    ${(d.uncertainties || []).map(u => `<div class="note info">${icon("info")}<span>${esc(u)}</span></div>`).join("")}
    <div class="turn-foot">${sourceChips(d.sources)}${groundedLabel(d.status)}</div>`;
}

async function makeSummary() {
  S.summary = { state: "loading", started: Date.now() }; renderSummary();
  const lecture = S.lectureId;
  try {
    const data = await runJob(post("/api/summary", { lecture, version: S.version, verify: S.verify }));
    if (lecture !== S.lectureId) return;
    S.summary = data.error ? { state: "error", error: data.error } : { state: "done", data };
  } catch (e) {
    if (lecture !== S.lectureId) return;
    S.summary = { state: "error", error: e.message };
  }
  renderSummary();
}

// ---------------- Quiz ----------------
function renderQuiz() {
  const el = $("#panel-quiz"), q = S.quiz, i = S.info;
  if (!i) { el.innerHTML = ""; return; }
  if (q.phase === "loading") {
    el.innerHTML = `<div class="empty"><div class="empty-title">Preparing your quiz</div>${thinking(q.progress || "Writing questions from the slides", q.started)}
      <div class="small" style="margin-top:8px">${q.source === "saved" ? "" : "Each question is written from specific slides. This can take a minute or two."}</div></div>`;
    el.querySelector(".thinking").style.justifyContent = "center";
    return;
  }
  if (q.phase === "taking") return renderQuizTaking(el);
  if (q.phase === "results") return renderQuizResults(el);
  const ready = i.saved_quiz;
  el.innerHTML = `
    <div class="quiz-intro">
      <div><h3>${icon("quiz", "accent")}Self-practice quiz</h3>
      <p class="muted" style="margin:6px 0 0">Build confidence in ${esc(prettyName(i.name))}. Every question comes from the slides, and the explanation shows which slide.</p></div>
      <span class="badge-green">${icon("lock")}Only you see results</span>
    </div>
    ${q.error ? `<div class="note">${icon("alert")}<span>${esc(q.error)}</span></div>` : ""}
    <div class="quiz-form">
      <div class="field"><label for="quiz-n">Questions</label><input id="quiz-n" type="number" min="3" max="30" value="${q.n || 5}"></div>
      <div class="field"><label for="quiz-topic">Topic (optional)</label><input id="quiz-topic" type="text" placeholder="Leave empty to cover the whole lecture" value="${esc(q.topic || "")}"></div>
    </div>
    <div class="row"><button class="btn btn-primary" data-action="quiz-new">Start practice ${icon("arrow-right")}</button>
      <span class="muted small">${i.bank.ready ? `${i.bank.served} checked questions ready: instant.` : "A new quiz is written for you (about a minute or two)."}</span></div>
    ${ready ? `<div class="ready-card"><div><div class="t">Ready-made quiz · ${ready.questions} questions</div>
      <div class="s">Written ${esc(fmtDate(ready.created))}${ready.topic ? " on “" + esc(ready.topic) + "”" : ""} · starts instantly</div></div>
      <button class="btn btn-amber" data-action="quiz-saved">Start now ${icon("arrow-right")}</button></div>` : ""}`;
}

function renderQuizTaking(el) {
  const q = S.quiz, total = q.data.questions.length, done = q.answers.filter(a => a !== null).length;
  el.innerHTML = `
    <div class="summary-head" style="margin-bottom:4px"><h3>${icon("quiz", "accent")}Quiz${q.data.topic ? ": " + esc(q.data.topic) : ""}</h3>
      <button class="link" data-action="quiz-cancel">Leave quiz</button></div>
    <div class="muted small">${done} of ${total} answered${q.data.withheld ? ` · ${q.data.withheld} question(s) did not pass the checks and were left out` : ""}</div>
    <div class="progress-bar"><span style="width:${(100 * done / total).toFixed(0)}%"></span></div>
    ${q.data.questions.map((item, k) => `<div class="q-card"><div class="q-stem"><span class="q-num">${item.number}.</span><span class="md">${md(item.stem)}</span></div>
      <div class="opts">${item.options.map((o, j) => `<button type="button" class="opt ${q.answers[k] === j ? "picked" : ""}" data-action="pick" data-q="${k}" data-o="${j}">
        <span class="letter">${"ABCD"[j]}</span><span class="md">${md(o)}</span></button>`).join("")}</div></div>`).join("")}
    <div class="quiz-submit"><span class="muted small">${done === total ? "All answered." : `${total - done} left`}</span>
      <button class="btn btn-primary" data-action="quiz-submit" ${done === total ? "" : "disabled"}>Submit quiz ${icon("check")}</button></div>`;
}

function renderQuizResults(el) {
  const q = S.quiz, r = q.result, pct = Math.round(100 * r.score / r.total);
  const color = pct >= 70 ? "var(--green)" : pct >= 40 ? "var(--amber)" : "var(--red)";
  el.innerHTML = `
    <div class="score"><div class="ring" style="background:conic-gradient(${color} ${pct}%, var(--blue-50) 0)"><div>${pct}%</div></div>
      <div class="score-text"><div class="big">You got ${r.score} of ${r.total} right</div>
      <div class="muted small">${pct >= 70 ? "Nice work. Review the ones you missed below." : "Open the questions you missed: each one shows the slide to revisit."}</div>
      <div class="row" style="margin-top:10px"><button class="btn btn-primary" data-action="quiz-again">New quiz</button>
      <button class="btn btn-outline" data-action="quiz-retake">${icon("refresh")}Retake these questions</button></div></div></div>
    ${r.items.map(item => resultHTML(item)).join("")}`;
}

function resultHTML(item) {
  const q = S.quiz, open = q.open[item.number], fu = q.followups[item.number];
  const detail = !open ? "" : `<div class="result-detail">
    <div class="opts">${item.options.map((o, j) => `<div class="opt static ${j === item.answer_index ? "right" : j === item.chosen ? "wrong" : ""}">
      <span class="letter">${"ABCD"[j]}</span><span class="md">${md(o)}</span></div>`).join("")}</div>
    ${item.why_wrong ? `<div class="why md"><b>Why your choice is wrong:</b> ${md(item.why_wrong)}</div>` : ""}
    <div class="why md"><b>Explanation:</b> ${md(item.explanation)}</div>
    <div class="turn-foot">${sourceChips(item.sources)}
      ${fu ? "" : `<button class="link" data-action="quiz-followup" data-number="${item.number}">${icon("chat")}Ask about this question</button>`}</div>
    ${fu ? `<div class="followup"><div class="thread">${fu.turns.map(turnHTML).join("")}</div>
      ${fu.session ? `<form class="composer" data-followup="${item.number}"><div class="input-row">
        <textarea rows="1" placeholder="Ask why, or ask for another example…"></textarea>
        <button class="send" type="submit" aria-label="Send">${icon("arrow-up")}</button></div></form>` : thinking("Opening a chat about this question", Date.now())}</div>` : ""}
  </div>`;
  return `<div class="q-card"><button class="result-head" data-action="quiz-open" data-number="${item.number}">
      <span class="row" style="flex-wrap:nowrap;align-items:flex-start">${icon(item.correct ? "check" : "x", item.correct ? "st-ok" : "st-bad")}
      <span><b>${item.number}.</b> ${esc(item.stem.length > 140 ? item.stem.slice(0, 140) + "…" : item.stem)}</span></span>
      <span class="row" style="flex-wrap:nowrap">${item.bloom ? `<span class="bloom">${esc(item.bloom)}</span>` : ""}${icon(open ? "down" : "right")}</span></button>${detail}</div>`;
}

async function startQuiz(source) {
  const n = Math.max(3, Math.min(30, parseInt($("#quiz-n")?.value || "5", 10) || 5));
  const topic = ($("#quiz-topic")?.value || "").trim();
  S.quiz = { phase: "loading", started: Date.now(), source, n, topic };
  renderQuiz();
  const lecture = S.lectureId;
  try {
    const data = await runJob(post("/api/quiz", { lecture, n, topic, source, version: S.version, verify: S.verify }),
      p => { if (p.length && S.quiz.phase === "loading") { S.quiz.progress = p[p.length - 1]; } });
    if (lecture !== S.lectureId) return;
    if (!data.questions.length) throw new Error("No question passed the checks. Try again or choose another topic.");
    S.quiz = { phase: "taking", data, answers: data.questions.map(() => null), n, topic, open: {}, followups: {} };
  } catch (e) {
    if (lecture !== S.lectureId) return;
    S.quiz = { phase: "setup", error: e.message, n, topic };
  }
  renderQuiz();
}

async function submitQuiz() {
  const q = S.quiz;
  try {
    q.result = await post(`/api/quiz/${q.data.quiz_id}/grade`, { lecture: S.lectureId, answers: q.answers });
    q.phase = "results"; q.open = {}; q.followups = {};
    q.result.items.forEach(it => { if (!it.correct) q.open[it.number] = true; });
  } catch (e) { toast(e.message); }
  renderQuiz();
  $("#panel-quiz").scrollIntoView({ behavior: "smooth", block: "start" });
}

async function openFollowup(number) {
  const q = S.quiz, item = q.result.items.find(i => i.number === number);
  q.followups[number] = { session: null, turns: [] }; renderQuiz();
  try {
    const { session_id } = await post(`/api/quiz/${q.data.quiz_id}/followup`, { lecture: S.lectureId, number, chosen: item.chosen });
    q.followups[number].session = session_id;
  } catch (e) { delete q.followups[number]; toast(e.message); }
  renderQuiz();
  $(`form[data-followup="${number}"] textarea`)?.focus();
}

// ---------------- Slides ----------------
async function renderSlides() {
  const el = $("#panel-slides"), i = S.info;
  if (!i) { el.innerHTML = ""; return; }
  if (el.dataset.lecture !== S.lectureId) {
    el.dataset.lecture = S.lectureId;
    let sec = null;
    el.innerHTML = `<div class="slides"><div class="slide-list">${i.pages.map(p => {
      const head = p.section && p.section !== sec ? `<div class="slide-sec">${esc(sec = p.section)}</div>` : "";
      return head + `<button class="slide-item" data-action="goto-slide" data-page="${p.page}"><span>${p.page}</span><span>${esc(p.title || "Untitled slide")}</span></button>`;
    }).join("")}</div><div class="slide-view" id="slide-view"></div></div>`;
  }
  el.querySelectorAll(".slide-item").forEach(b => b.classList.toggle("active", +b.dataset.page === S.slide));
  el.querySelector(".slide-item.active")?.scrollIntoView({ block: "nearest" });
  const view = $("#slide-view"), n = S.slide;
  view.innerHTML = slideMarkup(n, null);
  const d = await pageDetail(n);
  if (S.slide === n && d) view.innerHTML = slideMarkup(n, d);
}

async function pageDetail(n) {
  const key = S.lectureId + ":" + n;
  if (!S.pageCache[key]) { try { S.pageCache[key] = await api(`/api/lectures/${S.lectureId}/pages/${n}`); } catch (e) { toast(e.message); return null; } }
  return S.pageCache[key];
}

function slideMarkup(n, d) {
  const p = S.info.pages[n - 1];
  return `<div class="slide-nav"><button class="icon-btn" data-action="slide-step" data-step="-1" ${n <= 1 ? "disabled" : ""} aria-label="Previous">${icon("left")}</button>
      <div style="text-align:center;min-width:0"><div class="eyebrow">Slide ${n} of ${S.info.page_count}${p.section ? " · " + esc(p.section) : ""}</div><div style="font-weight:600">${esc(p.title || "")}</div></div>
      <button class="icon-btn" data-action="slide-step" data-step="1" ${n >= S.info.page_count ? "disabled" : ""} aria-label="Next">${icon("right")}</button></div>
    ${p.has_image ? `<img src="/api/lectures/${S.lectureId}/pages/${n}/image" alt="Slide ${n}">` : ""}
    ${!d ? "" : `${d.text ? `<div class="slide-text" style="margin-top:12px">${esc(d.text)}</div>` : ""}
      ${(d.tables || []).map(t => `<div class="md">${md(t)}</div>`).join("")}
      ${d.description ? `<details class="ai-desc"><summary>AI description of the slide</summary><div class="md" style="margin-top:8px">${md(d.description)}</div></details>` : ""}`}`;
}

function openSlide(page) {
  if (!S.info) return;
  S.modalPage = Math.max(1, Math.min(S.info.page_count, page));
  const p = S.info.pages[S.modalPage - 1];
  $("#modal-eyebrow").textContent = `Slide ${S.modalPage} of ${S.info.page_count}${p.section ? " · " + p.section : ""}`;
  $("#modal-title").textContent = p.title || prettyName(S.info.name);
  $("#modal-body").innerHTML = p.has_image ? `<img src="/api/lectures/${S.lectureId}/pages/${S.modalPage}/image" alt="Slide ${S.modalPage}">` : `<div class="muted">Loading…</div>`;
  if (!p.has_image) pageDetail(S.modalPage).then(d => { if (d) $("#modal-body").innerHTML = `<div class="slide-text">${esc(d.text || "(no text on this slide)")}</div>`; });
  $("#modal").classList.remove("hidden");
}
const closeModal = () => { $("#modal").classList.add("hidden"); S.modalPage = null; };

// ---------------- Upload + library ----------------
function renderUpload() {
  const u = S.upload, el = $("#upload-box");
  if (u && u.state === "running") {
    el.innerHTML = `<div style="font-weight:600;font-size:14px;overflow-wrap:anywhere">${esc(u.name)}</div>${thinking(u.progress.at(-1) || "Uploading", u.started)}
      <div class="upload-log">${u.progress.slice(0, -1).slice(-5).map(p => `<div>✓ ${esc(p)}</div>`).join("")}</div>`;
    return;
  }
  el.innerHTML = `<label class="drop" id="drop"><input type="file" id="file" accept=".pdf,.pptx,.docx" hidden>
      ${icon("upload", "teal")}<div><strong>Choose a file</strong> or drop it here</div><div class="small muted">PDF, PPTX or DOCX · up to 200 slides</div></label>
    ${u && u.state === "error" ? `<div class="note">${icon("alert")}<span>${esc(u.error)}</span></div>` : ""}
    <div class="small" style="color:#33685f;margin-top:10px">The first time, each slide is read and described once (a few minutes). After that the lecture opens instantly.</div>`;
}

async function uploadFile(file) {
  if (!file) return;
  if (!/\.(pdf|pptx|docx)$/i.test(file.name)) { toast("Please choose a PDF, PPTX or DOCX file."); return; }
  if (S.upload?.state === "running") { toast("A lecture is already being prepared."); return; }
  S.upload = { state: "running", name: file.name, progress: [], started: Date.now() }; renderUpload();
  try {
    const result = await runJob(api("/api/upload?name=" + encodeURIComponent(file.name), { method: "PUT", body: file }),
      p => { S.upload.progress = p; renderUpload(); });
    S.upload = null;
    await loadLectures(result.id);
    setTab("ask");
    toast(`${prettyName(result.name)} is ready.`);
  } catch (e) {
    S.upload = { state: "error", error: e.message };
  }
  renderUpload();
}

function renderLibrary() {
  $("#library").innerHTML = S.lectures.map(l => `<button class="lib-card ${l.id === S.lectureId ? "current" : ""}" data-action="open-lecture" data-id="${l.id}">
      <img loading="lazy" src="/api/lectures/${l.id}/pages/1/image" alt="" onerror="this.style.visibility='hidden'">
      <div class="lib-body"><div class="lib-name">${esc(prettyName(l.name))}</div><div class="muted small">${l.pages} slides${l.id === S.lectureId ? " · studying now" : ""}</div></div></button>`).join("")
    + `<button class="lib-card" data-action="add-lecture" style="justify-content:center;align-items:center;min-height:200px;background:var(--teal-50)">
      ${icon("upload", "teal")}<div style="font-weight:600;color:var(--teal)">Add a lecture</div></button>`;
}

// ---------------- events ----------------
document.addEventListener("click", async e => {
  const el = e.target.closest("[data-action]");
  if (!el) return;
  const a = el.dataset.action;
  if (a === "modal-bg") { if (e.target === el) closeModal(); return; }
  switch (a) {
    case "view": setView(el.dataset.view); break;
    case "menu": $("#sidebar").classList.toggle("open"); break;
    case "tab": setTab(el.dataset.tab); $(".companion").scrollIntoView({ behavior: "smooth", block: "start" }); break;
    case "mode": S.mode = el.dataset.mode; renderModes(); $("#question").focus(); break;
    case "suggest": setTab("ask"); $("#question").value = el.dataset.text; autosize($("#question")); $("#question").focus(); break;
    case "ask-section": setTab("ask"); $("#question").value = `Explain the section "${el.dataset.section}".`; autosize($("#question")); $("#question").focus(); break;
    case "new-chat": S.chat = { session: null, turns: [] }; renderThread(); break;
    case "slide": openSlide(+el.dataset.page); break;
    case "modal-close": closeModal(); break;
    case "modal-prev": openSlide(S.modalPage - 1); break;
    case "modal-next": openSlide(S.modalPage + 1); break;
    case "goto-slide": S.slide = +el.dataset.page; renderSlides(); break;
    case "slide-step": S.slide = Math.max(1, Math.min(S.info.page_count, S.slide + +el.dataset.step)); renderSlides(); break;
    case "summarize": makeSummary(); break;
    case "download-summary": {
      const blob = new Blob([`# ${prettyName(S.info.name)}: summary\n\n` + S.summary.data.raw], { type: "text/markdown" });
      const link = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: prettyName(S.info.name) + " summary.md" });
      link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 2000); break;
    }
    case "quiz-new": startQuiz("new"); break;
    case "quiz-saved": startQuiz("saved"); break;
    case "quiz-cancel": S.quiz = { phase: "setup", n: S.quiz.n, topic: S.quiz.topic }; renderQuiz(); break;
    case "pick": S.quiz.answers[+el.dataset.q] = +el.dataset.o; renderQuiz(); break;
    case "quiz-submit": submitQuiz(); break;
    case "quiz-again": S.quiz = { phase: "setup", n: S.quiz.n, topic: S.quiz.topic }; renderQuiz(); break;
    case "quiz-retake": Object.assign(S.quiz, { phase: "taking", answers: S.quiz.data.questions.map(() => null), result: null, followups: {} }); renderQuiz(); break;
    case "quiz-open": S.quiz.open[+el.dataset.number] = !S.quiz.open[+el.dataset.number]; renderQuiz(); break;
    case "quiz-followup": openFollowup(+el.dataset.number); break;
    case "version": if (S.version !== el.dataset.v) { S.version = el.dataset.v; store.set("version", S.version); renderSettings(); await refreshInfo(); } break;
    case "verify": S.verify = !S.verify; store.set("verify", S.verify); renderSettings(); break;
    case "open-lecture": if (el.dataset.id !== S.lectureId) await selectLecture(el.dataset.id); setView("companion"); break;
    case "add-lecture": setView("companion"); $("#file")?.click(); break;
  }
});

document.addEventListener("change", e => {
  if (e.target.id === "lecture-select") selectLecture(e.target.value);
  if (e.target.id === "file") uploadFile(e.target.files[0]);
  if (e.target.id === "quiz-n") S.quiz.n = +e.target.value;
  if (e.target.id === "quiz-topic") S.quiz.topic = e.target.value;
});

document.addEventListener("submit", e => {
  e.preventDefault();
  const form = e.target, ta = form.querySelector("textarea"), text = ta.value.trim();
  if (!text || !S.lectureId) return;
  ta.value = ""; autosize(ta);
  if (form.id === "composer") sendQuestion(S.chat, text, S.mode, renderThread);
  else if (form.dataset.followup) sendQuestion(S.quiz.followups[+form.dataset.followup], text, "direct", renderQuiz);
});

document.addEventListener("keydown", e => {
  if (e.target.tagName === "TEXTAREA" && e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.target.form?.requestSubmit(); return; }
  if (S.modalPage) {
    if (e.key === "Escape") closeModal();
    if (e.key === "ArrowLeft") openSlide(S.modalPage - 1);
    if (e.key === "ArrowRight") openSlide(S.modalPage + 1);
  }
});
document.addEventListener("input", e => { if (e.target.tagName === "TEXTAREA") autosize(e.target); });
["dragover", "dragleave", "drop"].forEach(type => document.addEventListener(type, e => {
  const drop = e.target.closest?.("#drop");
  if (!drop) return;
  e.preventDefault();
  drop.classList.toggle("over", type === "dragover");
  if (type === "drop") uploadFile(e.dataTransfer.files[0]);
}));

$("#today").textContent = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
renderSettings();
loadLectures().catch(e => { renderAll(); toast(e.message); });
