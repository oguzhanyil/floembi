import { enterCode, suggestions } from "./code-editor.mjs";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const fixture = JSON.parse(readFileSync(0, "utf8"));
const browser = await chromium.launch({ executablePath: process.env.FLOEM_TEST_BROWSER, headless: true });
const page = await browser.newPage();
page.setDefaultTimeout(12000);
try {
  await page.addInitScript(({desktop, token}) => {
    window.floem = {getConfig: async () => ({baseUrl:desktop, token}), setDocState() {}, onSaveAndClose() {}};
  }, fixture);
  await page.goto(fixture.desktop+"/ui/");
  await page.getByTitle(/Floem Query düzenleyicisi/).first().click();
  const editor = page.getByRole("dialog", {name:"Floem Query düzenleyicisi"});
  await editor.getByRole("button",{name:/Python dönüşümü/}).click();
  const dialog = editor.getByRole("dialog",{name:"Python dönüşümü",exact:true});
  await enterCode(page,"python","transf");
  await suggestions(page,"transform(batch)");
  await enterCode(page,"python","def transform(batch):\n    return pc.multi");
  await suggestions(page,"multiply_checked");
  await enterCode(page,"python",'def transform(batch):\n    return batch["Pu');
  await suggestions(page,"Puan");
  await enterCode(page,"python","def transform(batch) return");
  await page.keyboard.press("Control+Enter");
  await dialog.getByRole("alert").filter({hasText:/satır 1, sütun/}).waitFor();
  await dialog.locator(".squiggly-error").first().waitFor();
  // Enter supplies the block indentation after the function header and keeps it for each statement.
  const [header,...lines] = fixture.code.split("\n");
  await enterCode(page,"python",header);
  for (const line of lines) {
    await page.keyboard.press("Enter");
    await page.keyboard.insertText(line.trimStart());
  }
  await dialog.getByLabel(/Çıktı şeması/).fill(JSON.stringify(fixture.output));
  await dialog.locator("textarea.inputarea").focus();
  await page.keyboard.press("Control+Enter");
  await dialog.getByRole("cell",{name:"40",exact:true}).waitFor();
  await dialog.getByRole("button",{name:"Uygula",exact:true}).click();
  await editor.getByRole("button",{name:"Kapat ve uygula"}).click();
  await editor.getByRole("button",{name:"Tamam",exact:true}).click();
  await editor.waitFor({state:"hidden"});
} catch (e) {
  console.error("Python editörü", await page.locator('[role="alert"]').allTextContents(), await page.locator(".pq-sql .view-lines").allTextContents());
  throw e;
} finally {
  await browser.close();
}
