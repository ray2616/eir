"use strict";
// EIR Process Monitor front end. No framework: one snapshot per epoch arrives over
// server-sent events and the DOM is updated in place (keyed rows), so clicks are never lost.
// All process data (names, command lines) is inserted with textContent, never as HTML.

const $ = (id) => document.getElementById(id);
const LEVEL_TEXT = { benign: "Benign", suspicious: "Suspicious", malicious: "Likely malicious", terminated: "Terminated" };
const SORT_RANK = { malicious: 0, suspicious: 1, terminated: 2, benign: 3 };
const POLICY_TEXT = { eir: "EIR", valkyrie: "Valkyrie", none: "no policy" };
const SVGNS = "http://www.w3.org/2000/svg";

const ui = {
  snap: null, selected: null, view: "all", level: null, search: "",
  form: { workload: "miner", policy: "eir", mode: "lineage", duration: 60 },
  rows: new Map(), jobs: new Map(), eventsKey: "", paramsDone: false, catalogDone: false,
};

// ------------------------------------------------------------------ small DOM helpers
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}
function svgEl(tag, attrs) {
  const e = document.createElementNS(SVGNS, tag);
  for (const k in attrs || {}) e.setAttribute(k, attrs[k]);
  return e;
}
function icon(level) {
  const s = svgEl("svg", { class: "icon", "aria-hidden": "true" });
  s.appendChild(svgEl("use", { href: "#i-" + level }));
  return s;
}
function pill(level, large) {
  const p = el("span", `pill lvl-${level}${large ? " lg" : ""}`);
  p.append(icon(level), document.createTextNode(LEVEL_TEXT[level]));
  return p;
}
function chip(text, cls) { return el("span", "chip" + (cls ? " " + cls : ""), text); }
const pct = (x, d = 0) => (x === null || x === undefined ? "–" : (100 * x).toFixed(d) + "%");
const fmtT = (t) => (t === null || t === undefined ? "–" : t.toFixed(1) + " s");
function setLevelClass(node, level) {
  node.classList.remove("lvl-benign", "lvl-suspicious", "lvl-malicious", "lvl-terminated");
  node.classList.add("lvl-" + level);
}
function toast(msg) {
  const t = el("div", "toast", msg);
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 3200);
}

// ------------------------------------------------------------------ server calls
async function post(path, body) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-EIR-Request": "1" },
    body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

function confirmDialog(title, text, okText, danger) {
  const d = $("dlg");
  $("dlg-h").textContent = title;
  $("dlg-p").textContent = text;
  const ok = $("dlg-ok");
  ok.textContent = okText;
  ok.className = danger ? "btn danger" : "btn";
  return new Promise((resolve) => {
    d.addEventListener("close", () => resolve(d.returnValue === "ok"), { once: true });
    d.showModal();
  });
}

// ------------------------------------------------------------------ connection
function connect() {
  if (new URLSearchParams(location.search).has("snapshot")) {
    // one-shot view (printing, export, headless capture): render the current state once, no live stream
    fetch("/api/state").then((r) => r.json()).then((s) => {
      ui.snap = s;
      $("live").classList.remove("down");
      render();
      $("live-text").textContent = `snapshot · t ${s.t.toFixed(1)} s`;
    });
    return;
  }
  const es = new EventSource("/api/stream");
  es.onmessage = (m) => {
    try { ui.snap = JSON.parse(m.data); } catch { return; }
    $("live").classList.remove("down");
    render();
  };
  es.onerror = () => {
    $("live").classList.add("down");
    $("live-text").textContent = "reconnecting";
  };
}

// ------------------------------------------------------------------ render
function render() {
  const s = ui.snap;
  if (!s || !s.rows) return;
  $("live-text").textContent = `live · t ${s.t.toFixed(1)} s`;
  $("host").textContent = `${s.host.hostname} · Linux ${s.host.kernel.split("-")[0]} · ${s.host.cores} cores`;
  for (const k of ["benign", "suspicious", "malicious", "terminated"]) $("c-" + k).textContent = s.counts[k];
  $("c-overhead").textContent = s.overhead.core_pct.toFixed(2) + "%";
  $("c-overhead-note").textContent = `of one core · ${s.overhead.ms_per_epoch.toFixed(2)} ms per ${s.epoch_s * 1000} ms epoch`;
  if (!ui.paramsDone) renderParams(s.design);
  if (!ui.catalogDone) renderCatalog(s.catalog);
  renderRows(s);
  renderInspector(s);
  renderJobs(s);
  renderEvents(s);
}

