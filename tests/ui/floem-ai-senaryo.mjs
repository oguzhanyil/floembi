import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

// Floem.ai A6 (Desktop arayüzü, sahte yerel model): Senaryo kipinde taslak, Senaryoyu ekle ile ölçüler modele ve senaryo
// rapora girer; görsel istekteki değerle (%5) açılır ve motorun hesabını gösterir; Geri al ölçüleri de modelden siler.
const { chromium } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const fixture = JSON.parse(readFileSync(0, "utf8"));
const browser = await chromium.launch({ executablePath: process.env.FLOEM_TEST_BROWSER, headless: true });
const page = await (await browser.newContext({ viewport: { width: 1800, height: 1100 } })).newPage();
page.setDefaultTimeout(15000);
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const shot = async (name) => { if (process.env.FLOEM_TEST_SHOTS) await page.screenshot({ path: `${process.env.FLOEM_TEST_SHOTS}/${name}` }); };
const state = () => page.evaluate(async ({ desktop, token }) =>
  (await fetch(desktop + "/document", { headers: { "X-Floem-Token": token } })).json(), fixture);
const measures = async () => (await state()).model.tablolar.flatMap((t) => t.olculer.map((m) => m.ad));
try {
  await page.addInitScript(({ desktop, token }) => {
    window.floem = { getConfig: async () => ({ baseUrl: desktop, token }), setDocState() {}, onSaveAndClose() {} };
  }, fixture);
  await page.goto(fixture.desktop + "/ui/");
  await page.getByRole("button", { name: "Floem.ai panelini göster" }).click();
  const pane = page.getByRole("complementary", { name: "Floem.ai" });
  await pane.getByText("Hazır · sahte · Test", { exact: true }).waitFor();
  await pane.getByRole("radio", { name: "Senaryo" }).click();
  await pane.getByRole("button", { name: "Fiyatları %5 artırırsak net satış ve brüt kâr ne olur?" }).click();
  await pane.getByRole("button", { name: "Senaryo hazırla", exact: true }).click();

  // Taslak: varsayım (+5 %, aralık), çıktı formülleri ve öneri yetkisi; uygulanmadan önce model değişmez.
  const view = pane.locator(".ai-scenario");
  await view.getByText("Fiyat değişimi: +5 %").waitFor();
  await view.getByText("Öneriyi Yönetici, Üye, Katkıda bulunan oluşturur", { exact: false }).waitFor();
  assert.equal(await view.locator("code").count(), 3);
  assert.ok(!(await measures()).includes("Fiyat değişimi"));
  await shot("floem-ai-senaryo-taslak.png");

  await pane.getByRole("button", { name: "Senaryoyu ekle", exact: true }).click();
  await pane.getByText(/^Uygulandı\./).waitFor();
  await pane.getByText("Senaryo ölçüleri de modelden silinir.").waitFor();
  const visual = page.locator(".v-scenario");
  await visual.getByText("Firma: ", { exact: false }).waitFor();
  assert.equal(await visual.getByLabel("Senaryo parametresi: Fiyat değişimi").inputValue(), "5");
  const card = visual.locator(".v-scenario-results article").filter({ hasText: "Net satış" });
  const [now, then] = await card.locator("dd").evaluateAll((dd) => dd.slice(0, 2).map((d) => d.textContent));
  const number = (text) => Number(text.replace(/\./g, "").replace(",", "."));
  assert.ok(Math.abs(number(then) / number(now) - 1.05) < 1e-6, `${now} → ${then}`);
  // Öneri paneli Desktop'ta yayın için yönlendirir.
  await visual.getByText("Öneri oluşturma, onay ve işlem geçmişi için raporu web'de yayımlayın.").waitFor();
  await page.waitForFunction(async ({ desktop, token }) => {
    const doc = await (await fetch(desktop + "/document", { headers: { "X-Floem-Token": token } })).json();
    return (doc.report.scenarios ?? []).length === 1;
  }, fixture);
  assert.ok((await measures()).includes("Fiyat değişimi"));
  await shot("floem-ai-senaryo-sayfa.png");

  // Geri al: senaryo, sayfa ve ölçüler kalkar.
  await pane.getByRole("button", { name: "Geri al", exact: true }).click();
  await page.waitForFunction(async ({ desktop, token }) => {
    const doc = await (await fetch(desktop + "/document", { headers: { "X-Floem-Token": token } })).json();
    const names = doc.model.tablolar.flatMap((t) => t.olculer.map((m) => m.ad));
    return !names.includes("Fiyat değişimi") && !(doc.report.scenarios ?? []).length
      && !doc.report.pages.some((p) => p.visuals.some((v) => v.type === "scenario"));
  }, fixture);
  assert.equal(await page.locator(".v-scenario").count(), 0);
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
