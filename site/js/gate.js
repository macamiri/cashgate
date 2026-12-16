// G1 in the browser. Mirrors src/cashgate/gate.py so the receipt hashes match byte for byte.
// `q` is an async function: q(sql) -> array of plain row objects.

const enc = new TextEncoder();

export async function sha256hex(text) {
  const buf = await crypto.subtle.digest("SHA-256", enc.encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// Same bytes as hashlib.sha256 over name + "\0" + sql + "\0", in sorted name order.
export async function codeVersion(checks) {
  const names = Object.keys(checks).sort();
  const parts = [];
  for (const n of names) parts.push(n, "\0", checks[n], "\0");
  return (await sha256hex(parts.join(""))).slice(0, 16);
}

// Python json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False).
export function canonical(v) {
  if (v === null || v === undefined) return "null";
  if (Array.isArray(v)) return "[" + v.map(canonical).join(",") + "]";
  if (typeof v === "object") {
    return "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + canonical(v[k])).join(",") + "}";
  }
  return JSON.stringify(v);
}

function dateText(x) {
  if (x === null || x === undefined) return "None";
  if (typeof x === "number" || typeof x === "bigint") return new Date(Number(x)).toISOString().slice(0, 10);
  if (x instanceof Date) return x.toISOString().slice(0, 10);
  return String(x);
}

// Mirrors ADVISORY in gate.py: these checks are reported but never close the gate.
export const ADVISORY = ["c8_payer_profile"];

export async function runGate(q, checks, digestSql) {
  const violations = {};
  for (const name of Object.keys(checks).sort()) {
    const rows = await q(`SELECT * FROM (${checks[name]}) ORDER BY ALL`); // same order in every engine
    violations[name] = rows.map((r) => [r.account_id ?? null, dateText(r.ref_date), r.detail ?? null]);
  }
  const passed = Object.entries(violations).every(([k, v]) => ADVISORY.includes(k) || v.length === 0);
  const [meta] = await q("SELECT business_id, CAST(as_of AS VARCHAR) AS as_of FROM meta");
  const [fp] = await q(digestSql);
  const counts = {};
  const first = {};
  for (const [k, v] of Object.entries(violations)) {
    counts[k] = v.length;
    if (v.length) first[k] = v.slice(0, 3);
  }
  const body = {
    business_id: meta.business_id,
    as_of: meta.as_of,
    gate: "G1",
    passed,
    ledger_digest: (await sha256hex(fp.fingerprint)).slice(0, 16),
    code_version: await codeVersion(checks),
    violation_counts: counts,
    advisory: Object.keys(violations).filter((k) => ADVISORY.includes(k)).sort(),
    first_violations: first,
  };
  body.receipt_id = await sha256hex(canonical(body));
  return { passed, violations, receipt: body };
}

export async function injectAndCheck(q, faultSql, k, seed, checks, digestSql) {
  const sql = faultSql.replaceAll("{k}", String(k)).replaceAll("{seed}", String(seed));
  await q("BEGIN TRANSACTION");
  try {
    await q(sql);
    return await runGate(q, checks, digestSql);
  } finally {
    await q("ROLLBACK");
  }
}