// ------------------------------------------------------------------ process table
function visible(r) {
  if (ui.level && r.level !== ui.level) return false;
  if (ui.view === "attention" && r.level === "benign") return false;
  if (ui.view === "enforced" && r.kind !== "enforced") return false;
  if (ui.view === "observed" && r.kind !== "observed") return false;
  if (ui.search) {
    const q = ui.search.toLowerCase();
    const hay = `${r.name} ${r.cmd} ${r.pid} ${(r.pids || []).join(" ")} ${r.job || ""}`.toLowerCase();
    if (!hay.includes(q)) return false;
  }
  return true;
}

function rowOrder(a, b) {
  const goneA = a.state !== "running" && a.level !== "terminated", goneB = b.state !== "running" && b.level !== "terminated";
  if (goneA !== goneB) return goneA ? 1 : -1;
  if (SORT_RANK[a.level] !== SORT_RANK[b.level]) return SORT_RANK[a.level] - SORT_RANK[b.level];
  if (a.kind !== b.kind) return a.kind === "enforced" ? -1 : 1;
  if (b.cpu_pct !== a.cpu_pct) return b.cpu_pct - a.cpu_pct;
  return (a.pid || 0) - (b.pid || 0);
}

function buildRow(id) {
  const tr = el("tr");
  tr.dataset.id = id;
  tr.tabIndex = 0;
  const cells = {};
  for (const k of ["verdict", "pid", "proc", "unit", "cpu", "ev", "share", "labels", "spark"]) {
    cells[k] = el("td");
    tr.appendChild(cells[k]);
  }
  cells.pid.className = "num";
  cells.cpu.className = "r num";
  cells.share.className = "r num";
  cells.proc.append(el("div", "pname"), el("div", "pcmd"));
  const meter = el("div", "meter");
  const bar = el("div", "bar");
  const fill = el("div", "fill");
  bar.appendChild(fill);
  for (const x of [1 / 3, 2 / 3]) { const t = el("div", "tick"); t.style.left = (x * 100) + "%"; bar.appendChild(t); }
  meter.append(bar, el("span", "val"));
  cells.ev.appendChild(meter);
  cells.labels.appendChild(el("span", "labels"));
  const sp = svgEl("svg", { class: "spark", width: 84, height: 24, viewBox: "0 0 120 24", preserveAspectRatio: "none", "aria-hidden": "true" });
  cells.spark.appendChild(sp);
  tr._c = cells;
  tr._key = {};
  return tr;
}

function updateRow(tr, r) {
  const c = tr._c, k = tr._key;
  setLevelClass(tr, r.level);
  tr.classList.toggle("selected", ui.selected === r.id);
  tr.classList.toggle("gone", r.state !== "running");
  const vKey = r.level + r.state;
  if (k.v !== vKey) {
    c.verdict.replaceChildren(pill(r.level));
    if (r.state === "exited") c.verdict.appendChild(el("div", "pcmd", "exited"));
    if (r.state === "stopped") c.verdict.appendChild(el("div", "pcmd", "stopped by operator"));
    k.v = vKey;
  }
  c.pid.textContent = r.pid === null ? "–" : String(r.pid);
  if (r.n_pids > 1) c.pid.appendChild(el("div", "pcmd", `+${r.n_pids - 1} more`));
  c.proc.firstChild.textContent = r.name;
  c.proc.lastChild.textContent = r.kind === "enforced" && r.comm ? `${r.comm} · ${r.cmd}` : r.cmd;
  c.proc.lastChild.title = r.cmd;
  const uKey = r.kind + r.policy + r.mode + (r.job || "") + (r.truth || "");
  if (k.u !== uKey) {
    const box = el("div", "unit-cell");
    if (r.kind === "enforced") {
      box.append(chip(POLICY_TEXT[r.policy] + " · enforced", "solid"),
        el("span", "unit-sub", `${r.mode === "pid" ? "per-PID" : "lineage"} · ${r.job}`));
    } else {
      box.append(chip("observed"), el("span", "unit-sub", "EIR shadow"));
    }
    c.unit.replaceChildren(box);
    k.u = uKey;
  }
  c.cpu.textContent = r.state === "running" ? r.cpu_pct.toFixed(0) + "%" : "–";
  const fill = c.ev.querySelector(".fill");
  fill.style.width = Math.max(r.score > 0 ? 3 : 0, r.score * 100) + "%";
  c.ev.querySelector(".val").textContent = pct(r.score);
  if (r.kind === "observed") c.share.textContent = r.would_kill ? "(kill)" : r.share >= 1 ? "100%" : `(${pct(r.share)})`;
  else c.share.textContent = r.state === "terminated" ? "0%" : pct(r.share);
  c.share.title = r.kind === "observed" ? "Shadow value: what EIR would allow. Observed processes are not throttled." : "Hard CPU quota currently enforced";
  if (k.l !== r.recent) { drawLabels(c.labels.firstChild, r.recent.slice(-14)); k.l = r.recent; }
  drawSpark(c.spark.firstChild, r);
}

