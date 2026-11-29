import { createRequire } from "node:module";
import assert from "node:assert/strict";
const { chromium } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const [url, dataset, report] = process.argv.slice(2);
const browser = await chromium.launch({ executablePath: process.env.FLOEM_TEST_BROWSER, headless: true });
try {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto(`${url}/reports/${report}`);
  await page.getByLabel("E-posta", { exact: true }).fill("yonetici@floembi.test");
  await page.getByLabel("Şifre", { exact: true }).fill("Floem.Yonetici1");
  await page.getByRole("button", { name: "Oturum aç", exact: true }).click();
  await page.getByText("Anadolu Gıda", { exact: true }).first().waitFor();
  await page.goto(`${url}/datasets/${dataset}/refresh`);
  await page.getByLabel("Günlük yenilemeyi etkinleştir").check();
  await page.getByLabel("Günlük saatler").fill("08:30, 18:45");
  await page.getByRole("button", { name: "Yenileme ayarlarını kaydet" }).click();
  await page.getByText("Yenileme ayarları kaydedildi.").waitFor();
  await page.reload();
  await page.getByText(/Sonraki yenileme/).waitFor();
  assert.equal(await page.getByLabel("Günlük saatler").inputValue(), "08:30, 18:45");
  await page.getByRole("button", { name: /Şimdi yenile/ }).click();
  await page.getByText("Veri kaynağı Floemway bağlantısıyla eşleştirilmedi", { exact: true }).waitFor();
  await page.goto(`${url}/inbox`);
  await page.getByText(/modelinin yenilemesi başarısız/).first().waitFor();
  await page.goto(`${url}/datasets/${dataset}/history`);
  await page.getByRole("heading", { name: "Yenileme geçmişi" }).waitFor();
  await page.getByText("Eşleme", { exact: true }).waitFor();

  await page.goto(`${url}/reports/${report}`);
  await page.getByText("Anadolu Gıda", { exact: true }).first().waitFor();
  const reportApi = `${url}/api/reports/${report}`;
  const refresh = page.getByTitle("Raporu ve veriyi yeniden yükle");
  // İki yenilemenin en geç dönen yanıtı eski sürüme ait olabilir.
  let capture;
  const first = new Promise(resolve => { capture = resolve; });
  let calls = 0;
  await page.route(reportApi, async route => {
    if (++calls === 1) { capture(route); return; }
    const json = await (await route.fetch()).json();
    await route.fulfill({ json: { ...json, name: "Güncel rapor başlığı" } });
  });
  await refresh.click();
  const late = await first;
  await refresh.click();
  await page.getByText("Güncel rapor başlığı", { exact: true }).waitFor();
  await late.fulfill({ json: await (await late.fetch()).json() });
  const afterRender = () => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  await afterRender();
  assert(await page.getByText("Güncel rapor başlığı", { exact: true }).isVisible());
  await page.unroute(reportApi);

  // Önceki kullanıcının hatası yeni kullanıcının oturumunu kapatmamalı.
  const oldSession = new Promise(resolve => { capture = resolve; });
  await page.route(reportApi, route => { capture(route); }, { times: 1 });
  await refresh.click();
  const pending = await oldSession;
  await page.getByRole("button", { name: "Çıkış" }).click();
  await page.getByLabel("E-posta", { exact: true }).fill("izleyici@floembi.test");
  await page.getByLabel("Şifre", { exact: true }).fill("Floem.Izleyici1");
  await page.getByRole("button", { name: "Oturum aç", exact: true }).click();
  await page.getByText(/· izleyici@floembi.test/).waitFor();
  await pending.fulfill({ status: 401, json: { error: { code: "unauthorized", message: "Oturum kapandı" } } });
  await afterRender();
  assert(await page.getByRole("button", { name: "Çıkış" }).isVisible());
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
