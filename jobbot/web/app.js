"use strict";
// jobbot dashboard. All data strings go through textContent (never innerHTML): company names,
// email subjects and summaries are untrusted.

const CSRF = document.querySelector('meta[name="csrf"]').content;
const $ = (s) => document.querySelector(s);
const state = { range: "all", track: "", mode: "", lang: "", selected: null, data: null, report: null };

function h(tag, attrs = {}, ...kids) {
  const ns = ["svg", "path", "rect", "g", "text", "tspan", "title"].includes(tag) ? "http://www.w3.org/2000/svg" : null;
  const el = ns ? document.createElementNS(ns, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "text") el.textContent = v;
    else if (k === "style") el.style.cssText = v; // CSSOM: allowed by our CSP (style attributes are not)
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false)
    el.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
  return el;
}
const clear = (el) => { while (el.firstChild) el.removeChild(el.firstChild); return el; };
const fmtDate = (s) => s ? new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—";
const pct = (v) => (v === null || v === undefined) ? "—" : `${v}%`;

async function api(path, body) {
  const opt = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": CSRF }, body: JSON.stringify(body),
  };
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), 3500);
}

// ───────────────────────── tooltip ─────────────────────────
const tip = $("#tooltip");
function showTip(ev, build) {
  clear(tip); build(tip); tip.hidden = false;
  const pad = 14, r = tip.getBoundingClientRect();
  let x = ev.clientX + pad, y = ev.clientY + pad;
  if (x + r.width > innerWidth - 8) x = ev.clientX - r.width - pad;
  if (y + r.height > innerHeight - 8) y = ev.clientY - r.height - pad;
  tip.style.left = `${x}px`; tip.style.top = `${y}px`;
}
const hideTip = () => (tip.hidden = true);

// ───────────────────────── Sankey ─────────────────────────
const KIND_ORDER = { interview: 0, assessment: 1, progress: 2, offer: 3, waiting: 4, rejected: 5, withdrawn: 6, ghosted: 7, applied: 0 };
const ICON = { offer: "✓ ", rejected: "✕ ", ghosted: "⧗ ", withdrawn: "↩ " };
function cls(n) {
  if (n.kind === "interview") { const r = Number(n.id.split(":").pop()) || 1; return `r${Math.min(r, 4)}`; }
  return n.kind;
}

