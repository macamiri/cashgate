import { runGate, injectAndCheck } from "./gate.js";

const BIZ = "A0001";
const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const usd = (v) => (v < 0 ? "-$" : "$") + Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 0 });
const pct = (v, d = 1) => (100 * v).toFixed(d) + "%";

const FAULTS = {
  f01_dropped_transactions: ["Dropped transactions", "C1"],
  f02_duplicate_import: ["Duplicate import", "C4"],
  f03_stale_feed: ["Stale bank feed", "C2"],
  f04_stale_pending: ["Pending item stuck", "C5"],
  f05_sync_amount_mismatch: ["Accounting amount differs", "C6"],
  f06_sync_missing: ["Accounting sync missing a row", "C6"],
  f07_sign_flip: ["Sign flipped", "C7"],
  f08_unit_error: ["Dollars read as cents", "C7"],
  f09_balance_drift: ["Balance drifts from postings", "C1"],
  f10_missing_recurring: ["Expected payroll missing", "C3"],
  f11_partial_day: ["Partial day loaded", "C1"],
  f12_future_dated: ["Future dated posting", "C2"],
  f13_cross_feed_duplicate: ["Same item from two feeds", "C4"],
  f14_misrouted_account: ["Posted to the wrong account", "C1"],
  f15_stale_accounting_sync: ["Accounting sync stale", "C2"],
  f16_offsetting_errors: ["Errors that cancel out", "probe"],
  f17_mislabelled_counterparty: ["Wrong merchant name", "probe"],
  f18_swapped_payer: ["Payment credited to the wrong customer", "C8"],
};
const CHECKS = {
  c1_continuity: "Balances add up",
  c2_freshness: "Feeds are fresh",
  c3_completeness: "Expected bills present",
  c4_duplicates: "No duplicate imports",
  c5_pending: "No stale pending",
  c6_reconciliation: "Bank matches accounting",
  c7_sanity: "Signs and units sane",
  c8_payer_profile: "Payers fit their history (advisory)",
};

function el(tag, attrs = {}, parent) {
  const isSvg = ["svg", "g", "line", "path", "circle", "rect", "text", "polyline"].includes(tag);
  const n = isSvg ? document.createElementNS(NS, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "text") n.textContent = v;
    else if (k === "html") n.innerHTML = v;
    else n.setAttribute(k, v);
  }
  if (parent) parent.appendChild(n);
  return n;
}
const getJSON = (p) => fetch(p).then((r) => r.json());
const getText = (p) => fetch(p).then((r) => r.text());

/* ---------- 02: the gate, in DuckDB-WASM ---------- */

