// node tests/ui/run-powerbi-desktop.mjs; gerçek servis/worker ve üretim App.
import { build } from "vite";
import react from "@vitejs/plugin-react";
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { existsSync } from "node:fs";
import { mkdtemp, readFile, writeFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve, relative, isAbsolute } from "node:path";
import assert from "node:assert/strict";
import { testRibbon } from "./ribbon-smoke.mjs";
import { testPowerBiAppearance } from "./powerbi-appearance-smoke.mjs";
import { testPrintForms } from "./print-form-smoke.mjs";
import { testPaged } from "./paged-smoke.mjs";

const root = resolve(import.meta.dirname, "../..");
const dir = await mkdtemp(join(tmpdir(), "floem-powerbi-test-"));
const browser = process.env.FLOEM_TEST_BROWSER || ["C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Google/Chrome/Application/chrome.exe"].find(existsSync);
assert(browser, "Chromium bulunamadı");
const delay = (ms) => new Promise(done => setTimeout(done, ms));
let service, child, server, ws;
let activeApi = 0;
const transportErrors = [];
try {
  service = spawn(join(root, ".venv/Scripts/python.exe"), [join(root, "tests/ui/powerbi-desktop-service.py"), dir], { cwd: root, windowsHide: true, stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
  let lines = "", errors = "";
  service.stdout.on("data", b => { lines += b; }); service.stderr.on("data", b => { errors += b; });
  for (let i = 0; i < 150 && !lines.includes("\n") && service.exitCode === null; i++) await delay(100);
  assert(lines.includes("\n"), `Test servisi açılmadı: ${errors}`);
  const port = JSON.parse(lines.split("\n")[0]).port;
  await build({ root, configFile: false, plugins: [react()], logLevel: "warn", define: { "process.env.NODE_ENV": '"development"' }, build: { target: "esnext", outDir: dir, emptyOutDir: false, minify: false, lib: { entry: join(root, "tests/ui/powerbi-desktop.tsx"), formats: ["es"], fileName: () => "app.js", cssFileName: "app" } } });
  await writeFile(join(dir, "index.html"), '<!doctype html><html lang="tr"><meta charset="utf-8"><link rel="icon" href="data:,"><link rel="stylesheet" href="/app.css"><div id="root"></div><script type="module" src="/app.js"></script></html>');
  server = createServer(async (req, res) => {
    if (req.url.startsWith("/api/") || req.headers["x-floem-token"]) {
      activeApi++;
      try {
        const chunks = []; for await (const chunk of req) chunks.push(chunk);
        const response = await fetch(`http://127.0.0.1:${port}${req.url.startsWith("/api/") ? req.url.slice(4) : req.url}`, { method: req.method, headers: { "X-Floem-Token": req.headers["x-floem-token"] || "", "Content-Type": "application/json" }, body: ["GET", "HEAD"].includes(req.method) ? undefined : Buffer.concat(chunks) });
        res.writeHead(response.status, { "Content-Type": response.headers.get("Content-Type") || "application/json" }); res.end(Buffer.from(await response.arrayBuffer()));
      } catch (error) {
        transportErrors.push(`${req.url}: ${error.cause?.code ?? error.message}`);
        if (!res.headersSent) res.writeHead(502);
        res.end();
      } finally { activeApi--; }
      return;
    }
    const name = req.url === "/" ? "index.html" : req.url.slice(1);
    if (!/^[\w.-]+\.(html|m?js|css|ttf|woff2?)$/.test(name) || !existsSync(join(dir, name))) { res.writeHead(404).end(); return; }
    res.setHeader("Content-Type", name.endsWith("js") ? "text/javascript" : name.endsWith("css") ? "text/css" : "text/html"); res.end(await readFile(join(dir, name)));
  });
  await new Promise(done => server.listen(0, "127.0.0.1", done));
  child = spawn(browser, ["--headless=new", "--disable-gpu", "--no-first-run", "--remote-debugging-port=0", `--user-data-dir=${join(dir, "profile")}`, "about:blank"], { windowsHide: true, stdio: "ignore" });
  const activePort = join(dir, "profile/DevToolsActivePort");
  for (let i = 0; i < 150 && !existsSync(activePort); i++) await delay(100);
  const browserPort = (await readFile(activePort, "utf8")).split("\n")[0];
  const targets = await (await fetch(`http://127.0.0.1:${browserPort}/json/list`)).json();
  ws = new WebSocket(targets.find(t => t.type === "page").webSocketDebuggerUrl);
  await new Promise(done => ws.addEventListener("open", done, { once: true }));
  let id = 0; const pending = new Map(), browserErrors = [];
  ws.addEventListener("message", ({ data }) => { const m = JSON.parse(data); if (m.id) { pending.get(m.id)?.(m); pending.delete(m.id); } if (m.method === "Runtime.exceptionThrown") browserErrors.push(m.params.exceptionDetails.exception?.description); if (m.method === "Log.entryAdded" && m.params.entry.level === "error" && !/\/(api\/|document\/open)/.test(m.params.entry.url || "")) browserErrors.push(m.params.entry.text + " " + m.params.entry.url); });
  const call = (method, params = {}) => new Promise((done, reject) => { const key = ++id; const timer = setTimeout(() => reject(Error(`CDP ${method} zaman aşımı`)), 15000); pending.set(key, m => { clearTimeout(timer); m.error ? reject(Error(JSON.stringify(m.error))) : done(m.result); }); ws.send(JSON.stringify({ id: key, method, params })); });
  const evaluate = async expression => { const r = await call("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true }); if (r.exceptionDetails) throw Error(r.exceptionDetails.exception?.description); return r.result.value; };
  const waitFor = async expression => { for (let i = 0; i < 200; i++) { if (await evaluate(`Boolean(${expression})`)) return; await delay(100); } throw Error(`Koşul sağlanmadı: ${expression}\n${browserErrors.join("\n")}\n${await evaluate('document.body?.innerText.slice(0,1200)')}`); };
  await call("Runtime.enable"); await call("Log.enable"); await call("Page.navigate", { url: `http://127.0.0.1:${server.address().port}` });
  await waitFor(`document.querySelector('.ribbon-btn[title="Ctrl+O"]') && window.fixture`);
  if (process.env.FLOEM_UI_GATEWAY_SETTINGS === "1") {
    const { testGatewaySettings } = await import("./gateway-settings-smoke.mjs");
    await testGatewaySettings({ evaluate, waitFor, call });
  }
  await evaluate(`document.querySelector('button[title="Belge Tasarımcısı"]').click()`);
  await waitFor(`document.querySelector('.pg-toolbar [role="combobox"][aria-label="Belge tasarımı"]')`);
  assert(await evaluate("document.querySelector('.ribbon').getBoundingClientRect().height < 70"));
  const openNew = () => evaluate(`document.querySelector('.pg-toolbar [aria-haspopup="dialog"]').click()`);
  await openNew();
  await waitFor("document.querySelector('.pg-new-dialog:modal')");
  await evaluate("document.querySelector('.pg-new-dialog button[type=button]').click()");
  assert(!await evaluate("document.querySelector('.pg-work, .pg-new-dialog[open]')"));
  await openNew();
  await evaluate("document.querySelector('.pg-new-dialog button[type=submit]').click()");
  await waitFor(`document.querySelector('.design-picker input')?.value && document.querySelector('.pg-work')`);
  assert.deepEqual(await evaluate("Array.from(document.querySelectorAll('.pg-toolbar button')).slice(0,2).map(b=>b.ariaLabel)"), ["Tasarım", "Baskı önizleme"]);
  const tool = name => evaluate(`document.querySelector('.pg-toolbar button[aria-label="${name}"]').click()`);
  await tool("Raporu kopyala");
  const selection = "document.querySelector('.design-picker input').value";
  await waitFor(selection + ".includes('kopyası')");
  await tool("Geri al"); await waitFor("!" + selection + ".includes('kopyası')");
  await tool("Yinele"); await waitFor(selection + ".includes('kopyası')");
  await tool("Baskı önizleme"); await waitFor("document.querySelector('.paged-paper')");
  await tool("Tasarım"); await waitFor("document.querySelector('.pg-work')");
  await evaluate(`document.querySelector('button[title="Rapor görünümü"]').click()`);
  console.log("PASS: Dar ribbon, başlıkta rapor seçimi, kopyalama, geri al/yinele ve baskı önizleme.");
  const open = async key => { await evaluate(`window.nextPath=window.fixture[${JSON.stringify(key)}]; document.querySelector('.ribbon-btn[title="Ctrl+O"]').click()`); await waitFor(`document.querySelector('[aria-label="Dosya açılıyor"]')`); await waitFor(`!document.querySelector('[aria-label="Dosya açılıyor"]')`); };
  if (await evaluate("!!window.fixture.pbix")) {
    await open("pbix"); await waitFor('document.querySelector(".v-card-value")?.textContent === "45"');
    assert.match(await evaluate('document.querySelector(".import-audit-control").textContent'), /9 satır/);
    await evaluate(`document.querySelector('button[title="Tablo görünümü"]').click()`);
    await waitFor('document.querySelector(".dv-status")?.textContent.includes("6 satır") && document.querySelectorAll(".dv-row").length === 6');
    await evaluate(`document.querySelector('.ribbon-btn[title="Ctrl+S"]').click()`);
    await waitFor('document.querySelector(".doc-path")?.textContent.endsWith("Saved.floem") && !document.querySelector(".dirty")');
    console.log("PASS: Gerçek PBIX gömülü veri → kart 45, tablo 6 satır, toplam 9 satır, .floem kaydı.");
  } else console.log("SKIP: Açık PBIX korpusu yok; gerçek veri UI kontrolü atlandı.");
  const title = await evaluate('document.querySelector(".doc").textContent');
  await open("broken"); await waitFor('document.querySelector(".error-box")');
  assert.equal(await evaluate('document.querySelector(".doc").textContent'), title);
  await evaluate(`document.querySelector('button[title="Rapor görünümü"]').click()`);
  await open("project"); await waitFor('document.querySelector(".doc").textContent.includes("Project")');
  assert.match(await evaluate('document.querySelector(".import-audit-control").textContent'), /Veri kopyası alınamadı/);
  await evaluate('document.querySelector(".import-audit-control button").click()');
  await waitFor('document.querySelector(".import-audit-dialog[open]")');
  assert.match(await evaluate('document.querySelector(".import-audit-dialog").textContent'), /1 özgün ölçü.*0 satır alındı.*Yerel veri kopyası yok/s);
  await evaluate('document.querySelector(".import-audit-dialog header button").click()');
  await open("text"); await waitFor('document.querySelector(".v-text")?.textContent.includes("Verisiz rapor da açılır")');
  const rich = await evaluate(`[...document.querySelectorAll(".v-text span")].map(s => [s.textContent, getComputedStyle(s).fontWeight, getComputedStyle(s).fontStyle, getComputedStyle(s).color])`);
  assert.equal(rich[0][1], "700"); assert.equal(rich[1][2], "italic"); assert.equal(rich[1][3], "rgb(22, 77, 130)");
  assert.equal(await evaluate('(async()=> (await (await fetch("/api/verify")).json()).sourceUnchanged)()'), true);
  const textVisual = '.page [data-visual-id]:has(.v-text)';
  await evaluate(`document.querySelector(${JSON.stringify(textVisual)}).focus()`);
  for (const key of ["Enter","Escape","Enter"]) {
    await call("Input.dispatchKeyEvent",{type:"keyDown",key});
    await call("Input.dispatchKeyEvent",{type:"keyUp",key});
    await waitFor(`document.querySelectorAll(".page .visual.selected").length === ${key==="Escape"?0:1}`);
  }
  await evaluate('document.querySelector(".page").dispatchEvent(new PointerEvent("pointerdown",{bubbles:true}))');
  await waitFor('!document.querySelector(".page .visual.selected")');
  await evaluate('document.querySelector(\'[aria-label="İzleyici modu"]\').click()');
  await waitFor('document.querySelector(".page .visual.preview") && !document.querySelector(".page .visual-resize")');
  await evaluate('document.querySelector(\'[aria-label="İzleyici modu"]\').click()');
  await testRibbon({ call, evaluate, waitFor, open });
  await testPowerBiAppearance({ evaluate, waitFor, open });
  if (process.env.FLOEM_UI_PAGED_DEMO) {
    await testPaged({call,evaluate,waitFor,open,dir,source:resolve(process.env.FLOEM_UI_PAGED_DEMO),output:process.env.FLOEM_UI_PAGED_OUTPUT});
  }
  if (process.env.FLOEM_UI_PRINT_DEMO) {
    await testPrintForms({ call, evaluate, waitFor, open, dir, source: resolve(process.env.FLOEM_UI_PRINT_DEMO),
      outputs: process.env.FLOEM_UI_PRINT_OUTPUT });
  }
  if (process.env.FLOEM_UI_CARD_REPORT) {
    const report = resolve(process.env.FLOEM_UI_CARD_REPORT);
    assert(existsSync(report), "Kartlı kabul raporu bulunamadı");
    await evaluate(`window.fixture.localCardReport=${JSON.stringify(report)}`);
    await open("localCardReport");
    if (process.env.FLOEM_UI_CARD_PAGE) {
      const tab = `[...document.querySelectorAll(".page-tabs .page-tab")].find(e => e.textContent.trim() === ${JSON.stringify(process.env.FLOEM_UI_CARD_PAGE)})`;
      await waitFor(tab); await evaluate(`${tab}.click()`);
    }
    await waitFor(`[...document.querySelectorAll(".v-card-value")].some(e => /[0-9]/.test(e.textContent))`);
    assert.equal(await evaluate('document.querySelector(".import-audit-control")?.textContent.includes("Gömülü veri")'), true);
    for (let attempt = 0; attempt < 600 && activeApi; attempt++) await delay(200);
    assert.equal(activeApi, 0, "Görsel sorguları tamamlanmadı");
    assert.deepEqual(transportErrors, [], `Test servisi çıkış kodu ${service.exitCode}. ${errors.slice(-1500)}`);
    assert.deepEqual(await evaluate('[...document.querySelectorAll(".page .v-error")].map(e => e.textContent)'), []);
    console.log("PASS: Yerel kabul dosyası Desktop Aç yolundan açıldı, kaynak satır sayısı ve hesaplanan kart ekranda.");
  }
  assert.deepEqual(browserErrors, []);
  console.log("PASS: Hatalı dosyada eski rapor korundu; PBIP özgün model/boş veri bildirimi; tablosuz metin raporu; kaynaklar değişmedi, tarayıcı çökmedi.");
  await call("Browser.close");
} finally {
  ws?.close(); child?.kill();
  // Büyük raporlarda ilk karttan sonra diğer görsellerin sorguları sürer.
  // Devam eden istekleri yanıtlarken test servisini kapatma.
  if (server?.listening) await new Promise(done => server.close(done));
  service?.kill();
  const rel = relative(resolve(tmpdir()), resolve(dir));
  if (rel.startsWith("floem-powerbi-test-") && !rel.includes("..") && !isAbsolute(rel)) await rm(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }).catch(() => {});
}