function drawSankey(sk) {
  const box = clear($("#sankey"));
  if (!sk.nodes.length) {
    box.appendChild(h("div", { class: "empty", text: "No applications tracked yet. They appear here once you apply (via the bot or manually) or once your Gmail is connected." }));
    return;
  }
  const W = Math.max(640, box.clientWidth || 900), H = 380, nodeW = 14, padY = 22, left = 96, right = 150;
  const nodes = sk.nodes.map((n) => ({ ...n }));
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const nCols = Math.max(...nodes.map((n) => n.col)) + 1;
  const cols = [...Array(nCols)].map((_, c) => nodes.filter((n) => n.col === c)
    .sort((a, b) => (KIND_ORDER[a.kind] - KIND_ORDER[b.kind]) || a.id.localeCompare(b.id)));
  const ky = Math.min(...cols.map((c) => (H - padY * (c.length - 1)) / c.reduce((s, n) => s + n.value, 0)));
  const colX = (c) => left + c * ((W - left - right - nodeW) / Math.max(1, nCols - 1));
  cols.forEach((col, c) => {
    const tot = col.reduce((s, n) => s + Math.max(4, n.value * ky), 0) + padY * (col.length - 1);
    let y = (H - tot) / 2;
    for (const n of col) { n.x = colX(c); n.h = Math.max(4, n.value * ky); n.y = y; y += n.h + padY; n.out = 0; n.in = 0; }
  });
  const links = sk.links.map((l) => ({ ...l, s: byId[l.source], t: byId[l.target], w: Math.max(1.5, l.value * ky) }));
  // stack link ends in target/source order so bands don't cross needlessly
  for (const n of nodes) {
    links.filter((l) => l.s === n).sort((a, b) => a.t.y - b.t.y).forEach((l) => { l.sy = n.y + n.out + l.w / 2; n.out += l.w; });
    links.filter((l) => l.t === n).sort((a, b) => a.s.y - b.s.y).forEach((l) => { l.ty = n.y + n.in + l.w / 2; n.in += l.w; });
  }
  const svg = h("svg", { viewBox: `0 0 ${W} ${H + 10}`, preserveAspectRatio: "xMinYMin meet" });
  const lg = h("g"); svg.appendChild(lg);
  const appsById = Object.fromEntries((state.data.apps || []).map((a) => [a.id, a]));
  for (const l of links) {
    const x0 = l.s.x + nodeW, x1 = l.t.x, xm = (x0 + x1) / 2;
    const p = h("path", { class: `link s-${cls(l.t)}`, d: `M${x0},${l.sy} C${xm},${l.sy} ${xm},${l.ty} ${x1},${l.ty}`,
      "stroke-width": l.w, tabindex: "0", "aria-label": `${l.value} from ${l.s.label} to ${l.t.label}` });
    const tipFn = (ev) => showTip(ev, (t) => {
      t.append(h("strong", { text: `${l.value} application${l.value === 1 ? "" : "s"}` }),
        h("div", { class: "sec", text: `${l.pct}% of “${l.s.label}”` }),
        h("div", {}, h("span", { class: `key`, style: `background: var(--c-${cls(l.t)})` }), `${l.s.label} → ${l.t.label}`));
      const names = l.apps.slice(0, 8).map((id) => appsById[id]).filter(Boolean).map((a) => `${a.company || "?"} · ${a.title || ""}`);
      if (names.length) t.append(h("ul", {}, names.map((n) => h("li", { text: n }))));
      if (l.apps.length > 8) t.append(h("div", { class: "sec", text: `+${l.apps.length - 8} more` }));
    });
    p.addEventListener("pointermove", tipFn); p.addEventListener("pointerleave", hideTip);
    p.addEventListener("focus", (e) => { const r = e.target.getBoundingClientRect(); tipFn({ clientX: r.x + r.width / 2, clientY: r.y }); });
    p.addEventListener("blur", hideTip);
    p.addEventListener("click", () => selectApps(`${l.s.label} → ${l.t.label}`, l.apps));
    l.el = p; lg.appendChild(p);
  }
  for (const n of nodes) {
    const g = h("g", { class: "node", tabindex: "0", role: "button", "aria-label": `${n.label}: ${n.value} applications` });
    g.appendChild(h("rect", { class: `n-${cls(n)}`, x: n.x, y: n.y, width: nodeW, height: n.h }));
    const first = n.col === 0;
    const text = h("text", { x: first ? n.x - 8 : n.x + nodeW + 7, y: n.y + n.h / 2, "dominant-baseline": "middle",
      "text-anchor": first ? "end" : "start" },
      h("tspan", { text: `${ICON[n.kind] || ""}${n.label}` }), h("tspan", { class: "cnt", text: `  ${n.value}` }));
    g.appendChild(text);
    const hl = (on) => links.forEach((l) => {
      const rel = l.s === n || l.t === n;
      l.el.classList.toggle("hl", on && rel);
      l.el.classList.toggle("dim", on && !rel);
    });
    const tipFn = (ev) => showTip(ev, (t) => {
      t.append(h("strong", { text: `${n.value} application${n.value === 1 ? "" : "s"}` }), h("div", { class: "sec", text: n.label }),
        h("div", { class: "sec", text: "Click to list them" }));
    });
    g.addEventListener("pointermove", tipFn);
    g.addEventListener("pointerenter", () => hl(true));
    g.addEventListener("pointerleave", () => { hideTip(); hl(false); });
    g.addEventListener("click", () => selectApps(n.label, n.apps));
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectApps(n.label, n.apps); } });
    svg.appendChild(g);
  }
  box.appendChild(svg);
  // table view (same data, no hover needed)
  const tb = clear($("#sankey-table"));
  tb.appendChild(h("table", {}, h("thead", {}, h("tr", {}, h("th", { text: "From" }), h("th", { text: "To" }),
    h("th", { class: "num", text: "Applications" }), h("th", { class: "num", text: "% of from-stage" }))),
  h("tbody", {}, sk.links.map((l) => h("tr", {}, h("td", { text: byId[l.source].label }), h("td", { text: byId[l.target].label }),
    h("td", { class: "num", text: l.value }), h("td", { class: "num", text: `${l.pct}%` }))))));
}