async function startGate() {
  const manifest = await getJSON("data/manifest.json");
  const list = $("faults");
  const addOption = (value, label, tag) => {
    const lab = el("label", {}, list);
    const inp = el("input", { type: "radio", name: "fault", value }, lab);
    if (value === "clean") inp.checked = true;
    el("span", { text: label }, lab);
    el("span", { class: "tag", text: tag }, lab);
  };
  addOption("clean", "No fault, clean ledger", "");
  el("div", { class: "group", text: "faults the checks target" }, list);
  for (const f of manifest.faults.map((x) => x.replace(/\.sql$/, ""))) {
    if (!FAULTS[f] || FAULTS[f][1] === "probe") continue;
    addOption(f, FAULTS[f][0], FAULTS[f][1]);
  }
  el("div", { class: "group", text: "known blind spots" }, list);
  for (const f of ["f16_offsetting_errors", "f17_mislabelled_counterparty"]) addOption(f, FAULTS[f][0], "probe");

  const [checks, digestSql, expected] = await Promise.all([
    Promise.all(manifest.checks.map(async (f) => [f.replace(/\.sql$/, ""), await getText("sql/checks/" + f)])).then(Object.fromEntries),
    getText("sql/digest.sql"),
    getJSON(`data/${BIZ}/expected.json`),
  ]);

  const duckdb = await import("https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.32.0/+esm");
  const bundle = await duckdb.selectBundle(duckdb.getJsDelivrBundles());
  const workerUrl = URL.createObjectURL(new Blob([`importScripts("${bundle.mainWorker}");`], { type: "text/javascript" }));
  const db = new duckdb.AsyncDuckDB(new duckdb.ConsoleLogger(duckdb.LogLevel.WARNING), new Worker(workerUrl));
  await db.instantiate(bundle.mainModule, bundle.pthreadWorker);
  URL.revokeObjectURL(workerUrl);
  const conn = await db.connect();
  const q = async (sql) => (await conn.query(sql)).toArray().map((r) => r.toJSON());
  const biz = manifest.businesses.find((b) => b.id === BIZ);
  for (const t of biz.tables) {
    const url = new URL(`data/${BIZ}/${t}.parquet`, location.href).href;
    await db.registerFileURL(`${t}.parquet`, url, duckdb.DuckDBDataProtocol.HTTP, false);
    await q(`CREATE TABLE ${t} AS SELECT * FROM read_parquet('${t}.parquet')`);
  }
  const [{ n }] = await q("SELECT COUNT(*)::INTEGER AS n FROM transactions");

  const btn = $("run");
  btn.disabled = false;
  btn.textContent = "Run the checks";
  setVerdict("idle", `Ledger loaded: ${n.toLocaleString()} transactions across ${biz.tables.length} tables. Choose a fault and run the checks.`);

  btn.onclick = async () => {
    const fault = document.querySelector("input[name=fault]:checked").value;
    btn.disabled = true;
    btn.textContent = "Running…";
    const t0 = performance.now();
    try {
      const res = fault === "clean"
        ? await runGate(q, checks, digestSql)
        : await injectAndCheck(q, await getText(`sql/faults/${fault}.sql`), 3, 1, checks, digestSql);
      showGate(res, expected[fault], performance.now() - t0, fault);
    } catch (e) {
      setVerdict("fail", "The browser engine raised an error: " + e.message);
    }
    btn.disabled = false;
    btn.textContent = "Run the checks";
  };
}

let FLEET = null;
const c8Rate = (k) => {
  const r = FLEET?.faults.by_fault.find((x) => x.fault === "f18_swapped_payer" && x.severity === k);
  return r ? pct(r.intended_check_fired, 0) : "some";
};

function setVerdict(kind, text) {
  $("verdict").className = "verdict " + kind;
  $("verdict-text").textContent = text;
}

function showGate(res, want, ms, fault) {
  const r = res.receipt;
  const failed = Object.entries(r.violation_counts).filter(([, c]) => c > 0).map(([k]) => CHECKS[k]);
  const advisory = (r.advisory || []).filter((k) => r.violation_counts[k] > 0);
  if (res.passed && advisory.length) {
    setVerdict("pass", "Gate open, with an advisory flag: a payment looks like it came from a different customer. The label is quarantined from the forecast's customer curves and shown on the receipt; the owner's money is not paused.");
  } else if (res.passed) {
    const blind = FAULTS[fault]?.[1] === "probe";
    setVerdict(blind ? "fail" : "pass", blind
      ? "Gate open. This fault slipped past every check: it is one of the documented blind spots."
      : FAULTS[fault]?.[1] === "C8"
        ? `Gate open, and the advisory payer check did not flag this swap. In the fault suite it catches ${c8Rate(1)} of single swaps and ${c8Rate(10)} when ten payments are swapped.`
        : "Gate open. Every check passes, so the forecast may run tonight.");
  } else {
    setVerdict("fail", `Gate closed by ${failed.join(", ").toLowerCase()}. The split pauses and the owner is asked.`);
  }
  const body = $("checks");
  body.innerHTML = "";
  for (const k of Object.keys(CHECKS)) {
    const c = r.violation_counts[k];
    const tr = el("tr", {}, body);
    el("td", { html: `<span class="${c ? "bad" : "ok"}">${c ? "✕" : "✓"}</span> ${CHECKS[k]}` }, tr);
    el("td", { class: "n", text: String(c) }, tr);
    const first = (r.first_violations[k] || [])[0];
    el("td", { class: "detail", text: first ? `${first[1]} · ${first[2]}` : "" }, tr);
  }
  $("receipt").textContent = JSON.stringify(r, null, 2);
  const m = $("match");
  const same = want && want.receipt_id === r.receipt_id;
  m.className = "match " + (same ? "ok" : "bad");
  m.textContent = same
    ? `✓ receipt ${r.receipt_id.slice(0, 12)} matches the one Python computed for this case (${ms.toFixed(0)} ms in the browser)`
    : `✕ receipt differs from the Python receipt ${want ? want.receipt_id.slice(0, 12) : "(none)"}`;
}