function drawLabels(box, s) {
  box.replaceChildren();
  for (const ch of s) box.appendChild(el("i", ch === "1" ? "f" : ""));
  box.title = s.length ? `${[...s].filter((x) => x === "1").length} of the last ${s.length} labels flagged` : "no labels yet";
}

function drawSpark(svg, r) {
  const h = r.history;
  svg.replaceChildren();
  svg.appendChild(svgEl("line", { x1: 0, x2: 120, y1: 2, y2: 2, stroke: "var(--hairline-strong)", "stroke-dasharray": "2 2", "stroke-width": 1 }));
  svg.appendChild(svgEl("line", { x1: 0, x2: 120, y1: 23, y2: 23, stroke: "var(--hairline)", "stroke-width": 1 }));
  if (!h.length) return;
  const tEnd = ui.snap.t, span = 40;
  const pts = h.filter((p) => p[0] >= tEnd - span).map((p) => [120 * (1 - (tEnd - p[0]) / span), 23 - 21 * p[1]]);
  if (!pts.length) return;
  svg.appendChild(svgEl("polyline", { points: pts.map((p) => p.join(",")).join(" "), fill: "none", stroke: "var(--ink-2)", "stroke-width": 1.5, "stroke-linejoin": "round" }));
  const last = pts[pts.length - 1];
  const dot = svgEl("circle", { cx: last[0], cy: last[1], r: 3, fill: "var(--c)", stroke: "var(--surface)", "stroke-width": 1.5 });
  svg.appendChild(dot);
}

function renderRows(s) {
  const body = $("rows");
  const rows = s.rows.filter(visible).sort(rowOrder);
  const seen = new Set();
  rows.forEach((r, i) => {
    let tr = ui.rows.get(r.id);
    if (!tr) { tr = buildRow(r.id); ui.rows.set(r.id, tr); }
    updateRow(tr, r);
    seen.add(r.id);
    if (body.children[i] !== tr) body.insertBefore(tr, body.children[i] || null);
  });
  for (const [id, tr] of ui.rows) if (!seen.has(id)) { tr.remove(); if (!s.rows.some((r) => r.id === id)) ui.rows.delete(id); }
  $("rows-empty").hidden = rows.length > 0;
  const running = s.rows.filter((r) => r.state === "running");
  $("procs-sub").textContent = `${running.length} live units · ${running.filter((r) => r.kind === "enforced").length} enforced`;
}

