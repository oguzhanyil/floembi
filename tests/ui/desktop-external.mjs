// Desktop dış değişikliği alır: dosya Floem MCP ile (python -m floem_bi.mcp --yazma) kaydedilince açık pencere
// kaydedilmemiş değişiklik yoksa son hâli kendiliğinden açar, varsa kullanıcıya sorar; kayıt dış değişikliği ezmez.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";

const { _electron } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const [input, isolated] = process.argv.slice(2);
const shots = process.env.FLOEM_SHOTS;
const python = process.env.FLOEM_PYTHON || resolve(".venv/Scripts/python.exe");

/** Floem MCP sunucusunu dış istemci gibi başlatır, araçları sırayla çağırır ve sonuçları döndürür. */
function mcp(...calls) {
  const messages = [
    { jsonrpc: "2.0", id: 0, method: "initialize", params: { protocolVersion: "2025-11-25", capabilities: {}, clientInfo: { name: "kabul", version: "0" } } },
    ...calls.map(([name, args], i) => ({ jsonrpc: "2.0", id: i + 1, method: "tools/call", params: { name, arguments: args } })),
  ];
  const run = spawnSync(python, ["-m", "floem_bi.mcp", "--dosya", input, "--yazma",
    "--denetim", join(isolated, "denetim.jsonl"), "--yedek", join(isolated, "yedek")], {
    input: messages.map((m) => JSON.stringify(m)).join("\n") + "\n", encoding: "utf-8", timeout: 60000,
    env: { ...process.env, PYTHONPATH: resolve("src") },
  });
  assert.equal(run.status, 0, run.stderr);
  const out = run.stdout.trim().split("\n").map((l) => JSON.parse(l)).filter((r) => r.id > 0);
  for (const r of out) assert.equal(r.result.isError, false, r.result.content[0].text);
  return out.map((r) => r.result.structuredContent);
}

const env = { ...process.env, APPDATA: isolated, LOCALAPPDATA: isolated, FLOEM_DEV_URL: "" };
delete env.ELECTRON_RUN_AS_NODE;
const app = await _electron.launch({ timeout: 25000, executablePath: resolve("node_modules/electron/dist/electron.exe"),
  args: ["--user-data-dir=" + join(isolated, "profile"), resolve("apps/desktop"), input], env });