/* ---------- shared chart helpers ---------- */

function scale(d0, d1, r0, r1) {
  const f = (v) => r0 + ((v - d0) / (d1 - d0 || 1)) * (r1 - r0);
  f.inv = (p) => d0 + ((p - r0) / (r1 - r0)) * (d1 - d0);
  return f;
}
function niceTicks(lo, hi, n = 5) {
  const step0 = (hi - lo) / n;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0);
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}
const color = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/* ---------- 03: one year ---------- */

function drawYear(story) {
  const { daily: D, summary: S } = story;
  $("y-buffer").textContent = S.buffer_days;
  const stats = [
    ["declined scheduled payments", `${S.plain.declines} → ${S.guard.declines}`, "plain rule → behind cashgate"],
    ["borrowed back from tax and profit", `${usd(S.plain.borrow_back)} → ${usd(S.guard.borrow_back)}`, "moved back by hand after a decline"],
    ["share of each split sent on time", pct(S.guard.let_share, 0), `the rest is held and paid later; ${usd(S.guard.owed_mean)} owed on average`],
    ["nights the owner is asked", `${S.guard.asks} of ${S.nights}`, `of the nights with a split to decide; includes ${S.guard.g1_pauses} simulated data fault nights`],
  ];
  $("y-stats").innerHTML = stats.map(([l, b, c]) => `<div class="stat"><div class="label">${l}</div><div class="big">${b}</div><div class="cmp">${c}</div></div>`).join("");

  const below = D.guard_operating.filter((v) => v < S.floor).length;
  const lower = D.guard_operating.filter((v, i) => v < D.plain_operating[i]).length;
  $("y-caption").textContent = `Behind cashgate the business has ${S.guard.declines} declined scheduled payments this year, against ${S.plain.declines} under the plain rule. The green line is lower than the grey one on ${lower} days, when held money is paid out to the targets, and it sits below the owner's floor on ${below} days. The floor is a cushion: the certified threshold lets the cautious forecast dip up to ${-S.lambda_hat} days of spending below it.`;
  const svg = $("y-chart");
  svg.innerHTML = "";
  const W = 900, H = 300, L = 64, R = 12, T = 10, B = 28;
  const n = D.day.length;
  const all = D.plain_operating.concat(D.guard_operating);
  const ymax = Math.max(...all) * 1.05, ymin = Math.min(0, Math.min(...all));
  const x = scale(0, n - 1, L, W - R), y = scale(ymin, ymax, H - B, T);
  for (const t of niceTicks(ymin, ymax, 5)) {
    el("line", { x1: L, x2: W - R, y1: y(t), y2: y(t), stroke: color("--line") }, svg);
    el("text", { x: L - 8, y: y(t) + 4, "text-anchor": "end", text: usd(t) }, svg);
  }
  for (let m = 0; m <= 12; m += 2) {
    const i = Math.min(n - 1, Math.round((m * n) / 12));
    el("text", { x: x(i), y: H - 8, "text-anchor": "middle", text: m === 0 ? "start of year 2" : `month ${m}` }, svg);
  }
  el("line", { x1: L, x2: W - R, y1: y(S.floor), y2: y(S.floor), stroke: color("--faint"), "stroke-dasharray": "2 4" }, svg);
  const path = (arr) => arr.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  el("path", { d: path(D.plain_operating), fill: "none", stroke: color("--plain"), "stroke-width": 1.4 }, svg);
  el("path", { d: path(D.guard_operating), fill: "none", stroke: color("--green"), "stroke-width": 1.8 }, svg);
  D.plain_declines.forEach((c, i) => {
    if (c > 0) el("line", { x1: x(i), x2: x(i), y1: y(ymin) , y2: y(ymin) - 18, stroke: color("--red"), "stroke-width": 2.5 }, svg);
  });
  // hover readout
  const rule = el("line", { y1: T, y2: H - B, stroke: color("--muted"), "stroke-width": 1, opacity: 0 }, svg);
  const tip = el("text", { x: L + 8, y: T + 14, fill: color("--ink") }, svg);
  svg.onpointermove = (e) => {
    const pt = svg.getBoundingClientRect();
    const px = ((e.clientX - pt.left) / pt.width) * W;
    const i = Math.max(0, Math.min(n - 1, Math.round(x.inv(px))));
    rule.setAttribute("x1", x(i)); rule.setAttribute("x2", x(i)); rule.setAttribute("opacity", 0.5);
    tip.textContent = `day ${i + 1}: plain ${usd(D.plain_operating[i])}, cashgate ${usd(D.guard_operating[i])}, owed ${usd(D.guard_owed[i])}`;
  };
  svg.onpointerleave = () => { rule.setAttribute("opacity", 0); tip.textContent = ""; };
}