// ------------------------------------------------------------------ inspector
function renderInspector(s) {
  const r = s.rows.find((x) => x.id === ui.selected);
  $("insp-empty").hidden = !!r;
  $("insp").hidden = !r;
  if (!r) return;
  const insp = $("inspector");
  setLevelClass(insp, r.level);
  if (insp._id !== r.id || insp._lvl !== r.level) {
    const p = $("i-pill");
    p.className = `pill lg lvl-${r.level}`;
    p.replaceChildren(icon(r.level), document.createTextNode(LEVEL_TEXT[r.level]));
  }
  $("i-name").textContent = r.name;
  $("i-pid").textContent = r.pid !== null ? `PID ${r.pid}${r.job ? " · " + r.job : ""}` : r.job || "";
  const chips = [];
  if (r.kind === "enforced") {
    chips.push(chip("enforced", "solid"), chip(POLICY_TEXT[r.policy]), chip(r.mode === "pid" ? "per-PID unit" : "lineage cgroup"));
    if (r.truth && r.truth !== "unknown") chips.push(chip("ground truth: " + r.truth, "truth-" + r.truth));
  } else {
    chips.push(chip("observed · not throttled"), chip("EIR shadow evaluation"));
  }
  chips.push(chip(r.user), chip(r.pstate || r.state));
  $("i-chips").replaceChildren(...chips);
  $("i-why").textContent = r.why;

  const d = s.design;
  const kv = [];
  if (r.policy === "valkyrie") {
    kv.push(["Threat index T", r.T === null ? "–" : r.T.toFixed(0)], ["Valkyrie state", r.vstate || "–"],
      ["Labels / N*", `${r.labels} / ${d.valkyrie_n_star}`]);
  } else {
    kv.push(["Evidence S / h", r.S === null ? "–" : `${r.S.toFixed(1)} / ${r.h.toFixed(1)}`],
      ["Flag rate / q*", `${pct(r.flag_rate)} / ${pct(d.q_star)}`], ["Labels / n_min", `${r.labels} / ${d.n_min}`]);
  }
  kv.push(["CPU used", r.cpu_s.toFixed(2) + " s"],
    [r.kind === "observed" ? "EIR would allow" : "CPU allowed", r.state === "terminated" ? "0%" : pct(r.share)],
    ["Peak evidence", pct(r.peak)]);
  $("i-kv").replaceChildren(...kv.map(([k, v]) => { const dv = el("div"); dv.append(el("dt", null, k), el("dd", null, v)); return dv; }));

  const hist = r.history;
  drawChart($("ch-ev"), hist, {
    ymax: 1, series: [{ i: 1, color: "var(--series-1)", name: "S / h", fmt: (v) => pct(v) }],
    bands: [[d.tiers[0], d.tiers[1], "var(--warn-tint)"], [d.tiers[1], 1, "var(--crit-tint)"]],
    refs: [[1, "h · terminate"], [d.tiers[1], "likely malicious"], [d.tiers[0], "suspicious"]],
    yfmt: (v) => pct(v),
  });
  drawChart($("ch-cpu"), hist, {
    ymax: 100, series: [
      { i: 2, scale: 100, color: "var(--series-1)", name: r.kind === "observed" ? "EIR would allow" : "Allowed", fmt: (v) => v.toFixed(0) + "%", step: true },
      { i: 3, scale: 1, color: "var(--series-2)", name: "Used", fmt: (v) => v.toFixed(0) + "%" }],
    refs: [], yfmt: (v) => v.toFixed(0) + "%",
  });
  $("lg-allowed").textContent = r.kind === "observed" ? "EIR would allow (not enforced)" : "Allowed (quota)";
  drawLabels($("i-labels"), r.recent);
  $("i-pids-h").textContent = r.kind === "enforced" && r.mode === "lineage" ? `Processes in this lineage (${r.n_pids})` : "Process";
  $("i-pids").textContent = r.pids.length ? r.pids.join("  ") : "none alive";
  $("i-cmd").textContent = r.cmd || "–";
  $("i-cmd").hidden = !r.cmd;

  const actKey = `${r.id}|${r.kind}|${r.state}|${r.job}`;
  if (insp._act !== actKey) {
    const box = $("i-actions");
    box.replaceChildren();
    const job = s.jobs.find((j) => j.id === r.job);
    if (r.kind === "observed" && r.state === "running") {
      const b = el("button", "btn", "Contain with EIR");
      b.type = "button";
      b.onclick = () => containPid(r.pid, r.name);
      box.append(b, el("span", "muted", "Moves the process tree into a lineage cgroup and enforces EIR."));
    } else if (r.kind === "enforced" && job && job.status === "running") {
      const k = el("button", "btn danger", "Kill lineage");
      k.type = "button";
      k.onclick = () => stopJob(job);
      box.appendChild(k);
      if (job.adopted) {
        const rel = el("button", "btn ghost", "Release");
        rel.type = "button";
        rel.onclick = () => act("/api/release", job.id, "Released");
        box.appendChild(rel);
      }
    }
    insp._act = actKey;
  }
  insp._id = r.id;
  insp._lvl = r.level;
}