function drawLegend() {
  const items = [["Applied", "applied"], ["Round 1", "r1"], ["Round 2", "r2"], ["Round 3+", "r3"], ["Assessment", "assessment"],
    ["✓ Offer", "offer"], ["✕ Rejected", "rejected"], ["⧗ Ghosted", "ghosted"], ["Still waiting / in progress", "waiting"]];
  clear($("#legend")).append(...items.map(([t, c]) => h("span", {}, h("i", { class: c === "waiting" ? "outline" : "", style: c === "waiting" ? "" : `background: var(--c-${c})` }), t)));
}

// ───────────────────────── tiles & applications ─────────────────────────
function drawTiles(s) {
  const tiles = [
    ["Applications", s.applications, ""],
    ["Response rate", pct(s.response_rate), `${s.responses} heard back`],
    ["Interview rate", pct(s.interview_rate), `${s.interviews} got an interview`],
    ["Offers", s.offers, s.max_round ? `deepest: round ${s.max_round}` : ""],
    ["Ghosted", s.ghosted, `${s.rejected} rejected · ${s.waiting} open`],
    ["Days to first reply", s.median_days_to_response ?? "—", "median"],
  ];
  clear($("#tiles")).append(...tiles.map(([k, v, d]) => h("div", { class: "tile" }, h("div", { class: "k", text: k }),
    h("div", { class: "v", text: String(v) }), h("div", { class: "d", text: d }))));
}

const OUT = { offer: ["Offer", "offer"], rejected: ["Rejected", "rejected"], ghosted: ["Ghosted", "ghosted"], withdrawn: ["Withdrawn", "withdrawn"],
  in_progress: ["In progress", "r2"], waiting: ["Waiting", "waiting"] };
function selectApps(label, ids) {
  state.selected = ids ? { label, ids } : null;
  drawApps();
  if (ids) $("#apps-card").scrollIntoView({ behavior: "smooth", block: "start" });
}
function drawApps() {
  const all = state.data.apps;
  const sel = state.selected;
  const list = sel ? all.filter((a) => sel.ids.includes(a.id)) : all;
  $("#apps-title").textContent = sel ? `Applications: ${sel.label} (${list.length})` : `Applications (${list.length})`;
  $("#apps-clear").hidden = !sel;
  const box = clear($("#apps"));
  if (!list.length) { box.appendChild(h("div", { class: "empty-note", text: "None yet." })); return; }
  box.appendChild(h("table", {}, h("thead", {}, h("tr", {}, ["Company", "Role", "Applied", "Via", "Path", "Status"].map((t) => h("th", { text: t })))),
    h("tbody", {}, [...list].reverse().map((a) => {
      const [olab, ocls] = OUT[a.outcome] || ["Waiting", "waiting"];
      const path = a.stages.filter((s) => s.kind !== "applied").map((s) => s.kind === "interview" ? `R${s.round}` : s.kind[0].toUpperCase() + s.kind.slice(1)).join(" → ") || "—";
      return h("tr", { class: "click", tabindex: "0", onclick: () => openApp(a.id), onkeydown: (e) => e.key === "Enter" && openApp(a.id) },
        h("td", { text: a.company || "?" }), h("td", { text: a.title || "" }), h("td", { text: fmtDate(a.at) }),
        h("td", { text: a.source === "bot" ? "bot" : a.source === "email" ? "found in email" : "manual" }),
        h("td", { text: path }),
        h("td", {}, h("span", { class: "pill" }, h("i", { style: ocls === "waiting" ? "border:1.5px dashed var(--c-waiting)" : `background: var(--c-${ocls})` }), (ICON[a.outcome] || "") + olab)));
    }))));
}