/* ---------- 04: one night ---------- */

const ROUTES = ["let it all through", "let half through", "hold it all"];

function drawNight(story) {
  const S = story.summary;
  const nights = story.nights.filter((x) => x.quantiles);
  const declineDays = story.daily.day.filter((d, i) => story.daily.plain_declines[i] > 0);
  const slider = $("n-slider");
  slider.max = nights.length - 1;
  // domain fixed across nights so the eye can compare them
  const vals = nights.flatMap((x) => x.quantiles.flat());
  vals.sort((a, b) => a - b);
  const lo = Math.min(S.lambda_hat - 2, vals[Math.floor(vals.length * 0.01)]);
  const hi = vals[Math.floor(vals.length * 0.99)];

  const pickers = [
    ["held before a decline", nights.findIndex((x) => x.let < 1 && !x.asked && declineDays.some((d) => d >= x.day && d < x.day + 14))],
    ["let through", nights.findIndex((x) => x.let === 1)],
    ["half", nights.findIndex((x) => x.let === 0.5)],
    ["asked the owner", nights.findIndex((x) => x.asked)],
  ].filter(([, i]) => i >= 0);
  $("n-jump").innerHTML = "";
  for (const [label, i] of pickers) {
    const b = el("button", { text: label }, $("n-jump"));
    b.onclick = () => { slider.value = i; render(); };
  }

  function render() {
    const nt = nights[+slider.value];
    const route = nt.asked ? 3 : nt.let === 1 ? 0 : nt.let === 0.5 ? 1 : 2;
    $("n-day").textContent = `day ${nt.day - S.start_day + 1} of ${S.stop_day - S.start_day}`;
    const chip = [["go", "let through"], ["half", "half through"], ["hold", "held"], ["ask", "held, owner asked"]][route];
    $("n-chip").innerHTML = `<span class="chip ${chip[0]}">${chip[1]}</span>`;

    const svg = $("n-chart");
    svg.innerHTML = "";
    const W = 900, H = 250, L = 150, R = 16, T = 18, B = 36;
    const x = scale(lo, hi, L, W - R);
    const clip = (v) => Math.max(lo, Math.min(hi, v));
    for (const t of niceTicks(lo, hi, 8)) {
      el("line", { x1: x(t), x2: x(t), y1: T, y2: H - B, stroke: color("--line") }, svg);
      el("text", { x: x(t), y: H - B + 16, "text-anchor": "middle", text: t }, svg);
    }
    el("text", { x: (L + W - R) / 2, y: H - 4, "text-anchor": "middle", text: "lowest balance over 14 days, minus the floor, in days of spending" }, svg);
    if (lo < 0 && hi > 0) el("line", { x1: x(0), x2: x(0), y1: T, y2: H - B, stroke: color("--faint") }, svg);
    const rowH = (H - T - B) / 3;
    nt.quantiles.forEach((qs, r) => {
      const cy = T + rowH * (r + 0.5);
      const chosen = r === route || (route === 3 && r === 2);
      const ink = chosen ? (route === 0 ? color("--green") : route === 3 ? color("--red") : color("--amber")) : color("--plain");
      el("text", { x: 0, y: cy + 4, fill: chosen ? color("--ink") : color("--faint"), text: ROUTES[r] }, svg);
      for (const v of qs) el("circle", { cx: x(clip(v)), cy, r: 4.2, fill: ink, opacity: chosen ? 0.9 : 0.45 }, svg);
      const b = clip(nt.bound[r]);
      el("rect", { x: x(b) - 1.5, y: cy - 13, width: 3, height: 26, rx: 1.5, fill: ink }, svg);
    });
    el("line", { x1: x(S.lambda_hat), x2: x(S.lambda_hat), y1: T - 6, y2: H - B, stroke: color("--ink"), "stroke-dasharray": "5 4", "stroke-width": 1.4 }, svg);
    el("text", { x: x(S.lambda_hat) + 6, y: T + 2, fill: color("--ink"), text: `threshold ${S.lambda_hat}` }, svg);

    const fmt = (v) => (v >= 0 ? "+" : "") + v.toFixed(1);
    const parts = [
      `The split tonight is ${usd(nt.split)}.`,
      `Lower bounds: ${ROUTES.map((name, r) => `${name} ${fmt(nt.bound[r])}`).join(", ")} days, against a threshold of ${S.lambda_hat}.`,
      `The online correction is ${nt.offset.toFixed(2)} days.`,
    ];
    if (route === 0) parts.push(nt.sweep > 0 ? `The first option clears, so the split goes through and ${usd(nt.sweep)} of earlier held money is paid to the targets as well.` : "The first option clears, so the split goes through.");
    else if (route === 3) parts.push("None of the options clears, so the guard holds the split and asks the owner to look at the bills coming up.");
    else parts.push(`Letting it all through does not clear, so the guard takes the next option and ${route === 1 ? "lets half through" : "holds it all"}. The held amount is owed to the targets.`);
    $("n-explain").textContent = parts.join(" ");
  }
  slider.oninput = render;
  slider.value = Math.max(0, pickers[0]?.[1] ?? 0);
  render();
}