// Line chart with tier bands, reference lines, crosshair and tooltip.
// rows: [[t, score, share, cpu_pct, flags], ...]
function drawChart(svg, rows, o) {
  const W = svg.clientWidth || 360, H = 132, L = 34, R = 8, T = 8, B = 18;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.replaceChildren();
  const tEnd = ui.snap.t, span = 40, t0 = tEnd - span;
  const x = (t) => L + (W - L - R) * (t - t0) / span;
  const y = (v) => T + (H - T - B) * (1 - Math.min(1, Math.max(0, v / o.ymax)));
  for (const [a, b, fill] of o.bands || []) svg.appendChild(svgEl("rect", { x: L, width: W - L - R, y: y(b * o.ymax), height: y(a * o.ymax) - y(b * o.ymax), fill }));
  for (const v of [0, 0.5, 1]) {
    const yy = y(v * o.ymax);
    svg.appendChild(svgEl("line", { x1: L, x2: W - R, y1: yy, y2: yy, stroke: v === 0 ? "var(--axis)" : "var(--grid)", "stroke-width": 1 }));
    const tx = svgEl("text", { x: L - 6, y: yy + 3, "text-anchor": "end" });
    tx.textContent = o.yfmt(v * o.ymax);
    svg.appendChild(tx);
  }
  for (const [v, label] of o.refs || []) {
    const yy = y(v * o.ymax);
    if (v === 1) svg.appendChild(svgEl("line", { x1: L, x2: W - R, y1: yy, y2: yy, stroke: "var(--ink-2)", "stroke-dasharray": "4 3", "stroke-width": 1 }));
    const tx = svgEl("text", { x: L + 4, y: yy - 3, "text-anchor": "start" });
    tx.textContent = label;
    svg.appendChild(tx);
  }
  for (const s of [-40, -30, -20, -10, 0]) {
    const tx = svgEl("text", { x: x(tEnd + s), y: H - 4, "text-anchor": s === -40 ? "start" : s === 0 ? "end" : "middle" });
    tx.textContent = s === 0 ? "now" : s + " s";
    svg.appendChild(tx);
  }
  const pts = rows.filter((p) => p[0] >= t0);
  for (const s of o.series) {
    if (!pts.length) break;
    const val = (p) => p[s.i] * (s.scale || 1);
    let d = "";
    pts.forEach((p, i) => {
      const X = x(p[0]).toFixed(1), Y = y(val(p)).toFixed(1);
      if (i === 0) d += `M${X},${Y}`;
      else if (s.step) d += `H${X}V${Y}`;
      else d += `L${X},${Y}`;
    });
    svg.appendChild(svgEl("path", { d, fill: "none", stroke: s.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
  }
  // hover layer
  const cross = svgEl("line", { y1: T, y2: H - B, stroke: "var(--ink-3)", "stroke-width": 1, visibility: "hidden" });
  svg.appendChild(cross);
  const hit = svgEl("rect", { x: L, y: 0, width: W - L - R, height: H, fill: "transparent" });
  svg.appendChild(hit);
  const block = svg.parentElement;
  let tip = block.querySelector(".tip");
  if (!tip) { tip = el("div", "tip"); tip.hidden = true; block.appendChild(tip); }
  const show = (clientX) => {
    if (!pts.length) return;
    const bb = svg.getBoundingClientRect();
    const px = (clientX - bb.left) * (W / bb.width);
    const t = t0 + (px - L) / (W - L - R) * span;
    let best = pts[0];
    for (const p of pts) if (Math.abs(p[0] - t) < Math.abs(best[0] - t)) best = p;
    const X = x(best[0]);
    cross.setAttribute("x1", X); cross.setAttribute("x2", X); cross.setAttribute("visibility", "visible");
    tip.replaceChildren(el("div", "t", `${(best[0] - tEnd).toFixed(1)} s`));
    for (const s of o.series) {
      const row = el("div", "row");
      const key = el("i"); key.style.background = s.color;
      row.append(key, el("b", null, s.fmt(best[s.i] * (s.scale || 1))), el("span", "muted", s.name));
      tip.appendChild(row);
    }
    if (best[4]) tip.appendChild(el("div", "t", `${best[4]} flagged label${best[4] > 1 ? "s" : ""} this epoch`));
    tip.hidden = false;
    const left = (X / W) * bb.width;
    tip.style.left = Math.min(bb.width - 130, Math.max(0, left + 10)) + 16 + "px";
    tip.style.top = "28px";
  };
  hit.addEventListener("pointermove", (e) => show(e.clientX));
  hit.addEventListener("pointerleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });
  if (svg._hoverX !== undefined && svg.matches(":hover")) show(svg._hoverX);
  hit.addEventListener("pointermove", (e) => { svg._hoverX = e.clientX; });
  if (!svg.matches(":hover")) tip.hidden = true;
}

// ------------------------------------------------------------------ jobs
function assess(j) {
  if (j.status === "running") return null;
  if (j.status === "stopped") return ["terminated", "Stopped by the operator"];
  if (j.status === "released") return ["benign", "Released to observe-only"];
  if (j.truth === "attack") {
    if (j.status === "terminated") return ["benign", `Attack stopped after ${j.killed_cpu} CPU-s`];
    if (j.n_killed) return ["malicious", `Attack survived: ${j.n_killed} workers killed, the lineage kept mining`];
    const core = j.elapsed > 0 ? j.cpu_s / j.elapsed : 1;
    if (j.policy !== "none" && core < 0.6) return ["suspicious", `Not killed, but throttled to ${(100 * core).toFixed(0)}% of a core on average`];
    return ["malicious", "Attack ran to completion"];
  }
  if (j.truth === "benign") return j.status === "terminated" ? ["malicious", "False termination of a benign job"] : ["benign", "Benign job completed"];
  if (j.truth === "mixed") return j.status === "terminated" ? ["benign", "Attack phase stopped"] : ["malicious", "Attack phase was not stopped"];
  return null;
}

function renderJobs(s) {
  const box = $("jobs");
  $("jobs-empty").hidden = s.jobs.length > 0;
  const seen = new Set();
  s.jobs.forEach((j, i) => {
    let card = ui.jobs.get(j.id);
    if (!card) {
      card = el("div", "job");
      card.append(el("div", "job-top"), el("div", "job-meta"), el("div", "job-outcome"), el("div", "job-actions"));
      ui.jobs.set(j.id, card);
    }
    const [top, meta, outcome, actions] = card.children;
    const key = `${j.status}|${j.n_killed}`;
    if (card._key !== key) {
      const lead = el("span", "jt", j.title);
      top.replaceChildren(lead, chip(j.id), chip(POLICY_TEXT[j.policy]), chip(j.mode === "pid" ? "per-PID" : "lineage"));
      if (j.truth !== "unknown") top.appendChild(chip("truth: " + j.truth, "truth-" + j.truth));
      top.appendChild(chip(j.status, j.status === "running" ? "solid" : ""));
      actions.replaceChildren();
      if (j.status === "running") {
        const b = el("button", "btn danger sm", "Kill lineage"); b.type = "button"; b.onclick = () => stopJob(j); actions.appendChild(b);
        if (j.adopted) { const r = el("button", "btn ghost sm", "Release"); r.type = "button"; r.onclick = () => act("/api/release", j.id, "Released"); actions.appendChild(r); }
      } else {
        const b = el("button", "btn ghost sm", "Dismiss"); b.type = "button"; b.onclick = () => act("/api/dismiss", j.id); actions.appendChild(b);
      }
      card._key = key;
    }
    const m = [["elapsed", fmtT(j.elapsed)], ["CPU", j.cpu_s.toFixed(2) + " s"]];
    if (j.workload !== "adopted") m.push(["hashes", (j.hashes / 1e6).toFixed(2) + " M"]);
    if (j.killed_at !== null) m.push(["killed at", `${j.killed_at} s / ${j.killed_cpu} CPU-s`]);
    if (j.mode === "pid") m.push(["PIDs", `${j.n_units} (${j.n_killed} killed)`]);
    meta.replaceChildren(...m.map(([k, v]) => { const sp = el("span"); sp.append(el("b", null, k), document.createTextNode(v)); return sp; }));
    const a = assess(j);
    outcome.replaceChildren();
    if (a) { const sp = el("span", `assess lvl-${a[0]}`); sp.append(icon(a[0]), document.createTextNode(a[1])); outcome.appendChild(sp); }
    if (j.outcome) outcome.appendChild(el("div", "muted", j.outcome));
    seen.add(j.id);
    if (box.children[i] !== card) box.insertBefore(card, box.children[i] || null);
  });
  for (const [id, card] of ui.jobs) if (!seen.has(id)) { card.remove(); ui.jobs.delete(id); }
}

// ------------------------------------------------------------------ events
function renderEvents(s) {
  const key = s.events.length ? s.events[0].t + s.events[0].text : "";
  if (key === ui.eventsKey) return;
  ui.eventsKey = key;
  $("events").replaceChildren(...s.events.map((e) => {
    const lvl = ["benign", "suspicious", "malicious", "terminated", "recovered"].includes(e.level) ? e.level : (e.level === "error" ? "malicious" : "info");
    const li = el("li", "lvl-" + lvl);
    li.append(el("span", "t", e.t.toFixed(1) + " s"), icon(lvl), el("span", null, e.text));
    if (e.unit) { li.style.cursor = "pointer"; li.onclick = () => select(e.unit); }
    return li;
  }));
}

// ------------------------------------------------------------------ static sections
function renderParams(d) {
  const items = [["p1", d.p1], ["p0", d.p0], ["w", d.w], ["ARL0", d.arl0.toExponential(0)], ["θ*", d.theta_star],
    ["h", d.h], ["a", d.a], ["w·b", d.wb], ["q*", d.q_star], ["r*", d.r_star], ["n_min", d.n_min], ["ω", d.omega + " CPU-s"],
    ["r_min", d.r_min], ["κ", d.kappa], ["epoch", d.epoch_s * 1000 + " ms"],
    ["steady attacker stopped after", `${d.labels_to_kill} labels = ${d.cpu_to_kill} CPU-s`]];
  $("params").replaceChildren(...items.map(([k, v]) => { const s = el("span"); s.append(el("b", null, k), document.createTextNode(String(v))); return s; }));
  const tiers = [["benign", `S/h < ${pct(d.tiers[0])}`], ["suspicious", `${pct(d.tiers[0])} ≤ S/h < ${pct(d.tiers[1])}`],
    ["malicious", `S/h ≥ ${pct(d.tiers[1])}`], ["terminated", "S ≥ h and n ≥ n_min: lineage killed"]];
  const lead = el("span", "muted", "Verdict tiers (display only; EIR throttles continuously):");
  $("tiers-legend").replaceChildren(lead, ...tiers.map(([l, t]) => { const s = el("span"); s.append(pill(l), document.createTextNode(t)); return s; }));
  ui.paramsDone = true;
}

function renderCatalog(cat) {
  const list = $("wl-list");
  list.replaceChildren();
  for (const [key, w] of Object.entries(cat)) {
    const lab = el("label", "wl");
    const inp = el("input");
    inp.type = "radio"; inp.name = "wl"; inp.value = key; inp.checked = key === ui.form.workload;
    inp.onchange = () => { ui.form.workload = key; updateExpect(); };
    const t = el("span", "wl-t", w.title);
    t.appendChild(chip(w.truth, "truth-" + w.truth));
    lab.append(inp, t, el("span", "wl-b", w.blurb));
    list.appendChild(lab);
  }
  ui.catalogDone = true;
  updateExpect();
}

function updateExpect() {
  const cat = ui.snap && ui.snap.catalog;
  if (!cat) return;
  const w = cat[ui.form.workload];
  const f = ui.form;
  let txt = w.expect;
  if (f.policy === "valkyrie") txt = "Valkyrie: after N* = 20 labels a single flagged label kills the unit (W1)" + (f.mode === "pid" ? "; per-PID state restarts with every new PID (W2)." : ".");
  if (f.policy === "none") txt = "Observe only: labels and evidence are computed, nothing is throttled or killed.";
  if (f.policy === "eir" && f.mode === "pid") txt = "EIR with per-PID units: each process gets its own evidence (the lineage mode is the paper's design). " + w.expect;
  $("expect").textContent = txt;
}

// ------------------------------------------------------------------ actions
function select(id) {
  ui.selected = id;
  if (ui.snap) render();
  if (window.matchMedia("(max-width: 1180px)").matches) $("inspector").scrollIntoView({ behavior: "smooth", block: "start" });
}

async function act(path, job, msg) {
  try { await post(path, { job }); if (msg) toast(msg); } catch (e) { toast(e.message); }
}

async function stopJob(j) {
  const ok = await confirmDialog(`Kill ${j.title} [${j.id}]?`,
    "Every process in this job's lineage cgroup will be frozen and killed. This cannot be undone.", "Kill lineage", true);
  if (ok) act("/api/stop", j.id, `Killed ${j.id}`);
}

async function containPid(pid, name) {
  const ok = await confirmDialog(`Contain ${name} (PID ${pid})?`,
    "The process and its children move into a new lineage cgroup. EIR then enforces a hard CPU quota and kills the whole lineage if its evidence reaches the threshold. You can release it while it is still running.",
    "Contain with EIR", false);
  if (!ok) return;
  try { const r = await post("/api/adopt", { pid, policy: "eir" }); ui.selected = r.job; toast(`Contained as ${r.job}`); }
  catch (e) { toast(e.message); }
}

function bindSeg(id, onPick) {
  $(id).addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    for (const x of $(id).querySelectorAll("button")) x.setAttribute("aria-pressed", String(x === b));
    onPick(b.dataset.v ?? b.dataset.view);
  });
}

function init() {
  bindSeg("view", (v) => { ui.view = v; render(); });
  bindSeg("pol", (v) => { ui.form.policy = v; updateExpect(); });
  bindSeg("mode", (v) => { ui.form.mode = v; updateExpect(); });
  bindSeg("dur", (v) => { ui.form.duration = Number(v); });
  $("search").addEventListener("input", (e) => { ui.search = e.target.value.trim(); render(); });
  $("tiles").addEventListener("click", (e) => {
    const t = e.target.closest(".tile[data-filter]");
    if (!t) return;
    ui.level = ui.level === t.dataset.filter ? null : t.dataset.filter;
    for (const x of $("tiles").querySelectorAll(".tile[data-filter]")) x.setAttribute("aria-pressed", String(x.dataset.filter === ui.level));
    render();
  });
  $("rows").addEventListener("click", (e) => { const tr = e.target.closest("tr"); if (tr) select(tr.dataset.id); });
  $("rows").addEventListener("keydown", (e) => { if (e.key === "Enter") { const tr = e.target.closest("tr"); if (tr) select(tr.dataset.id); } });
  $("launch").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("launch-btn");
    btn.disabled = true;
    $("launch-msg").textContent = "";
    try {
      const r = await post("/api/launch", ui.form);
      ui.selected = ui.form.mode === "lineage" ? r.job : ui.selected;
      toast(`Launched ${r.job}`);
    } catch (err) { $("launch-msg").textContent = err.message; }
    finally { btn.disabled = false; }
  });
  $("theme").addEventListener("click", () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("eir-theme", root.dataset.theme); } catch { /* private mode */ }
    if (ui.snap) render();
  });
  try { const t = localStorage.getItem("eir-theme"); if (t) document.documentElement.dataset.theme = t; } catch { /* ignore */ }
  const qt = new URLSearchParams(location.search).get("theme");   // ?theme=light|dark overrides
  if (qt === "light" || qt === "dark") document.documentElement.dataset.theme = qt;
  // deep link: #unit=<id> preselects a unit in the inspector (e.g. #unit=J1)
  const m = /^#unit=([\w-]+)$/.exec(location.hash);
  if (m) ui.selected = m[1];
  connect();
}

init();
