import assert from "node:assert/strict";

export async function testGatewaySettings({ evaluate, waitFor, call }) {
  const dialog = '.gateway-dialog';
  const button = text => `[...document.querySelectorAll('${dialog} button')].find(b => b.textContent.trim() === ${JSON.stringify(text)})`;
  async function click(text) {
    await waitFor(`${button(text)}?.disabled === false`);
    await evaluate(button(text) + ".click()");
  }
  async function fill(selector, value) {
    const input = `document.querySelector(${JSON.stringify(dialog + " " + selector)})`;
    await waitFor(input);
    await evaluate(`${input}.focus(); ${input}.select()`);
    await call("Input.insertText", { text: value });
  }
  const open = () => evaluate(`document.querySelector('.ribbon-btn[title="Floemway ayarları"]').click()`);
  await open();
  await fill('input[type=text]', await evaluate('window.fixture.gatewayServer'));
  await fill('input[autocomplete=username]', "yonetici@floembi.test");
  await fill('input[type=password]', "Floem.Yonetici1");
  await click("Oturum aç");
  await click("Adı düzenle");
  await fill('[name=name]', "İstanbul");
  await click("Kaydet");
  await waitFor("document.querySelector('.gateway-item strong')?.textContent === 'İstanbul'");
  await click("SQL bağlantısı ekle");
  for (const [field, value] of Object.entries({server: "ERP-TEST", database: "DENEME", username: "okuyucu", password: "örnek"})) {
    await fill(`[name=${field}]`, value);
  }
  await click("Kaydet");
  await click("Düzenle");
  assert.equal(await evaluate("document.querySelector('.gateway-editor input[name=password]').value"), "");
  await fill('[name=database]', "DENEME_2");
  await click("Kaydet");
  await waitFor("document.querySelector('.gateway-settings')?.textContent.includes('ERP-TEST / DENEME_2')");
  await click("Kapat");
  await open();
  await waitFor("document.querySelector('.gateway-settings')?.textContent.includes('ERP-TEST / DENEME_2')");
  assert.match(await evaluate("document.querySelector('.gateway-settings').textContent"), /Çevrimdışı/);
  await click("Kapat");
  console.log("PASS: Floemway adı, SQL kaynağı ekleme, parola korunarak düzenleme ve pencereyi yeniden açma.");
}
