import { strict as assert } from "node:assert";
import { createRequire } from "node:module";

// Floem.ai: sahte yerel modelle sayfa önerisi, düzenleme, geri alma, bayat öneri koruması, görsel önerisi,
// soru yanıtı, uygulama oluşturma ve düzenleme, model düzenleyicide ölçü yazdırma.
const { chromium } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const browser = await chromium.launch({ executablePath: process.env.FLOEM_TEST_BROWSER });
const page = await (await browser.newContext({ viewport: { width: 1800, height: 1000 } })).newPage();
page.setDefaultTimeout(12000);
const errors = [];
page.on("pageerror", e => errors.push(e.message));
const button = name => page.getByRole("button", { name, exact: true });
async function definition() {
  await button("Taslağı kaydet").click();
  await page.waitForFunction(() => !document.querySelector(".report-editor button.primary").disabled);
  return page.evaluate(async () => {
    const id = window.location.pathname.split("/").pop();
    const token = JSON.parse(localStorage.getItem("floem.session")).token;
    return (await (await fetch("/api/report-drafts/" + id, { headers: { Authorization: "Bearer " + token } })).json()).definition;
  });
}
const visuals = async () => (await definition()).pages[0].visuals.map(v => [v.type, (v.group || []).map(g => g.column), (v.values || []).map(x => x.measure)]);
try {
  await page.goto(process.argv[2] + "/workspaces/1");
  await page.getByLabel("E-posta", { exact: true }).fill("yonetici@floembi.test");
  await page.getByLabel("Şifre", { exact: true }).fill("Floem.Yonetici1");
  await button("Oturum aç").click();
  await page.locator("summary").filter({ hasText: /^Oluştur$/ }).click();
  await button("Rapor oluştur").click();
  await page.getByLabel("Rapor adı").fill("Floem.ai kabul raporu");
  await button("Taslak oluştur").click();
  await button("Floem.ai panelini göster").click();
  const pane = page.getByRole("complementary", { name: "Floem.ai" });
  await pane.getByText("Hazır · sahte · Test", { exact: true }).waitFor();
  // Senaryo kipi ölçüleri modele yazmayı ister; web editöründe (taslak akışı) gösterilmez.
  assert.equal(await pane.getByRole("radio", { name: "Senaryo" }).count(), 0);
  const ask = async text => {
    await pane.getByRole("textbox").fill(text);
    await pane.getByRole("button", { name: "Öneri hazırla", exact: true }).click();
  };

  // Boş sayfa: öneri sayfanın yerine geçer ve tasarım geçmişine tek adım olarak girer.
  await ask("Bölgelere göre toplam grafiği");
  await pane.getByRole("button", { name: "Uygula", exact: true }).click();
  await pane.getByText(/^Uygulandı\./).waitFor();
  await page.locator(".page [data-visual-id]").first().waitFor();
  assert.deepEqual(await visuals(), [["column", ["Ad"], ["Toplam"]]]);

  // Düzenleme: yalnız hedef görselin türü değişir; Geri al eski hâle döner.
  await ask("Grafiği çubuk grafiğe çevir");
  await pane.locator(".ai-result li").first().waitFor();
  if (process.env.FLOEM_TEST_SHOTS) await page.screenshot({ path: process.env.FLOEM_TEST_SHOTS + "/floem-ai-panel.png" });
  await pane.getByRole("button", { name: "Uygula", exact: true }).click();
  assert.deepEqual(await visuals(), [["bar", ["Ad"], ["Toplam"]]]);
  await pane.getByRole("button", { name: "Geri al", exact: true }).click();
  assert.deepEqual(await visuals(), [["column", ["Ad"], ["Toplam"]]]);

  // Öneriden sonra sayfa değişirse eski öneri uygulanmaz.
  await ask("Grafiği çubuk grafiğe çevir");
  await pane.getByRole("button", { name: "Uygula", exact: true }).waitFor();
  await button("Kart").click();
  await pane.getByRole("button", { name: "Uygula", exact: true }).click();
  await pane.getByText("Sayfa öneriden sonra değişti", { exact: false }).waitFor();
  assert.deepEqual((await visuals()).map(v => v[0]).sort(), ["card", "column"]);

  // Görsel önerisi: seçili sütun grafiği için seçenek; yalnız o görselin türü değişir, seçim korunur.
  const column = (await definition()).pages[0].visuals.find(v => v.type === "column");
  await page.locator(`.page [data-visual-id="${column.id}"]`).click();
  await pane.getByText("Seçili görsel: " + column.id).waitFor();
  await pane.getByRole("radio", { name: "Görsel öner" }).click();
  await pane.getByRole("button", { name: "Seçenekleri getir", exact: true }).click();
  await pane.getByRole("button", { name: "Çizgi grafiği seçeneğini uygula" }).waitFor();
  if (process.env.FLOEM_TEST_SHOTS) await page.screenshot({ path: process.env.FLOEM_TEST_SHOTS + "/floem-ai-suggest.png" });
  await pane.getByRole("button", { name: "Çizgi grafiği seçeneğini uygula" }).click();
  await pane.getByText(/^Uygulandı\. Çizgi grafiği/).waitFor();
  assert.deepEqual((await visuals()).find(v => v[0] === "line"), ["line", ["Ad"], ["Toplam"]]);
  await pane.getByText("Seçili görsel: " + column.id).waitFor();

  // Soru: Otomatik kip soru cümlesini yanıtlar. Sayılar motordan gelir; yanıt görsel olarak eklenir ve geri alınır.
  await pane.getByRole("radio", { name: "Otomatik" }).click();
  await ask("En yüksek toplamı olan 2 bölge hangileri?");
  const answer = pane.getByRole("region", { name: "Yanıt tablosu" });
  await answer.waitFor();
  assert.equal(await answer.locator("tbody tr").count(), 2);
  assert.match(await pane.locator(".ai-answer").innerText(), /Toplam bakımından ilk 2 Bölge: /);
  if (process.env.FLOEM_TEST_SHOTS) await page.screenshot({ path: process.env.FLOEM_TEST_SHOTS + "/floem-ai-answer.png" });
  const before = await visuals();
  await pane.getByRole("button", { name: "Görsel olarak sayfaya ekle", exact: true }).click();
  await pane.getByText(/^Uygulandı\. Çubuk grafiği eklendi/).waitFor();
  const added = await visuals();
  assert.equal(added.length, before.length + 1);
  assert.deepEqual(added.at(-1), ["bar", ["Ad"], ["Toplam"]]);
  await pane.getByRole("button", { name: "Geri al", exact: true }).click();
  assert.deepEqual(await visuals(), before);

  // Uygulama: giriş sayfası, menü kartı ve bölüm sayfası raporun başına tek adımda eklenir. Önizlemede kart bölüme,
  // bölümün düğmesi giriş sayfasına götürür. İkinci istek mevcut uygulamaya bölüm ekler.
  const names = async () => (await definition()).pages.map(p => p.name);
  const initial = await names();
  await pane.getByRole("radio", { name: "Uygulama" }).click();
  await pane.getByRole("textbox").fill("Bölge yöneticileri için bölgeler bölümü olan bir uygulama oluştur");
  await pane.getByRole("button", { name: "Uygulama hazırla", exact: true }).click();
  await pane.locator(".ai-app").getByText("Bölge Uygulaması").waitFor();
  assert.match(await pane.locator(".ai-app").innerText(), /Bölgeler\s+yeni/);
  if (process.env.FLOEM_TEST_SHOTS) await page.screenshot({ path: process.env.FLOEM_TEST_SHOTS + "/floem-ai-app-plan.png" });
  await pane.getByRole("button", { name: "Uygulamayı ekle", exact: true }).click();
  await pane.getByText(/^Uygulandı\. .Bölge Uygulaması. uygulama taslağı/).waitFor();
  assert.deepEqual(await names(), ["Ana sayfa", "Bölgeler", ...initial]);
  await page.locator(".page-tab.active").getByText("Ana sayfa").waitFor();
  await pane.getByRole("textbox").fill("Özet bölümü ekle");
  await pane.getByRole("button", { name: "Uygulamayı düzenle", exact: true }).click();
  await pane.locator(".ai-app").getByText("değişmez").waitFor();
  await pane.getByRole("button", { name: "Uygulamayı güncelle", exact: true }).click();
  await pane.getByText(/uygulama güncellemesi: 2 bölüm/).waitFor();
  assert.deepEqual(await names(), ["Ana sayfa", "Bölgeler", "Özet", ...initial]);
  if (process.env.FLOEM_TEST_SHOTS) await page.screenshot({ path: process.env.FLOEM_TEST_SHOTS + "/floem-ai-app.png" });
  await page.getByRole("button", { name: "Etkileşim önizlemesi" }).click();
  await page.locator(".page").getByRole("button", { name: "Bölgeler bölümünü aç" }).click();
  await page.locator(".page-tab.active").getByText("Bölgeler").waitFor();
  if (process.env.FLOEM_TEST_SHOTS) await page.screenshot({ path: process.env.FLOEM_TEST_SHOTS + "/floem-ai-app-section.png" });
  await page.locator(".page").getByRole("button", { name: "Ana sayfa", exact: true }).click();
  await page.locator(".page-tab.active").getByText("Ana sayfa").waitFor();
  await page.getByRole("button", { name: "Etkileşim önizlemesi" }).click();
  // Önizleme paneli kapattı; tasarım geçmişindeki Geri al da güncellemeyi tek adımda kaldırır.
  await page.getByRole("group", { name: "Tasarım geçmişi" }).getByRole("button", { name: "Geri al" }).click();
  assert.deepEqual(await names(), ["Ana sayfa", "Bölgeler", ...initial]);

  // Model düzenleyici: Floem.ai ölçüyü forma yazar, kaydetmez; Önceki ifadeye dön formu geri alır.
  const draftId = await page.evaluate(async () => {
    const auth = { Authorization: "Bearer " + JSON.parse(localStorage.getItem("floem.session")).token };
    const content = await (await fetch("/api/workspaces/1/content", { headers: auth })).json();
    const mid = content.datasets[0].id;
    return (await (await fetch(`/api/datasets/${mid}/model-draft`, { method: "POST", headers: auth })).json()).id;
  });
  await page.goto(process.argv[2] + "/model-drafts/" + draftId);
  await button("FDX ölçüleri").click();
  await button("✦ Floem.ai ile ölçü yaz").click();
  const writer = page.getByRole("region", { name: "Floem.ai ile ölçü yaz" });
  await writer.getByText("Hazır · sahte · Test", { exact: true }).waitFor();
  await writer.getByLabel("Ölçü isteği").fill("Toplamın iki katını veren ölçü");
  await writer.getByRole("button", { name: "Ölçüyü yaz", exact: true }).click();
  await writer.getByText("derleyiciden geçti", { exact: false }).waitFor();
  assert.equal(await page.getByLabel("Ölçü adı").inputValue(), "İki kat");
  assert.equal(await page.getByLabel("Ölçü biçimi").inputValue(), "#,0");
  await page.locator(".draft-expression").getByText("[Toplam] * 2").waitFor();
  if (process.env.FLOEM_TEST_SHOTS) await page.screenshot({ path: process.env.FLOEM_TEST_SHOTS + "/floem-ai-measure.png" });
  await writer.getByRole("button", { name: "Önceki ifadeye dön", exact: true }).click();
  assert.equal(await page.getByLabel("Ölçü adı").inputValue(), "");
  await writer.getByRole("button", { name: "Ölçüyü yaz", exact: true }).click();
  await writer.getByText("derleyiciden geçti", { exact: false }).waitFor();
  await button("Ölçüyü taslağa kaydet").click();
  await page.getByText("Taslak kaydedildi.").waitFor();
  assert.ok((await page.getByLabel("Ölçü", { exact: true }).locator("option").allTextContents()).includes("İki kat"));
  assert.deepEqual(errors, []);
} catch (error) {
  console.error("Sayfa hataları", errors);
  throw error;
} finally { await browser.close(); }