/* ---------- 05: fleet ---------- */

// If the owner draw takes held money: the re-certified guard when a threshold certifies, else the shipped threshold uncertified.
function drawRow(d, tr) {
  const cert = d.lambda_hat !== null;
  const r = cert ? d : d.at_shipped_lambda;
  const label = cert
    ? `if the owner draw takes held money: declines / sent on time / asked (certified again, threshold ${d.lambda_hat})`
    : "if the owner draw takes held money: declines / sent on time / asked (same threshold, nothing certifies)";
  const cell = (x) => `${x.declines_per_business_year.toFixed(2)} / ${pct(x.let_through_share, 0)} / ${pct(x.ask_rate, 1)}`;
  return tr(label, "", cell(r.test), "", cell(r.shift));
}

function drawFleet(fleet) {
  const main = fleet.results.find((r) => r.alpha === 0.005);
  const t = main.test, st = fleet.static_test;
  $("f-stats").innerHTML = [
    ["declined scheduled payments per business year", `${st.declines_per_business_year.toFixed(2)} → ${t.declines_per_business_year.toFixed(2)}`, "plain rule → behind cashgate"],
    ["businesses with any decline", `${pct(st.share_businesses_with_a_decline, 0)} → ${pct(t.share_businesses_with_a_decline, 0)}`, `${fleet.pools.test.toLocaleString("en-US")} held out businesses`],
    ["harm rate, average over businesses", pct(t.harm_rate, 2), `95% upper bound ${pct(t.harm_rate_ucb975 ?? t.harm_rate_ucb95, 2)}, counting an earlier look at part of the pool; limit 0.5%`],
    ["sent on time / asked", `${pct(t.let_through_share, 0)} / ${pct(t.ask_rate, 1)}`, "share of each split / share of nights a split runs"],
  ].map(([l, b, c]) => `<div class="stat"><div class="label">${l}</div><div class="big">${b}</div><div class="cmp">${c}</div></div>`).join("");

  const keep = fleet.lambdas.map((v, i) => [v, i]).filter(([v]) => v >= -12).map(([, i]) => i);
  const lam = keep.map((i) => fleet.lambdas[i]);
  const cut = (arr) => keep.map((i) => arr[i]);
  const lineChart = (svg, series, yfmt, ymaxFixed, hline) => {
    svg.innerHTML = "";
    const W = 440, H = 260, L = 52, R = 10, T = 44, B = 40;
    const x = scale(lam[0], lam[lam.length - 1], L, W - R);
    const ymax = ymaxFixed;
    const y = scale(0, ymax, H - B, T);
    for (const v of niceTicks(0, ymax, 4)) {
      el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: color("--line") }, svg);
      el("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", text: yfmt(v) }, svg);
    }
    for (const v of [6, 3, 0, -3, -6, -9, -12]) el("text", { x: x(v), y: H - B + 16, "text-anchor": "middle", text: v }, svg);
    el("text", { x: (L + W - R) / 2, y: H - 6, "text-anchor": "middle", text: "threshold (days of spending), more permissive →" }, svg);
    if (hline !== undefined) el("line", { x1: L, x2: W - R, y1: y(hline), y2: y(hline), stroke: color("--red"), "stroke-dasharray": "4 3" }, svg);
    el("line", { x1: x(main.lambda_hat), x2: x(main.lambda_hat), y1: T, y2: H - B, stroke: color("--ink"), "stroke-dasharray": "5 4" }, svg);
    for (const [arr, c, w] of series) {
      const d = arr.map((v, i) => `${i ? "L" : "M"}${x(lam[i]).toFixed(1)},${y(Math.min(v, ymax)).toFixed(1)}`).join("");
      el("path", { d, fill: "none", stroke: c, "stroke-width": w }, svg);
    }
  };
  const C = fleet.curves;
  lineChart($("f-risk"), [[cut(C.calibration.risk), color("--plain"), 1.4], [cut(C.test.risk), color("--green"), 1.8]], (v) => pct(v, 1), 0.04, 0.005);
  lineChart($("f-let"), [[cut(C.calibration.let), color("--plain"), 1.4], [cut(C.test.let), color("--green"), 1.8]], (v) => pct(v, 0), 1);
  for (const id of ["f-risk", "f-let"]) {
    const svg = $(id);
    el("text", { x: 52, y: 14, fill: color("--ink"), text: id === "f-risk" ? "harm rate, average over businesses" : "share sent on time" }, svg);
    el("text", { x: 52, y: 28, text: "grey: calibration · green: held out" }, svg);
  }

  const rows = [
    ["", "plain rule", "cashgate, limit 0.5%", "plain rule", "cashgate, limit 0.5%"],
  ];
  const sh = main.shift, ss = fleet.static_shift;
  const tr = (label, a, b, c, d) => `<tr><td>${label}</td><td class="n">${a}</td><td class="n">${b}</td><td class="n">${c}</td><td class="n">${d}</td></tr>`;
  $("f-table").innerHTML =
    `<thead><tr><th></th><th class="n" colspan="2">certified population, ${fleet.pools.test.toLocaleString("en-US")} businesses</th><th class="n" colspan="2">shifted population, ${fleet.pools.shift} businesses</th></tr>` +
    `<tr>${rows[0].map((h, i) => `<th class="${i ? "n" : ""}">${h}</th>`).join("")}</tr></thead><tbody>` +
    tr("harm rate, average over businesses", pct(st.harm_rate, 2), `${pct(t.harm_rate, 2)} (≤ ${pct(t.harm_rate_ucb95, 2)})`, pct(ss.harm_rate, 2), `${pct(sh.harm_rate, 2)} (≤ ${pct(sh.harm_rate_ucb95, 2)})`) +
    tr("declined scheduled payments per business year", st.declines_per_business_year.toFixed(2), t.declines_per_business_year.toFixed(2), ss.declines_per_business_year.toFixed(2), sh.declines_per_business_year.toFixed(2)) +
    tr("businesses with any decline", pct(st.share_businesses_with_a_decline, 0), pct(t.share_businesses_with_a_decline, 0), pct(ss.share_businesses_with_a_decline, 0), pct(sh.share_businesses_with_a_decline, 0)) +
    tr("share of each split sent on time", "100%", pct(t.let_through_share, 0), "100%", pct(sh.let_through_share, 0)) +
    tr("nights the owner is asked (of nights a split runs)", "0%", pct(t.ask_rate, 1), "0%", pct(sh.ask_rate, 1)) +
    tr("held money owed, days of spending", "0", t.owed_days_mean.toFixed(1), "0", sh.owed_days_mean.toFixed(1)) +
    tr("declines with the data checks switched off", "", t.g1_off_declines_per_business_year.toFixed(2), "", sh.g1_off_declines_per_business_year.toFixed(2)) +
    (fleet.sensitivity ? tr("declines with a point forecast behind the same gates", "", fleet.sensitivity.point_forecast.test.declines_per_business_year.toFixed(2), "", fleet.sensitivity.point_forecast.shift.declines_per_business_year.toFixed(2)) +
      drawRow(fleet.sensitivity.draw_takes_held, tr) : "") +
    "</tbody>";
}

