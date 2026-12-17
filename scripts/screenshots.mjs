// Screenshots of the demo for the README, taken in headless Chrome over the DevTools protocol.
// Usage: node scripts/screenshots.mjs [base_url]   (serve site/ first, e.g. python3 -m http.server 8765 -d site)
// Writes docs/img/*.png. The pages fill every number from site/data, so the images follow `make all`.
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const BASE = process.argv[2] || "http://localhost:8765";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const OUT = "docs/img";
mkdirSync(OUT, { recursive: true });
const profile = mkdtempSync(join(tmpdir(), "cg-shots-"));
const chrome = spawn(CHROME, ["--headless=new", "--remote-debugging-port=9334", `--user-data-dir=${profile}`,
  "--no-first-run", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let wsUrl;
for (let i = 0; i < 50 && !wsUrl; i++) {
  try { wsUrl = (await (await fetch("http://127.0.0.1:9334/json")).json()).find((t) => t.type === "page")?.webSocketDebuggerUrl; } catch {}
  if (!wsUrl) await sleep(200);
}
const ws = new WebSocket(wsUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0;
const pending = new Map();
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); } };
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
const waitFor = async (expr, ms = 60000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await ev(expr)) return; await sleep(250); } throw new Error("timed out: " + expr); };

async function open(path) {
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 2, mobile: false });
  await send("Page.navigate", { url: BASE + path });
  await sleep(2500);
  // the sticky header would paint over captures below the fold; the fault list shows in full
  await ev(`document.head.insertAdjacentHTML("beforeend",
    "<style>header.top{display:none!important} .faults{max-height:none!important;overflow:visible!important}</style>")`);
}

// Capture one element, with a margin, at 2x.
async function shot(selector, name, pad = 12) {
  await ev(`document.querySelector(${JSON.stringify(selector)}).scrollIntoView({block: "center"})`);
  await sleep(600);
  const r = await ev(`(() => { const b = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect();
    return {x: b.left + scrollX, y: b.top + scrollY, w: b.width, h: b.height}; })()`);
  const clip = { x: Math.max(0, r.x - pad), y: Math.max(0, r.y - pad), width: r.w + 2 * pad, height: r.h + 2 * pad, scale: 1 };
  const { result } = await send("Page.captureScreenshot", { format: "png", clip, captureBeyondViewport: true });
  writeFileSync(join(OUT, name), Buffer.from(result.data, "base64"));
  console.log(`${name}  ${Math.round(clip.width)}x${Math.round(clip.height)}`);
}

await send("Page.enable");
await send("Runtime.enable");

await open("/index.html");
await shot("section.hero", "hero.png", 0);
await waitFor(`!document.getElementById("run").disabled`);
await ev(`document.querySelector('input[name=fault][value="f02_duplicate_import"]').click()`);
await ev(`document.getElementById("match").textContent = ""; document.getElementById("run").click()`);
await waitFor(`document.getElementById("match").textContent.length > 0`);
await shot("#gate .body", "gate.png");
await shot("#year .body", "year.png");
await shot("#night .body", "night.png");
await shot("#fleet .body > figure", "fleet.png");

// The flow diagram: docs/img/flow.mmd drawn by Mermaid in the site's colours.
const flowPage = join(profile, "flow.html");
writeFileSync(flowPage, `<!doctype html><meta charset="utf-8"><body style="margin:0;background:#fdfcf7">
<pre class="mermaid" id="flow" style="display:inline-block;padding:24px">${readFileSync("docs/img/flow.mmd", "utf8")}</pre>
<script src="https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"></script>
<script>mermaid.initialize({startOnLoad: true, theme: "base", flowchart: {useMaxWidth: false, padding: 14}, fontFamily: "Helvetica, Arial, sans-serif", themeVariables: {
  primaryColor: "#eef3e6", primaryBorderColor: "#2f6f4e", primaryTextColor: "#123524", lineColor: "#2f6f4e", fontSize: "17px", edgeLabelBackground: "#fdfcf7"}});</script>`);
await send("Emulation.setDeviceMetricsOverride", { width: 1500, height: 700, deviceScaleFactor: 2, mobile: false });
await send("Page.navigate", { url: "file://" + flowPage });
await waitFor(`!!document.querySelector("#flow svg")`);
await shot("#flow", "flow.png", 0);

await open("/owner.html");
await shot("section.block:nth-of-type(2) .wrap", "owner.png");

ws.close();
chrome.kill();
