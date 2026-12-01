import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const fixture = JSON.parse(readFileSync(0, "utf8"));
const browser = await chromium.launch({ executablePath: process.env.FLOEM_TEST_BROWSER, headless: true });
try {
  const page = await browser.newPage();
  await page.addInitScript(({desktop, token}) => {
    window.floem = {getConfig: async () => ({baseUrl:desktop, token}), setDocState() {}, onSaveAndClose() {}};
  }, fixture);
  await page.goto(fixture.desktop+"/ui/");
  await page.getByTitle(/Floem Query düzenleyicisi/).first().click();
  const editor = page.getByRole("dialog", {name:"Floem Query düzenleyicisi"});
  await editor.getByRole("button",{name:/Python dönüşümü/}).click();
  const dialog = editor.getByRole("dialog",{name:"Python dönüşümü",exact:true});
  await dialog.getByLabel("Python kodu").fill(fixture.code);
  await dialog.getByLabel(/Çıktı şeması/).fill(JSON.stringify(fixture.output));
  await dialog.getByRole("button",{name:"Doğrula ve önizle"}).click();
  await dialog.getByRole("cell",{name:"40",exact:true}).waitFor();
  await dialog.getByRole("button",{name:"Uygula",exact:true}).click();
  await editor.getByRole("button",{name:"Kapat ve uygula"}).click();
  await editor.getByRole("button",{name:"Tamam",exact:true}).click();
  await editor.waitFor({state:"hidden"});
} finally {
  await browser.close();
}
