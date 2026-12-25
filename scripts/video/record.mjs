// Records the Recall Radar walkthrough as JPEG frames per scene, from the local demo site.
// usage: node record.mjs <url> <outdir> [--preview] [--only scene-id,scene-id]
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

// Needs playwright-core (npm i playwright-core) and a local Chrome; serve site/ first.
const require = createRequire(import.meta.url);
let chromium; try { ({ chromium } = require("playwright-core")); } catch { ({ chromium } = require("playwright")); }

const [url, outDir] = process.argv.slice(2);
const PREVIEW = process.argv.includes("--preview");
const onlyArg = process.argv.find((a) => a.startsWith("--only="));
const ONLY = onlyArg ? onlyArg.slice(7).split(",") : null;
const FPS = 30;

const OVERLAY_CSS = `
#rec-cursor{position:fixed;z-index:99999;left:0;top:0;width:22px;height:22px;pointer-events:none;transform:translate(-3px,-2px)}
#rec-cursor svg{width:22px;height:22px;filter:drop-shadow(0 1px 2px rgba(0,0,0,.35))}
#rec-click{position:fixed;z-index:99998;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;border:2px solid #215f9a;opacity:0;pointer-events:none}
#rec-cap{position:fixed;z-index:99997;left:50%;bottom:34px;transform:translateX(-50%);max-width:980px;width:max-content;
  background:rgba(22,24,29,.94);color:#fff;font:500 22px/1.35 Inter,system-ui,sans-serif;padding:14px 22px 14px 18px;border-radius:10px;
  display:flex;gap:14px;align-items:baseline;box-shadow:0 8px 30px rgba(0,0,0,.18);letter-spacing:-.005em}
#rec-cap b{font:600 13px/1 "JetBrains Mono",monospace;color:#7fb0e3;letter-spacing:.06em;white-space:nowrap}
#rec-cap:empty{display:none}
#rec-card{position:fixed;inset:0;z-index:99996;background:#fbfbfa;display:none;flex-direction:column;justify-content:center;padding:0 140px;color:#16181d}
#rec-card h1{font:650 64px/1.05 "Source Serif 4",Georgia,serif;margin:0 0 18px;letter-spacing:-.015em}
#rec-card p{font:400 24px/1.45 Inter,system-ui,sans-serif;color:#4a505c;max-width:900px;margin:0}
#rec-card .eb{font:600 15px Inter,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:#215f9a;margin-bottom:16px}
#rec-card .ft{position:absolute;left:140px;bottom:70px;font:500 16px "JetBrains Mono",monospace;color:#6b7280}
#rec-card .tag{display:inline-block;margin-top:26px;font:600 13px "JetBrains Mono",monospace;color:#9a5b00;border:1px solid #9a5b00;border-radius:5px;padding:5px 8px;letter-spacing:.06em}
`;

const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