// ───────────────────────── drawer: view + edit an application's path ─────────────────────────
async function openApp(id) {
  const d = await api(`/api/applications/${id}`);
  const body = clear($("#drawer-body"));
  const a = d.app;
  body.append(h("h2", { text: a.company || "?" }), h("p", { class: "muted", text: `${a.title || ""} · applied ${fmtDate(a.at)}` }));
  const job = state.data.apps.find((x) => x.id === id);
  if (job && job.job_url) body.append(h("p", {}, h("a", { href: job.job_url, target: "_blank", rel: "noopener", text: "Open posting ↗" })));
  body.append(h("h3", { text: "Timeline" }));
  body.append(h("ul", { class: "timeline" }, d.stages.map((s) => {
    const c = s.kind === "interview" ? `r${Math.min(s.round || 1, 4)}` : s.kind;
    return h("li", { style: `--dot: var(--c-${c})` }, h("div", { text: `${ICON[s.kind] || ""}${s.label || s.kind}` }),
      h("div", { class: "when", text: `${fmtDate(s.at)} · ${s.source === "manual" ? "edited by you" : s.source === "rule" ? "no news (rule)" : s.source === "email" ? "from email" : "recorded"}` }));
  })));
  if (d.emails.length) {
    body.append(h("h3", { text: "Emails" }), h("ul", { class: "timeline" }, d.emails.map((e) =>
      h("li", {}, h("div", { text: e.subject || e.event }), h("div", { class: "when", text: `${fmtDate(e.received_at)} · ${e.event} · ${e.summary || ""}` })))));
  }
  // editor
  body.append(h("h3", { text: "Correct the path" }),
    h("p", { class: "muted", text: "Missed a phone interview or a rejection? Edit the steps after “Applied”. Your version wins over what I inferred from emails." }));
  const rows = h("div");
  const KINDS = [["interview", "Interview round"], ["assessment", "Assessment / task"], ["offer", "Offer"], ["rejected", "Rejected"], ["withdrawn", "Withdrawn"]];
  const addRow = (s = {}) => {
    const kind = h("select", {}, KINDS.map(([v, t]) => h("option", { value: v, text: t, selected: s.kind === v })));
    const date = h("input", { type: "date", value: (s.at || "").slice(0, 10) });
    const rnd = h("input", { type: "number", min: "1", max: "9", value: s.round || "", placeholder: "round", title: "Round (interviews)" });
    const row = h("div", { class: "stage-row" }, kind, date, rnd, h("button", { class: "btn ghost small", "aria-label": "Remove", text: "✕", onclick: () => row.remove() }));
    rows.appendChild(row);
  };
  d.stages.filter((s) => !["applied", "ghosted"].includes(s.kind)).forEach(addRow);
  body.append(rows, h("div", { class: "row" },
    h("button", { class: "btn small", text: "+ Add step", onclick: () => addRow({ kind: "interview" }) }), " ",
    h("button", { class: "btn primary small", text: "Save path", onclick: async () => {
      const sts = [...rows.children].map((r) => { const [k, dt, rn] = r.querySelectorAll("select, input");
        return { kind: k.value, at: dt.value || null, round: rn.value ? Number(rn.value) : null }; })
        .sort((x, y) => (x.at || "9") < (y.at || "9") ? -1 : 1);
      try { await api(`/api/applications/${id}/stages`, { stages: sts }); toast("Saved"); await loadData(); openApp(id); }
      catch (e) { toast(`Couldn't save: ${e.message}`); }
    } })));
  $("#drawer").hidden = false;
  $("#drawer-close").focus();
}
$("#drawer-close").addEventListener("click", () => ($("#drawer").hidden = true));
addEventListener("keydown", (e) => { if (e.key === "Escape") $("#drawer").hidden = true; });

// ───────────────────────── report sections ─────────────────────────
function hbars(el, rows, opts = {}) {
  const box = clear(el);
  if (!rows.length || rows.every((r) => !r.n)) { box.appendChild(h("div", { class: "empty-note", text: opts.empty || "No data yet." })); return; }
  const max = Math.max(...rows.map((r) => r.n), 1);
  const g = h("div", { class: "hbar" });
  for (const r of rows) {
    const w = (r.n / max) * 100;
    const bar = h("div", { class: "bar", style: `width: calc(${w}% - 40px)` });
    const val = h("span", { class: "val", style: `left: calc(${w}% - 40px + 6px)`, text: r.n.toLocaleString() });
    const tr = h("div", { class: "track" }, bar, val);
    tr.addEventListener("pointermove", (ev) => showTip(ev, (t) => t.append(h("strong", { text: r.n.toLocaleString() }), h("div", { class: "sec", text: r.label }))));
    tr.addEventListener("pointerleave", hideTip);
    g.append(h("div", { class: "lab", text: r.label }), tr);
  }
  box.appendChild(g);
}