let page;
const errors = [];
const shot = async (name) => {
  if (!shots) return;
  mkdirSync(shots, { recursive: true });
  await page.screenshot({ path: join(shots, name), mask: [page.locator(".doc-path")], maskColor: "#101A2C" });
};
try {
  page = await app.firstWindow({ timeout: 25000 });
  page.setDefaultTimeout(15000);
  page.on("pageerror", (e) => errors.push(e.message));
  await page.getByTitle("Yeni FDX ölçüsü (formül çubuğu)").waitFor();
  const dirty = page.locator(".titlebar .dirty");
  const tabs = page.locator(".page-tabs .page-tab:not(.add)");
  const bar = page.locator(".external-bar[role=alert]");
  const pageTab = (name) => page.locator(".page-tabs").getByText(name, { exact: true });

  // 1) Kaydedilmemiş değişiklik yok: MCP'nin yazdığı sayfa ve ölçü kendiliğinden gelir.
  mcp(["olcu_ekle", { tablo: "INV1", ad: "MCP satır toplamı", ifade: "SUM(INV1[LineTotal])", bicim: "#,0.00" }],
    ["sayfa_ekle", { baslik: "MCP sayfası", gorseller: [{ tur: "bar", kategori: ["OCRD[CardName]"], degerler: ["MCP satır toplamı"] }] }]);
  await page.getByText(/son hâli açıldı/).waitFor();
  await pageTab("MCP sayfası").waitFor();
  assert.equal(await dirty.count(), 0);
  await pageTab("MCP sayfası").click();
  await page.locator(".visual-head").first().waitFor();
  await shot("dis-degisiklik-yuklendi.png");

  // 2) Kaydedilmemiş değişiklik var: kullanıcıya sorulur; "Benimkini koru" sonraki kaydı onaylar.
  await page.getByTitle("Yeni sayfa").click();
  await dirty.waitFor();
  mcp(["olcu_ekle", { tablo: "INV1", ad: "İkinci MCP ölçüsü", ifade: "SUM(INV1[Quantity])" }]);
  await bar.waitFor();
  assert.match(await bar.innerText(), /Floem dışında/);
  await shot("dis-degisiklik-soru.png");
  await bar.getByRole("button", { name: "Benimkini koru" }).click();
  await bar.waitFor({ state: "detached" });
  await page.waitForTimeout(2500);                       // yoklama aynı dış sürümü yeniden sormaz
  assert.equal(await bar.count(), 0);
  await page.keyboard.press("Control+s");
  await dirty.waitFor({ state: "detached" });
  assert.equal(await page.locator(".floating-error").count(), 0);
  let [schema] = mcp(["model_semasi", { tablo: "INV1" }]);
  let names = schema.tablolar[0].olculer.map((m) => m.ad);
  assert(names.includes("MCP satır toplamı") && !names.includes("İkinci MCP ölçüsü"), names.join(", "));

  // 3) "Dış değişikliği al": yerel değişiklik atılır, dosyanın son hâli açılır.
  const count = await tabs.count();
  await page.getByTitle("Yeni sayfa").click();
  await dirty.waitFor();
  mcp(["sayfa_ekle", { baslik: "Üçüncü", gorseller: [{ tur: "card", degerler: ["MCP satır toplamı"] }] }]);
  await bar.waitFor();
  await bar.getByRole("button", { name: "Dış değişikliği al" }).click();
  await pageTab("Üçüncü").waitFor();
  assert.equal(await dirty.count(), 0);
  assert.equal(await tabs.count(), count + 1);         // yerel boş sayfa gitti, MCP'nin sayfası geldi

  // 4) Yoklama dış değişikliği görmeden kullanıcı kaydederse kayıt reddedilir ve kullanıcıya sorulur. Yoklamanın
  // önce davranmaması için /document/disk yanıtı kayıt isteğine kadar "değişmedi" olarak döner.
  let saved = false;
  await page.route("**/document/save", (route) => { saved = true; return route.continue(); });
  await page.route("**/document/disk", async (route) => {
    const response = await route.fetch();
    await route.fulfill(saved ? { response } : { response, json: { ...(await response.json()), changed: false } });
  });
  await page.getByTitle("Yeni sayfa").click();
  await dirty.waitFor();
  mcp(["olcu_ekle", { tablo: "INV1", ad: "Dördüncü", ifade: "SUM(INV1[Quantity])" }]);
  await page.keyboard.press("Control+s");
  await bar.waitFor();
  await page.unroute("**/document/save");
  await page.unroute("**/document/disk");
  assert.match(await bar.innerText(), /Kaydedilmedi/);
  await shot("dis-degisiklik-kayit.png");
  await bar.getByRole("button", { name: "Benimkiyle üzerine yaz" }).click();
  await dirty.waitFor({ state: "detached" });
  assert.equal(await bar.count(), 0);
  [schema] = mcp(["model_semasi", { tablo: "INV1" }]);
  names = schema.tablolar[0].olculer.map((m) => m.ad);
  assert(!names.includes("Dördüncü"), names.join(", "));
  assert.deepEqual(errors, []);
} catch (e) {
  console.error(e);
  console.error("Desktop dış değişiklik kabulü", errors, await page?.locator("body").innerText({ timeout: 2000 }).then((s) => s.slice(-1400)).catch(() => ""));
  await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.show()).catch(() => {});
  await Promise.race([shot("dis-degisiklik-hata.png").catch(() => {}), new Promise((r) => setTimeout(r, 5000))]);
  process.exitCode = 1;
} finally {
  // Kaydedilmemiş değişiklik sorusu kapanışı bekletirse süreç sınırlı süre sonra kapatılır.
  const child = app.process();
  await Promise.race([app.close().catch(() => {}), new Promise((r) => setTimeout(r, 8000))]);
  if (child.exitCode === null) child.kill();
  process.exit();
}