class Rec {
  constructor(page, dir) { this.page = page; this.dir = dir; this.n = 0; this.x = 720; this.y = 420; }
  async frame() {
    if (this.dry) return;
    const f = path.join(this.dir, String(this.n++).padStart(5, "0") + ".jpg");
    await this.page.screenshot({ path: f, type: "jpeg", quality: 90 });
  }
  async still(name) { // preview keyframe
    if (!PREVIEW) return;
    await this.page.screenshot({ path: path.join(this.dir, name + ".jpg"), type: "jpeg", quality: 80 });
  }
  async hold(sec) {
    const n = Math.round(sec * FPS);
    if (this.dry) return;
    // the page is static while holding: write one screenshot and copy it
    const first = path.join(this.dir, String(this.n).padStart(5, "0") + ".jpg");
    await this.frame();
    for (let i = 1; i < n; i++) fs.copyFileSync(first, path.join(this.dir, String(this.n++).padStart(5, "0") + ".jpg"));
  }
  async cursor(x, y) {
    this.x = x; this.y = y;
    await this.page.evaluate(([x, y]) => { const c = document.getElementById("rec-cursor"); c.style.left = x + "px"; c.style.top = y + "px"; }, [x, y]);
    await this.page.mouse.move(x, y);
  }
  async box(sel) {
    const el = this.page.locator(sel).first();
    const b = await el.boundingBox();
    return { x: b.x + Math.min(b.width / 2, 60), y: b.y + b.height / 2 };
  }
  async moveTo(sel, sec = 0.8) {
    const t = await this.box(sel);
    const n = Math.round(sec * FPS), x0 = this.x, y0 = this.y;
    if (this.dry) return this.cursor(t.x, t.y);
    for (let i = 1; i <= n; i++) { const k = ease(i / n); await this.cursor(x0 + (t.x - x0) * k, y0 + (t.y - y0) * k); await this.frame(); }
  }
  async click(sel) {
    await this.moveTo(sel);
    await this.page.evaluate(([x, y]) => { const r = document.getElementById("rec-click"); r.style.left = x + "px"; r.style.top = y + "px"; r.style.opacity = 1; }, [this.x, this.y]);
    await this.page.mouse.click(this.x, this.y);
    await this.page.waitForTimeout(60);
    await this.hold(0.2);
    await this.page.evaluate(() => { document.getElementById("rec-click").style.opacity = 0; });
  }
  async type(text, sec) {
    const per = Math.max(1, Math.round((sec * FPS) / text.length));
    for (const ch of text) { await this.page.keyboard.type(ch); for (let i = 0; i < per; i++) await this.frame(); }
  }
  async caption(step, text) {
    await this.page.evaluate(([s, t]) => {
      const c = document.getElementById("rec-cap"); c.textContent = "";
      if (!t) return; const b = document.createElement("b"); b.textContent = s; c.append(b, document.createTextNode(t));
    }, [step, text]);
  }
  async card(html) {
    await this.page.evaluate((h) => { document.getElementById("rec-cursor").style.display = h ? "none" : ""; const c = document.getElementById("rec-card"); if (h) { c.innerHTML = h; c.style.display = "flex"; } else c.style.display = "none"; }, html);
  }
  async scrollTo(sel, sec = 1.0, off = 24) { // eased window scroll so the section's top sits near the top
    const y1 = await this.page.evaluate(([s, o]) => Math.max(0, document.querySelector(s).getBoundingClientRect().top + window.scrollY - o), [sel, off]);
    const y0 = await this.page.evaluate(() => window.scrollY), n = Math.round(sec * FPS);
    if (this.dry) return this.page.evaluate((y) => window.scrollTo(0, y), y1);
    for (let i = 1; i <= n; i++) { await this.page.evaluate((y) => window.scrollTo(0, y), y0 + (y1 - y0) * ease(i / n)); await this.frame(); }
  }
  async host(sel) { // move the overlay into a modal dialog (top layer) or back to body
    await this.page.evaluate((s) => { const h = s ? document.querySelector(s) : document.body; ["rec-click", "rec-cursor", "rec-cap", "rec-card"].forEach((id) => h.appendChild(document.getElementById(id))); }, sel);
  }
  async panelTo(id) {
    await this.page.evaluate((i) => { const s = document.querySelector(".ah-scroll"); s.scrollTop = document.getElementById(i).offsetTop - 60; }, id);
  }
  async focusWork() {
    this.windowY = await this.page.evaluate(() => document.querySelector(".work").getBoundingClientRect().top + window.scrollY - 14);
    await this.page.evaluate((y) => window.scrollTo(0, y), this.windowY);
  }
  async scrollIn(sel, target) {
    await this.page.evaluate(([s, t]) => { const el = document.querySelector(s); const tg = el.querySelector(t); el.scrollTop = tg.offsetTop - 12; }, [sel, target]);
  }
}