/* ---------- hero: the real product, filled from the same data ---------- */

async function drawHero(story, fleet) {
  const { daily: D, nights, summary: S } = story;
  const nightOf = (i) => nights.find((n) => n.day === D.day[i]);
  const autoHold = (i) => i >= 0 && D.guard_let[i] !== null && D.guard_let[i] < 1 && nightOf(i)?.bound && !nightOf(i).asked;
  // same illustrative week as the owner page (site/js/owner.js explains the conditions)
  const asked = (i) => i >= 0 && nightOf(i)?.asked;
  const drawNear = (i) => [...Array(14).keys()].some((k) => (D.day[i] - 1 - k) % 30 === 15);
  const hit = D.plain_declines.findIndex((v, i) => v > 0 && D.guard_declines[i] === 0 && D.bills[i].length
    && [...Array(6).keys()].some((k) => autoHold(i - k)) && ![...Array(6).keys()].some((k) => asked(i - k))
    && D.guard_operating[i] >= S.floor && !drawNear(i) && D.plain_declines[i - 1] === 0 && v === 1);
  const hold = [...Array(6).keys()].map((k) => hit - k).find(autoHold);
  const night = nightOf(hold);
  const bill = D.bills[hit].find((b) => b.what !== "card");
  const names = { payroll: "Payroll", rent: "Rent", vendor: "A vendor bill" };
  const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const held = D.split[hold] * (1 - D.guard_let[hold]);
  $("h-when").textContent = `Banking app · ${days[D.day[hold] % 7].slice(0, 3)} 02:00`;
  $("h-title").textContent = `We held ${usd(held)} of tonight's split`;
  const due = D.bills[hit].filter((b) => b.what !== "card");
  const low = { payroll: "payroll", rent: "rent", vendor: "a vendor bill" };
  const list = due.map((b) => low[b.what] || "a bill").join(" and ");
  const dueText = due.length > 1 ? `${list[0].toUpperCase() + list.slice(1)} (${usd(due.reduce((x, b) => x + b.amount, 0))}) are` : `${names[bill.what] || "A bill"} of ${usd(bill.amount)} is`;
  $("h-body").textContent = `${dueText} due ${days[D.day[hit] % 7]}. The held amount is owed to Tax, Profit and Owner Pay and goes out when the forecast clears.`;
  const expected = await getJSON(`data/${BIZ}/expected.json`);
  $("h-hash").textContent = `sha256 ${expected.clean.receipt_id.slice(0, 16)}… same bytes in Python and here`;

  // forecast dots: the night's quantiles for "hold" and "let through", threshold dashed
  const svg = $("h-dots");
  const W = 320, L = 84, R = 8, all = night.quantiles[0].concat(night.quantiles[2], [S.lambda_hat]);
  const lo = Math.min(...all), hi = Math.max(...all);
  const x = (v) => L + ((v - lo) / (hi - lo || 1)) * (W - L - R);
  const rows = [[2, 30, "hold", "--amber-mark"], [0, 64, "let through", "--plain"]];
  for (const [r, y, label, c] of rows) {
    el("text", { x: 0, y: y + 4, text: label }, svg);
    for (const v of night.quantiles[r]) el("circle", { cx: x(v), cy: y, r: 3.4, fill: color(c) }, svg);
  }
  el("line", { x1: x(S.lambda_hat), x2: x(S.lambda_hat), y1: 10, y2: 84, stroke: color("--ink"), "stroke-dasharray": "3 3" }, svg);
  el("text", { x: x(S.lambda_hat) + 5, y: 12, text: `threshold ${S.lambda_hat}` }, svg);

  const main = fleet.results.find((r) => r.alpha === 0.005);
  $("h-stat").innerHTML = `<s>${fleet.static_test.declines_per_business_year.toFixed(2)}</s> ${main.test.declines_per_business_year.toFixed(2)}`;
  $("h-stat-cap").textContent = `${fleet.pools.test.toLocaleString("en-US")} held out simulated businesses, ${pct(main.test.let_through_share, 0)} of each split still on time`;

  const recall = fleet.faults.gate_recall_excl_c8;
  const rules = [
    ["Data", pct(recall, 1), "of injected ledger faults stop the gate"],
    ["Forecast", pct(fleet.calibration.A.tracker_miss.mean, 1), "miss rate against a 10% target, with feedback 14 days late"],
    ["Risk", "0.5%", `harm limit, certified on ${fleet.pools.calibration} simulated businesses; held out upper bound ${pct(main.test.harm_rate_ucb975 ?? main.test.harm_rate_ucb95, 2)}, counting an earlier look`],
    ["Engines", `${fleet.parity.identical} / ${fleet.parity.total}`, "receipts identical in Python and the browser"],
  ];
  $("h-rules").innerHTML = rules.map(([k, v, c]) => `<div><div class="k">${k}</div><div class="v">${v}</div><div class="c">${c}</div></div>`).join("");
}

/* ---------- boot ---------- */

const [story, fleet] = await Promise.all([getJSON(`data/${BIZ}/story.json`), getJSON("data/fleet.json")]);
FLEET = fleet;
const drawAll = () => { drawYear(story); drawNight(story); drawFleet(fleet); };
drawHero(story, fleet).catch((e) => console.error(e));
drawAll();
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", drawAll);
startGate().catch((e) => setVerdict("fail", "Could not start DuckDB in this browser: " + e.message));
