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

  const web = await browser.newPage();
  activePage = web;
  web.setDefaultTimeout(10000);
  await web.goto(fixture.web + "/workspaces/1");
  await web.getByLabel("E-posta", { exact: true }).fill(fixture.email);
  await web.getByLabel("Şifre", { exact: true }).fill(fixture.password);
  await web.getByRole("button", { name: "Oturum aç" }).click();
  await web.getByRole("link", { name, exact: true }).click();
  await web.getByRole("heading", { name, exact: true }).waitFor();
  await web.getByRole("combobox", { name: /^Sürüm/ }).selectOption("1");
  await web.getByRole("button", { name: "Sürümü sabitle" }).click();
  await web.getByRole("button", { name: "Sabitlemeyi kaldır" }).waitFor();
  await web.getByRole("button", { name: "İlk 25 satırı önizle" }).click();
  await web.getByRole("cell", { name: "Anadolu Gıda" }).waitFor();
  assert.equal(await web.getByRole("button", { name: "Sürümü temizle" }).count(), 0);
} catch (error) {
  console.error((await activePage.locator("body").innerText()).slice(-1800));
  throw error;
} finally {
  await browser.close();
}