function drawReport(r) {
  const rep = r.report;
  $("#subtitle").textContent = rep ? `Week ${rep.week} · generated ${fmtDate(rep.created_at)} · match threshold ${r.threshold}`
    : "No weekly report yet. Click “Run evaluation now” to create the first one.";
  // proposals
  const pb = clear($("#proposals"));
  if (!r.proposals.length) pb.appendChild(h("div", { class: "empty-note", text: "Nothing to change right now." }));
  for (const p of r.proposals) {
    const needs = p.type === "add_extra_fact" && p.params.question;
    const input = needs ? h("input", { type: "text", placeholder: "Your answer (saved to config as a fact the bot can reuse)" }) : null;
    const act = async (action) => {
      try { const res = await api(`/api/proposals/${p.id}/${action}`, input ? { answer: input.value } : {}); toast(res.message); load(); }
      catch (e) { toast(`Not applied: ${e.message}`); }
    };
    pb.appendChild(h("div", { class: "prop" }, h("div", { class: "t", text: p.title }), h("div", { class: "r", text: p.rationale }),
      h("div", { class: "row" }, input, h("button", { class: "btn primary small", text: "Apply", onclick: () => act("apply") }),
        h("button", { class: "btn small", text: "Dismiss", onclick: () => act("dismiss") }),
        h("span", { class: "src", text: `week ${p.week}` }))));
  }
  const cb = clear($("#changes"));
  if (!r.changes.length) cb.appendChild(h("div", { class: "empty-note", text: "No changes applied yet." }));
  for (const c of r.changes) {
    cb.appendChild(h("div", { class: "prop" }, h("div", { class: "row" },
      h("span", { text: `${c.undone ? "↩ Undone: " : "✓ "}${c.summary}` }), h("span", { class: "src", text: fmtDate(c.at) }),
      c.undone ? null : h("button", { class: "btn small", text: "Undo", onclick: async () => {
        try { toast((await api(`/api/changes/${c.id}/undo`, {})).message); load(); } catch (e) { toast(e.message); } } }))));
  }
  // narrative
  const nb = clear($("#narrative"));
  (rep ? rep.narrative : "").split(/\n\s*\n/).filter(Boolean).forEach((p) => nb.appendChild(h("p", { text: p })));
  $("#report-meta").textContent = rep ? `Week ${rep.week}` : "";
  clear($("#code-ideas")).append(...(rep ? rep.code_ideas : []).map((i) => h("li", { text: i })));
  const m = rep ? rep.metrics : null;
  hbars($("#pipeline"), m ? m.pipeline.map((s) => ({ label: s.stage, n: s.n })) : []);
  hbars($("#filters"), m ? m.filters.map((f) => ({ label: f.reason, n: f.n })) : []);
  // score histogram (columns)
  const hb = clear($("#hist"));
  if (m && m.score_hist.some((b) => b.n)) {
    const max = Math.max(...m.score_hist.map((b) => b.n), 1);
    const cols = h("div", { class: "cols" });
    for (const b of m.score_hist) {
      const lo = Number(b.bin.split("–")[0]);
      const c = h("div", { class: `c ${lo + 9 >= r.threshold ? "thr" : ""}` },
        h("span", { class: "val", style: `bottom: calc(${(b.n / max) * 100}% + 2px)`, text: b.n || "" }),
        h("div", { class: "b", style: `height: ${(b.n / max) * 100}%` }));
      c.addEventListener("pointermove", (ev) => showTip(ev, (t) => t.append(h("strong", { text: `${b.n} jobs` }), h("div", { class: "sec", text: `scored ${b.bin}` }))));
      c.addEventListener("pointerleave", hideTip);
      cols.appendChild(c);
    }
    hb.append(cols, h("div", { class: "cols-x" }, m.score_hist.map((b) => h("span", { text: b.bin.split("–")[0] }))),
      h("p", { class: "muted", text: `Darker columns are at or above your threshold (${r.threshold}).` }));
  } else hb.appendChild(h("div", { class: "empty-note", text: "No jobs scored this week." }));
  // apply health
  const ah = clear($("#health"));
  if (m) {
    const fb = m.apply_health.manual_fallbacks_28d;
    ah.append(h("div", { class: "kv" }, h("span", { text: "Auto-submitted this week" }), h("b", { text: m.apply_health.submitted }),
      h("span", { text: "Failed submissions" }), h("b", { text: m.apply_health.failed }),
      h("span", { text: "Claude calls this week" }), h("b", { text: Object.entries(m.llm_calls).map(([k, v]) => `${v} ${k}`).join(" · ") || "0" })),
    h("h3", { text: "Why applications went to manual (4 weeks)" }));
    hbars(ah.appendChild(h("div")), Object.entries(fb).map(([k, v]) => ({ label: k, n: v })), { empty: "No manual fallbacks." });
  }
  // boards
  const bb = clear($("#boards"));
  const boards = m ? m.boards.filter((b) => b.matches || b.fresh).slice(0, 12) : [];
  if (boards.length) bb.appendChild(h("table", {}, h("thead", {}, h("tr", {}, h("th", { text: "Board" }), h("th", { class: "num", text: "Fresh jobs" }), h("th", { class: "num", text: "Matches" }))),
    h("tbody", {}, boards.map((b) => h("tr", {}, h("td", { text: `${b.slug} (${b.kind})` }), h("td", { class: "num", text: b.fresh || 0 }), h("td", { class: "num", text: b.matches }))))));
  else bb.appendChild(h("div", { class: "empty-note", text: m ? "No board activity recorded yet (tracking started this week)." : "No report yet." }));
  // emails
  const eb = clear($("#emails"));
  const last = JSON.parse(r.mail_last_sync || "null");
  $("#mail-meta").textContent = last ? `Last Gmail sync ${new Date(last).toLocaleString()}` : "Gmail not connected yet";
  if (!r.emails.length) eb.appendChild(h("div", { class: "empty-note", text: "No job-related emails yet." }));
  else eb.appendChild(h("table", {}, h("tbody", {}, r.emails.map((e) => h("tr", { class: e.app_id ? "click" : "", onclick: e.app_id ? () => openApp(e.app_id) : null },
    h("td", { text: fmtDate(e.received_at) }), h("td", { text: `${ICON[e.event === "rejection" ? "rejected" : e.event] || ""}${e.event.replace("_", " ")}` }),
    h("td", {}, h("div", { text: `${e.company || ""} · ${e.title || ""}` }), h("div", { class: "muted", text: e.summary || "" })))))));
}

