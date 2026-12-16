// Cross-engine parity: the browser engine (DuckDB-WASM, run here under Node) must produce the same
// G1 receipts as Python for the clean demo ledger and for every fault. Exit 0 only if all match.
import { createRequire } from "node:module";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { webcrypto } from "node:crypto";
import { runGate, injectAndCheck } from "../../site/js/gate.js";

if (!globalThis.crypto) globalThis.crypto = webcrypto;
const require = createRequire(import.meta.url);
const duckdb = require("@duckdb/duckdb-wasm/dist/duckdb-node-blocking.cjs");
const dist = path.dirname(require.resolve("@duckdb/duckdb-wasm/dist/duckdb-node-blocking.cjs"));
const db = await duckdb.createDuckDB(
  {
    mvp: { mainModule: path.join(dist, "duckdb-mvp.wasm"), mainWorker: path.join(dist, "duckdb-node-mvp.worker.cjs") },
    eh: { mainModule: path.join(dist, "duckdb-eh.wasm"), mainWorker: path.join(dist, "duckdb-node-eh.worker.cjs") },
  },
  new duckdb.ConsoleLogger(duckdb.LogLevel.WARNING),
  duckdb.NODE_RUNTIME,
);
await db.instantiate();
const conn = db.connect();
const q = async (sql) => conn.query(sql).toArray().map((r) => r.toJSON());

const site = path.resolve("site");
const manifest = JSON.parse(readFileSync(path.join(site, "data/manifest.json"), "utf8"));
const checks = {};
for (const f of readdirSync(path.join(site, "sql/checks")).sort()) checks[f.replace(/\.sql$/, "")] = readFileSync(path.join(site, "sql/checks", f), "utf8");
const digestSql = readFileSync(path.join(site, "sql/digest.sql"), "utf8");
let bad = 0, total = 0;
for (const biz of manifest.businesses) {
  const dir = path.join(site, "data", biz.id);
  for (const t of biz.tables) await q(`CREATE TABLE ${t} AS SELECT * FROM read_parquet('${path.join(dir, t + ".parquet")}')`);
  const expected = JSON.parse(readFileSync(path.join(dir, "expected.json"), "utf8"));
  const cases = [["clean", null], ...readdirSync(path.join(site, "sql/faults")).sort().map((f) => [f.replace(/\.sql$/, ""), f])];
  for (const [name, file] of cases) {
    const got = file
      ? await injectAndCheck(q, readFileSync(path.join(site, "sql/faults", file), "utf8"), 3, 1, checks, digestSql)
      : await runGate(q, checks, digestSql);
    const want = expected[name];
    total++;
    if (got.receipt.receipt_id !== want.receipt_id) {
      bad++;
      console.log(`MISMATCH ${biz.id} ${name}`);
      for (const k of Object.keys(want)) if (JSON.stringify(got.receipt[k]) !== JSON.stringify(want[k])) console.log(`  ${k}: wasm ${JSON.stringify(got.receipt[k]).slice(0, 160)} | py ${JSON.stringify(want[k]).slice(0, 160)}`);
    }
  }
}
console.log(`parity: ${total - bad}/${total} receipts identical across engines`);
writeFileSync("reports/parity.json", JSON.stringify({ identical: total - bad, total }) + "\n");
process.exit(bad ? 1 : 0);
