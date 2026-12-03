import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const fixture = JSON.parse(readFileSync(0, "utf8"));
const browser = await chromium.launch({ executablePath: process.env.FLOEM_TEST_BROWSER, headless: true });
const desktop = await browser.newPage();
desktop.setDefaultTimeout(10000);
let activePage = desktop;
const name = "Cari kart önizleme";
try {
  await desktop.addInitScript(({ desktop, token }) => {
    window.floem = { getConfig: async () => ({ baseUrl: desktop, token }), setDocState() {}, onSaveAndClose() {} };
  }, fixture);
  await desktop.goto(fixture.desktop + "/ui/");
  await desktop.getByTitle(/Floem Query düzenleyicisi/).first().click();
  const editor = desktop.getByRole("dialog", { name: "Floem Query düzenleyicisi" });
  await editor.getByRole("button", { name: /SQL dönüşümü/ }).click();
  const sql = desktop.getByRole("dialog", { name: "SQL dönüşümü", exact: true });
  const code = sql.getByRole("textbox", { name: /DuckDB sorgusu/ });
  await code.focus();
  await desktop.keyboard.press("Control+a");
  await desktop.keyboard.insertText("SELECT *, SlpCode * 10 AS Puan FROM input");
  await sql.getByRole("button", { name: "Doğrula ve önizle" }).click();
  await sql.getByRole("cell", { name: "20", exact: true }).waitFor();
  await sql.getByRole("button", { name: "Uygula", exact: true }).click();
  await editor.getByRole("button", { name: "Kapat ve uygula" }).click();
  await editor.getByRole("button", { name: "Tamam", exact: true }).click();
  await editor.waitFor({ state: "hidden" });
  await desktop.getByRole("button", { name: /Yayımla/ }).first().click();
  const dialog = desktop.getByRole("dialog");
  await dialog.getByLabel("Yayın türü").selectOption("prepared");
  await dialog.getByLabel("Sunucu", { exact: true }).fill(fixture.web);
  await dialog.getByLabel("E-posta").fill(fixture.email);
  await dialog.getByLabel("Şifre").fill(fixture.password);
  await dialog.getByRole("button", { name: "Oturum aç" }).click();
  await dialog.getByLabel("Ad", { exact: true }).fill(name);
  await dialog.getByRole("button", { name: "Veri kümesini yayımla", exact: true }).click();
  await dialog.getByRole("link", { name: "Veri kümesini aç" }).waitFor();
  await dialog.getByRole("button", { name: "Kapat", exact: true }).last().click();
  await desktop.getByRole("button", { name: /Yayımla/ }).first().click();
  await dialog.getByLabel("Yayın türü").selectOption("prepared");
  const target = dialog.getByRole("combobox", { name: /^Veri kümesi/ });
  const existing = target.locator("option").filter({ hasText: name });
  await existing.waitFor({ state: "attached" });
  await target.selectOption(await existing.getAttribute("value"));
  await dialog.getByRole("button", { name: "Yeni sürümü yayımla" }).click();
  await dialog.getByText(/Sürüm 2/).waitFor();

  const modelName = "Cari anlam modeli";
  const reports = ["Cari kart özeti", "Cari kart ayrıntısı"];
  for (const [index, reportName] of reports.entries()) {
    await dialog.getByRole("button", { name: "Kapat", exact: true }).last().click();
    await desktop.getByRole("button", { name: /Yayımla/ }).first().click();
    await dialog.getByLabel("Yayın türü").selectOption("linked");
    if (index === 0) {
      await dialog.getByLabel("Model adı").fill(modelName);
    } else {
      const models = dialog.getByRole("combobox", { name: /^Anlam modeli/ });
      const model = models.locator("option").filter({ hasText: modelName });
      await model.waitFor({ state: "attached" });
      await models.selectOption(await model.getAttribute("value"));
    }
    await dialog.getByLabel("Rapor adı", { exact: true }).fill(reportName);
    await dialog.getByRole("button", { name: "Tablo ve sütun eşleşmesini doğrula" }).click();
    await dialog.getByText("Veri v2 ile uyumlu").waitFor();
    await dialog.getByRole("button", { name: "Bağlı raporu yayımla" }).click();
    await dialog.getByRole("link", { name: "Raporu aç" }).waitFor();
  }

  const web = await browser.newPage();
  activePage = web;
  web.setDefaultTimeout(10000);
  await web.goto(fixture.web + "/workspaces/1");
  await web.getByLabel("E-posta", { exact: true }).fill(fixture.email);
  await web.getByLabel("Şifre", { exact: true }).fill(fixture.password);
  await web.getByRole("button", { name: "Oturum aç" }).click();
  await web.getByRole("row").filter({ hasText: "Hazırlanmış veri kümesi" }).getByRole("link", { name, exact: true }).click();
  await web.getByRole("heading", { name, exact: true }).waitFor();
  await web.getByRole("button",{name:"Bağlı modeller",exact:true}).click();
  const linked = web.getByRole("listitem").filter({ has: web.getByText(modelName, { exact: true }) });
  for (const report of reports) await linked.getByRole("link", { name: report, exact: true }).waitFor();
  await web.getByRole("button",{name:"Önizleme",exact:true}).click();
  await web.getByRole("combobox", { name: /^Sürüm/ }).selectOption("1");
  await web.getByText("Sürüm yönetimi",{exact:true}).click();
  await web.getByRole("button", { name: "Sürümü sabitle" }).click();
  await web.getByRole("button", { name: "Sabitlemeyi kaldır" }).waitFor();
  await web.getByRole("button", { name: "İlk 25 satırı önizle" }).click();
  await web.getByRole("cell", { name: "Anadolu Gıda" }).waitFor();
  await web.getByRole("cell", { name: "20", exact: true }).waitFor();
  assert.equal(await web.getByRole("button", { name: "Sürümü temizle" }).count(), 0);

  await web.getByRole("button",{name:"Kalite",exact:true}).click();
  await web.getByRole("button", { name: "Kural ekle" }).click();
  await web.getByRole("combobox", { name: /^Kural türü/ }).selectOption("min_rows");
  await web.getByLabel("Açıklama", {exact: true}).fill("En az üç cari kart");
  await web.getByLabel("En az satır").fill("3");
  await web.getByRole("button", {name: "Kuralı kaydet"}).click();
  await web.getByText(/Kural sürümü v1 · 1 kural/).waitFor();

  async function publishAgain() {
    activePage = desktop;
    await desktop.getByRole("button", { name: /Yayımla/ }).first().click();
    await dialog.getByLabel("Yayın türü").selectOption("prepared");
    await existing.waitFor({ state: "attached" });
    await target.selectOption(await existing.getAttribute("value"));
    await dialog.getByRole("button", { name: "Yeni sürümü yayımla" }).click();
  }
  await dialog.getByRole("button", { name: "Kapat", exact: true }).last().click();
  await publishAgain();
  await dialog.getByText(/Kritik kalite kuralı başarısız/).waitFor();
  await dialog.getByRole("button", { name: "İptal", exact: true }).click();
  activePage = web;
  await web.getByRole("button",{name:"Özet",exact:true}).click();
  await web.getByRole("button", { name: "Durumu yenile" }).click();
  await web.getByText(/Son deneme · #\d+ · Başarısız/).waitFor();
  await web.getByText(/Güncel veri sürümü v2/).waitFor();
  await web.getByRole("button",{name:"Yenileme geçmişi",exact:true}).click();
  await web.getByRole("row").filter({hasText:"Başarısız"}).getByRole("button").click();
  await web.getByText("En az üç cari kart · Kritik · Başarısız").click();
  await web.getByText("Eksik satır · 1").waitFor();
  await web.getByRole("button",{name:"Kalite",exact:true}).click();
  await web.getByRole("button", {name:"Düzenle", exact:true}).click();
  await web.getByRole("combobox", {name:/^Seviye/}).selectOption("warning");
  await web.getByRole("button", {name:"Kuralı kaydet"}).click();
  await web.getByText(/Kural sürümü v2 · 1 kural/).waitFor();
  await publishAgain();
  await dialog.getByText(/Kalite uyarısı var/).waitFor();
  activePage = web;
  await web.getByRole("button",{name:"Özet",exact:true}).click();
  await web.getByRole("button", { name: "Durumu yenile" }).click();
  await web.getByText(/Güncel veri sürümü v3 · Kalite: Uyarılı/).waitFor();
} catch (error) {
  console.error((await activePage.locator("body").innerText()).slice(-1800));
  throw error;
} finally {
  await browser.close();
}