const N = 8;
const scenes = [
  { id: "01-title", run: async (r) => {
    await r.card(`<div class="eb">Automotive quality · public NHTSA data</div><h1>Recall Radar</h1>
      <p>Early warning of vehicle defects from public owner complaints, backtested against the recalls that were filed later.</p>
      <div><span class="tag">REAL PUBLIC DATA · PRODUCT DEMO</span></div>`);
    await r.still("title"); await r.hold(4.5); await r.card(null);
  } },
  { id: "02-kpis", run: async (r) => {
    await r.caption(`1 / ${N}`, "It reads all 1,981,724 owner complaints filed with NHTSA and every recall, refreshed from the public files.");
    await r.hold(2.8);
    await r.moveTo("#kpis > :first-child", 0.9);
    await r.caption(`1 / ${N}`, "Backtested 2015 to 2026: 19.3% of its alerts led to a recall within 36 months, against 14.4% for raw counts.");
    await r.still("kpis"); await r.hold(4.0);
  } },
  { id: "03-agents", run: async (r) => {
    await r.scrollTo("#h-agents", 1.1);
    await r.caption(`2 / ${N}`, "A run orchestrator starts nine agents. Each one says how it works: plain code, an ML model, or an LLM.");
    await r.moveTo('#agents-view .av-node[aria-label^="Model Trainer"]', 1.0);
    await r.still("agents"); await r.hold(3.6);
    await r.caption(`2 / ${N}`, "Select an agent and its trace opens in the side panel: every step it ran on the real data, and how long it took.");
    await r.click('#agents-view .av-node[aria-label^="Model Trainer"]'); await r.page.waitForTimeout(300);
    await r.still("agent-trace"); await r.hold(3.8);
  } },
  { id: "04-sdlc", run: async (r) => {
    await r.caption(`3 / ${N}`, "Six AI-SDLC agents built it, from requirements to security review, with a person approving each gate.");
    await r.click('.avtabs button[data-kind="sdlc"]'); await r.page.waitForTimeout(400);
    await r.still("sdlc"); await r.hold(4.0);
  } },
  { id: "05-score", run: async (r) => {
    await r.scrollTo("#h-score", 1.1);
    await r.caption(`4 / ${N}`, "The scorecard. Each year's model trained only on outcomes known before that year, so the test never sees the future.");
    await r.moveTo("#chart-precision", 0.9);
    await r.still("score"); await r.hold(4.6);
  } },
  { id: "06-watch", run: async (r) => {
    await r.scrollTo("#h-watch", 1.1);
    await r.caption(`5 / ${N}`, "The watchlist: new signals with no recall yet, scored the same way for every manufacturer. Signals, not findings.");
    await r.moveTo("#watch tbody tr:first-child td:first-child", 0.9);
    await r.still("watch"); await r.hold(4.2);
  } },
  { id: "07-brief", run: async (r) => {
    await r.click("#watch tbody tr:first-child"); await r.page.waitForTimeout(300);
    await r.host("#drawer");
    await r.caption(`6 / ${N}`, "Each signal gets a brief. Every claim cites the complaint numbers it rests on. Hover one to read it.");
    await r.moveTo("#d-evidence .cite", 1.0); await r.page.waitForTimeout(80);
    await r.still("brief"); await r.hold(4.4);
  } },
  { id: "08-decide", run: async (r) => {
    await r.caption(`7 / ${N}`, "Nothing decides itself. An engineer opens an investigation or dismisses it, and must give a reason.");
    await r.click('#drawer [data-decision="investigate"]'); await r.hold(0.4);
    await r.type("Rising crash share on one part; pull field returns", 2.4);
    await r.click("#d-save"); await r.page.waitForTimeout(200);
    if (!(await r.page.evaluate(() => document.getElementById("drawer").open))) await r.host(null);
    await r.still("decide"); await r.hold(2.6);
  } },
  { id: "09-panel", run: async (r) => {
    await r.host(null);
    await r.page.evaluate(() => { const d = document.getElementById("drawer"); if (d.open) d.close(); });
    await r.panelTo("ah-sec-evals");
    await r.caption(`8 / ${N}`, "Evals gate every release: beat the baseline, a confidence interval above zero, and a no-lookahead check.");
    await r.moveTo("#ah-sec-evals", 0.9); await r.still("evals"); await r.hold(4.4);
    await r.panelTo("ah-sec-guardrails");
    await r.caption(`8 / ${N}`, "Seven guardrails check every brief: redaction, citations, neutral language, and no safety determination.");
    await r.moveTo("#ah-sec-guardrails", 0.8); await r.still("guardrails"); await r.hold(4.2);
  } },
  { id: "10-end", run: async (r) => {
    await r.caption("", "");
    await r.card(`<div class="eb">Recall Radar</div><h1>Earlier signals. Cited evidence.<br>A person decides.</h1>
      <p>Python, a walk-forward gradient-boosted ranker, a brief writer that runs on Claude or offline as code, and a shared agent harness for traces, evals and guardrails. Public NHTSA data only.</p>
      <div class="ft">github.com/ankool/recall-radar · built by Ankur Sharma</div>`);
    await r.still("end"); await r.hold(4.5);
  } },
];
const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox", "--hide-scrollbars"] });
const ctx = await browser.newContext({ viewport: { width: 1440, height: 810 }, deviceScaleFactor: 4 / 3, reducedMotion: "reduce", colorScheme: "light", bypassCSP: true });
const page = await ctx.newPage();
await page.addInitScript(() => { try { localStorage.clear(); localStorage.setItem("ah-panel-v3", JSON.stringify({ open: false, sections: {} })); } catch {} });
await page.goto(url, { waitUntil: "networkidle" });
await page.addStyleTag({ content: OVERLAY_CSS });
await page.evaluate(() => {
  const c = document.createElement("div"); c.id = "rec-cursor";
  c.innerHTML = '<svg viewBox="0 0 24 24"><path d="M4 2l16 10-7 1.5L9.5 21z" fill="#16181d" stroke="#fff" stroke-width="1.5" stroke-linejoin="round"/></svg>';
  const k = document.createElement("div"); k.id = "rec-click";
  const cap = document.createElement("div"); cap.id = "rec-cap";
  const card = document.createElement("div"); card.id = "rec-card";
  document.body.append(k, c, cap, card);
});
if (await page.evaluate(() => document.body.classList.contains("ah-open"))) await page.keyboard.press("[");
await page.evaluate(() => document.fonts.ready);

fs.mkdirSync(outDir, { recursive: true });
const rec = new Rec(page, outDir);
await rec.cursor(760, 470);
for (const s of scenes) {
  const dir = path.join(outDir, s.id);
  rec.dir = PREVIEW ? outDir : dir; rec.n = 0;
  const skip = Boolean(ONLY && !ONLY.includes(s.id));
  rec.dry = PREVIEW || skip;
  if (!PREVIEW && !skip) { fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(dir, { recursive: true }); }
  await s.run(rec);
  console.log(s.id, PREVIEW ? "preview" : `${rec.n} frames`);
}
await browser.close();