// ───────────────────────── load ─────────────────────────
async function loadData() {
  const q = new URLSearchParams({ range: state.range, track: state.track, mode: state.mode, lang: state.lang });
  $("#sankey").style.opacity = ".5";
  state.data = await api(`/api/sankey?${q}`);
  $("#sankey").style.opacity = "";
  drawTiles(state.data.stats); drawSankey(state.data.sankey); drawApps();
}
async function load() {
  state.report = await api("/api/report");
  drawReport(state.report);
  await loadData();
}
for (const [id, key] of [["#f-range", "range"], ["#f-track", "track"], ["#f-mode", "mode"], ["#f-lang", "lang"]])
  $(id).addEventListener("change", (e) => { state[key] = e.target.value; state.selected = null; loadData(); });
$("#apps-clear").addEventListener("click", () => selectApps(null, null));
$("#run-eval").addEventListener("click", async (e) => {
  e.target.disabled = true;
  try { toast((await api("/api/evaluate", {})).message); setTimeout(() => { e.target.disabled = false; load(); }, 60000); }
  catch (err) { toast(err.message); e.target.disabled = false; }
});
let rz; addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => state.data && drawSankey(state.data.sankey), 150); });
drawLegend();
load().catch((e) => toast(`Load failed: ${e.message}`));
