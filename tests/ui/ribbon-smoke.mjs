import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { resolve, join } from "node:path";

export async function testRibbon({ call, evaluate, waitFor, open }) {
  const button = label => `.ribbon button[aria-label="${label}"]`;
  const click = label => evaluate(`document.querySelector(${JSON.stringify(button(label))}).click()`);
  const disabled = label => evaluate(`document.querySelector(${JSON.stringify(button(label))}).disabled`);
  const pages = n => waitFor(`document.querySelectorAll('.page-tabs .page-tab:not(.add)').length === ${n}`);
  await waitFor('document.querySelector(".ribbon-report-tools")');
  await evaluate(`[...document.querySelectorAll('.ribbon-btn')].find(b => b.textContent.endsWith('Veri al')).click()`);
  const choices = ".modal .source-types button";
  await waitFor(`document.querySelectorAll('${choices}').length === 7`);
  const selectSource = label => evaluate(`[...document.querySelectorAll('${choices}')].find(b => b.textContent === ${JSON.stringify(label)}).click()`);
  const content = () => evaluate("document.querySelector('form.modal').innerText");
  assert.match(await content(), /Windows \(mevcut oturum\)/);
  await selectSource("SAP HANA");
  assert.match(await content(), /Şema/);
  assert.doesNotMatch(await content(), /Windows \(mevcut oturum\)/);
  await selectSource("SQLite dosyası");
  assert.match(await content(), /Dosya yolu/);
  assert.equal(await evaluate("document.querySelectorAll('form.modal input[type=password]').length"), 0);
  await selectSource("REST API");
  assert.match(await content(), /Temel URL/);
  assert.match(await content(), /Kaynak yolu/);
  assert.doesNotMatch(await content(), /SQL sorgusu yaz/);
  await evaluate(`[...document.querySelectorAll('form.modal label')].find(l => l.textContent.includes('Bearer belirteci')).querySelector('input').click()`);
  assert.equal(await evaluate("document.querySelectorAll('form.modal input[type=password]').length"), 1);
  await evaluate(`[...document.querySelectorAll('form.modal label')].find(l => l.textContent.includes('HTTP başlığında API anahtarı')).querySelector('input').click()`);
  assert.match(await content(), /API anahtarı başlık adı/);
  assert.doesNotMatch(await content(), /OAuth2|GraphQL|POST/);
  await evaluate("(() => { const s = document.querySelector('form.modal select'); s.value = 'cursor'; s.dispatchEvent(new Event('change', { bubbles:true })); })()");
  await waitFor("document.querySelector('form.modal').innerText.includes('Sonraki cursor yolu')");
  assert.doesNotMatch(await content(), /Sayfa numarası parametresi/);
  await selectSource("CSV");
  assert.match(await content(), /Dosya seç/);
  await evaluate("[...document.querySelectorAll('form.modal button')].find(b => b.textContent.includes('Dosya seç')).click()");
  await waitFor("document.querySelector('form.modal label input:not([type])')?.value === 'C:/Veri/ornek.csv'");
  assert.deepEqual(await evaluate("[...document.querySelectorAll('form.modal select')].map(s => s.value)"), [",", "utf-8"]);
  assert(await evaluate("document.querySelector('form.modal input[type=checkbox]').checked"));
  await selectSource("Parquet");
  assert.match(await content(), /Dosya seç/);
  assert.doesNotMatch(await content(), /Metin kodlaması/);
  await selectSource("Excel (.xlsx)");
  await evaluate("[...document.querySelectorAll('form.modal button')].find(b => b.textContent.includes('Dosya seç')).click()");
  await waitFor("document.querySelector('form.modal label input:not([type])')?.value === window.fixture.xlsx");
  await evaluate("document.querySelector('form.modal button[type=submit]').click()");
  await waitFor("document.querySelectorAll('.navigator .tree-leaf').length === 2");
  async function selectSheet(sheet, header, column, value) {
    await evaluate(`document.querySelector('input[aria-label="dosya.${sheet} seç"]').click()`);
    await waitFor("document.querySelector('.nav-preview input[type=number]')");
    await evaluate(`(() => { const el = document.querySelector('.nav-preview input[type=number]');
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, '${header}');
      el.dispatchEvent(new Event('input', { bubbles: true })); })()`);
    await waitFor(`document.querySelector('.nav-preview th[title]')?.innerText.includes('${column}') &&
      document.querySelector('.nav-preview')?.innerText.includes('${value}')`);
  }
  await selectSheet("Satış", 2, "Müşteri", "Firma 17");
  await selectSheet("Stok", 4, "Ürün", "Kalem 34");
  await evaluate("[...document.querySelectorAll('.leaf-btn')].find(b => b.textContent === 'Satış').click()");
  await waitFor("document.querySelector('.nav-preview input[type=number]')?.value === '2' && document.querySelector('.nav-preview').innerText.includes('17')");
  assert.equal(await evaluate("document.querySelectorAll('.navigator input:checked').length"), 2);
  await evaluate("document.querySelector('.navigator button[aria-label=Kapat]').click()");
  assert.equal(await evaluate('document.querySelectorAll(".ribbon-report-tools button").length'), 3);
  assert(!await evaluate('document.querySelector(".canvas-shell .canvas-mode-toggle, .canvas-shell .design-history")'));
  assert(await disabled("Geri al")); assert(await disabled("İleri al"));
  await evaluate('document.querySelector(".page-tab.add").click()'); await pages(2);
  assert(!await disabled("Geri al")); assert(await disabled("İleri al"));
  await click("Geri al"); await pages(1);
  assert(!await disabled("İleri al"));
  await click("İzleyici modu");
  await waitFor(`document.querySelector('${button("İzleyici modu")}').getAttribute('aria-pressed') === 'true'`);
  assert(await disabled("Geri al")); assert(await disabled("İleri al"));
  await click("İzleyici modu");
  await waitFor(`document.querySelector('${button("İzleyici modu")}').getAttribute('aria-pressed') === 'false'`);
  assert(!await disabled("İleri al"));
  await click("İleri al"); await pages(2);
  const key = async (name, code, modifiers = 2) => {
    await evaluate(`document.querySelector(${JSON.stringify(button("İzleyici modu"))}).focus()`);
    await call("Input.dispatchKeyEvent", { type: "keyDown", key: name, code, modifiers, windowsVirtualKeyCode: name.toUpperCase().charCodeAt(0) });
    await call("Input.dispatchKeyEvent", { type: "keyUp", key: name, code, modifiers, windowsVirtualKeyCode: name.toUpperCase().charCodeAt(0) });
  };
  await key("z", "KeyZ"); await pages(1);
  await key("y", "KeyY"); await pages(2);
  await key("z", "KeyZ"); await pages(1);
  await key("Z", "KeyZ", 10); await pages(2);
  await evaluate('document.querySelector(".page-tab:not(.add)").click()');
  await waitFor('document.querySelector(".v-text")?.textContent.includes("Verisiz rapor da açılır")');
  await call("Emulation.setDeviceMetricsOverride", { width: 1440, height: 960, deviceScaleFactor: 1, mobile: false });
  assert(await evaluate(`(()=>{const b=document.querySelector('.ribbon-report-tools').getBoundingClientRect();const r=document.querySelector('.ribbon').getBoundingClientRect();return b.left>=r.left && b.right<=r.right && b.top>=r.top && b.bottom<=r.bottom})()`));
  if (process.env.FLOEM_RIBBON_QA_DIR) {
    const dir = resolve(process.env.FLOEM_RIBBON_QA_DIR); await mkdir(dir, { recursive: true });
    const shot = await call("Page.captureScreenshot", { format: "png" });
    await writeFile(join(dir, "ribbon.png"), Buffer.from(shot.data, "base64"));
  }
  // Bekleyen kaydı tamamla, yeni belgede eski araç/komutların kalmadığını dene.
  await evaluate(`document.querySelector('.ribbon-btn[title="Ctrl+S"]').click()`);
  await waitFor('!document.querySelector(".dirty")');
  await evaluate(`document.querySelector('.ribbon-btn[title="Ctrl+N"]').click()`);
  await waitFor('document.querySelector(".empty-state") && !document.querySelector(".ribbon-report-tools")');
  await open("text");
  await waitFor('document.querySelector(".ribbon-report-tools")');
  assert(await disabled("Geri al")); assert(await disabled("İleri al"));
  assert.equal(await evaluate(`document.querySelector('${button("İzleyici modu")}').getAttribute('aria-pressed')`), "false");
  console.log("PASS: Desktop ribbon izleyici/geri al/ileri al; sayfa değişikliği, önizlemede pasif geçmiş, Ctrl+Z/Y/Shift+Z, yeni belge ve dosya açmada temiz komutlar.");
}
