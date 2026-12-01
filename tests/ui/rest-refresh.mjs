import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const fixture = JSON.parse(readFileSync(0, "utf8"));
const browser = await chromium.launch({ executablePath: process.env.FLOEM_TEST_BROWSER, headless: true });
const page = await browser.newPage();
try {
  await page.goto(fixture.url + "/datasets/" + fixture.dataset + "/refresh");
  await page.getByLabel("E-posta", { exact: true }).fill(fixture.email);
  await page.getByLabel("Şifre", { exact: true }).fill(fixture.password);
  await page.getByRole("button", { name: "Oturum aç", exact: true }).click();
  const form = page.locator("fieldset").filter({ has: page.locator("legend", { hasText: "REST API" }) });
  await form.getByRole("combobox").selectOption(String(fixture.gateway));
  await form.getByLabel("Floemway temel URL").fill(fixture.base);
  await form.getByLabel("API anahtarı", { exact: true }).fill(fixture.secret);
  await page.getByRole("button", { name: "Eşlemeyi kaydet" }).click();
  await page.getByText("Veri kaynağı eşlemesi kaydedildi.").waitFor();
  assert.equal(await form.getByLabel("API anahtarı", { exact: true }).inputValue(), "");
  await page.getByRole("button", { name: /Şimdi yenile/ }).click();
  await page.getByText(/Anlam modeli sürümü 3\b/).waitFor();
} catch (error) {
  const visible = await page.locator("body").innerText();
  console.error(visible.replaceAll(fixture.secret, "***").replaceAll(fixture.password, "***").slice(0, 1600));
  throw error;
} finally {
  await browser.close();
}
