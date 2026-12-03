import { strict as assert } from "node:assert";
import { createRequire } from "node:module";

const { chromium } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const browser = await chromium.launch({ executablePath: process.env.FLOEM_TEST_BROWSER });
const editing = await browser.newContext({ viewport: { width: 1800, height: 1000 } });
const page = await editing.newPage();
page.setDefaultTimeout(12000);
const errors = [];
page.on("pageerror", e => errors.push(e.message));
const button = name => page.getByRole("button", { name, exact: true });
async function drag(handle, dx, dy) {
  await handle.scrollIntoViewIfNeeded();
  const b = await handle.boundingBox();
  const x = b.x + b.width / 2, y = b.y + b.height / 2;
  await page.mouse.move(x, y); await page.mouse.down();
  await page.mouse.move(x + dx, y + dy, { steps: 8 }); await page.mouse.up();
}
try {
  await page.goto(process.argv[2] + "/workspaces/1");
  await page.getByLabel("E-posta", { exact: true }).fill("yonetici@floembi.test");
  await page.getByLabel("Şifre", { exact: true }).fill("Floem.Yonetici1");
  await button("Oturum aç").click();
  await page.locator("summary").filter({hasText:/^Oluştur$/}).click();
  await button("Rapor oluştur").click();
  await page.getByLabel("Rapor adı").fill("Tarayıcı kabul raporu");
  await button("Taslak oluştur").click();
  await button("Kart").click();
  await page.locator(".data-pane input.search").fill("Toplam");
  await page.getByRole("checkbox", { name: "Toplam", exact: true }).check();
  await page.getByText("Görsel filtreleri (0)", { exact: true }).click();
  await page.getByLabel("Filtre alanı").selectOption({ label: "Bölge[Ad]" });
  await page.getByLabel("Eşit olduğu değer").fill("Doğu");
  await button("Filtre ekle").click();
  async function snapshot() {
    await button("Taslağı kaydet").click();
    await button("Taslağı kaydet").waitFor({ state: "visible" });
    await page.waitForFunction(() => !document.querySelector(".report-editor button.primary").disabled);
    return page.evaluate(async () => {
      const id = window.location.pathname.split("/").pop();
      return (await fetch("/api/report-drafts/" + id, {headers: { Authorization: "Bearer " + JSON.parse(localStorage.getItem("floem.session")).token }})).json();
    });
  }
  const original = (await snapshot()).definition.pages[0].visuals[0];
  assert.equal(original.values[0].measure, "Toplam");
  assert.equal(original.filters[0].values[0], "Doğu");
  await drag(page.locator("[data-visual-id] .visual-head").first(), 38, 20);
  await drag(page.locator("[data-visual-id] .visual-resize").first(), 32, 25);
  const moved = (await snapshot()).definition.pages[0].visuals[0];
  assert.ok(moved.x > original.x && moved.w > original.w);
  const card = page.locator("[data-visual-id]").first();
  await card.press("Escape");
  assert.equal(await page.locator(".visual.selected").count(), 0);
  await card.press("Enter");
  for (let i = 0; i < 2; i++) {
    await card.locator(".v-card-value").click();
    assert.equal(await page.locator(".visual.selected").getAttribute("data-visual-id"), original.id);
  }
  await card.press("Escape");
  await button("Şekil").click();
  const shape = page.locator(".shape-frame").last();
  await shape.press("Escape");
  const unselectedBounds = await shape.boundingBox();
  await shape.click();
  assert.deepEqual(await shape.boundingBox(), unselectedBounds);
  assert.equal(await shape.locator(".visual-head").evaluate(node => getComputedStyle(node).backgroundColor), "rgba(0, 0, 0, 0)");
  assert.notEqual(await page.locator(".visual.selected").getAttribute("data-visual-id"), original.id);
  await card.locator(".v-card-value").click();
  assert.equal(await page.locator(".visual.selected").getAttribute("data-visual-id"), original.id);
  await page.locator(".page").click({position:{x:2,y:2}});
  assert.equal(await page.locator(".visual.selected").count(), 0);
  await page.getByTitle("Yeni sayfa", { exact: true }).click();
  await button("Tablo").click();
  await page.getByTitle("Yeni sayfa", { exact: true }).click();
  await button("Çizgi grafiği").click();
  const saved = await snapshot();
  const draftUrl = page.url();
  assert.equal(saved.definition.pages.length, 3);
  await page.reload();
  const query = page.waitForResponse(r => r.url().endsWith("/query") && r.url().includes("/report-drafts/") && r.status() === 200);
  await button("Taslağı önizle").click();
  assert.deepEqual((await (await query).json()).rows, [[10]]);
  assert.equal(await page.locator(".visual.selected,.visual-resize").count(), 0);
  await button("Yayımla").click();
  await page.waitForURL(/\/reports\/\d+$/);
  const publishedUrl = page.url();
  const viewer = await browser.newPage();
  await viewer.goto(publishedUrl);
  await viewer.getByLabel("E-posta", {exact: true}).fill("izleyici@floembi.test");
  await viewer.getByLabel("Şifre", {exact: true}).fill("Floem.Izleyici1");
  await viewer.getByRole("button", {name: "Oturum aç"}).click();
  await viewer.getByText("Tarayıcı kabul raporu", {exact: true}).waitFor();
  assert.equal(await viewer.getByRole("button", {name: "Düzenle"}).count(), 0);
  await button("Düzenle").click();
  await page.waitForURL(/\/report-drafts\//);
  await button("Taslağı kaydet").waitFor();
  await page.getByTitle("Yeni sayfa", { exact: true }).click();
  assert.equal((await snapshot()).definition.pages.length, 4);
  await viewer.reload();
  await viewer.getByText("Tarayıcı kabul raporu", {exact: true}).waitFor();
  assert.equal(await viewer.getByRole("button", {name: "Sayfa 4"}).count(), 0);
  await viewer.goto(draftUrl);
  await viewer.getByText(/düzenleme yetkisi gerekli/i).waitFor();
  const second = await editing.newPage();
  await second.goto(draftUrl);
  await second.getByRole("button", {name: "Taslağı kaydet"}).waitFor();
  await page.getByTitle("Yeni sayfa", {exact: true}).click();
  assert.equal((await snapshot()).definition.pages.length, 5);
  await second.getByTitle("Yeni sayfa", {exact: true}).click();
  await second.getByText(/Taslak başka bir editör tarafından değiştirildi/).waitFor();
  await second.getByRole("button", {name: "Sunucu taslağını yeniden yükle"}).click();
  await second.locator(".page-tab").filter({hasText:"Sayfa 5"}).waitFor();
  assert.deepEqual(errors, []);
} catch (error) {
  console.error("Sayfa hataları", errors);
  throw error;
} finally { await browser.close(); }
