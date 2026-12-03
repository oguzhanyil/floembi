import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { createRequire } from "node:module";
const { chromium } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const [url, four, many] = process.argv.slice(2);
const browser = await chromium.launch({ executablePath: process.env.FLOEM_TEST_BROWSER });
try {
  const page = await browser.newPage({ viewport: {width:1440,height:900} });
  page.setDefaultTimeout(12000);
  const field = name => page.getByLabel(name, {exact:true});
  const table = page.getByRole("region", {name:"Seri sonuç tablosu"});
  await page.goto(url + "/workspaces/1/forecasts");
  await field("E-posta").fill("yonetici@floembi.test");
  await field("Şifre").fill("Floem.Yonetici1");
  await page.getByRole("button",{name:"Oturum aç"}).click();
  const history=page.locator("button[data-experiment]");
  await history.first().waitFor();
  assert.equal(await history.count(),14);
  await field("Deney ara").fill("bulunmayan");
  await page.getByText("Aramayla eşleşen deney yok.",{exact:true}).waitFor();
  await field("Deney ara").fill("Perakende");
  assert.equal(await history.count(),14);
  for (const [id,count] of [[four,4],[many,64]]) {
    if (await field("Deney seç").isVisible()) await field("Deney seç").selectOption(id);
    else await page.locator(`button[data-experiment="${id}"]`).click();
    await page.getByRole("heading",{name:"Seri sonuçları"}).waitFor();
    const rows = table.locator("tbody tr");
    await rows.nth(count-1).waitFor({state:"attached"});
    assert.equal(await rows.count(),count);
    if (process.env.FLOEM_STUDIO_SHOTS) {
      const dir = process.env.FLOEM_STUDIO_SHOTS;
      await mkdir(dir,{recursive:true});
      await table.scrollIntoViewIfNeeded();
      await page.screenshot({path:join(dir,"floemml-"+count+"-seri.png")});
    }
  }
  await field("Seri durumu").selectOption("error");
  assert.equal(await table.locator("tbody tr").count(),1);
  assert.match(await table.innerText(),/Mağaza 63/);
  await field("Seri durumu").selectOption("");
  await field("Seri ara").fill("Mağaza 42");
  await field("İncelenecek seri").selectOption({index:1});
  assert.equal(await table.locator("tbody tr").count(),1);
  await page.getByText("Aday modeller ve sınama dönemleri",{exact:true}).click();
  await page.getByRole("columnheader",{name:"Eğitim sonu"}).waitFor();
  await field("Deney seç").selectOption("");
  await page.getByRole("button",{name:"Tahmini ayarla",exact:true}).click();

  const breaks=page.getByRole("group",{name:"Seri kırılımları"});
  const longName="Ürün sınıflandırmasında kullanılan uzun açıklama alanı";
  for(const mode of ["light","dark"]){
    await page.getByRole("button",{name:/Tema$/}).press("Enter");
    await field("Uygulama renk ailesi görünümü").selectOption(mode);
    await page.getByRole("button",{name:"Kapat",exact:true}).press("Enter");
    for(const width of [1440,1366,768,390]){
      await page.setViewportSize({width,height:900});
      for(const name of ["Mağaza",longName]){
        const check=breaks.getByLabel(name,{exact:true});
        const prior=await check.isChecked();
        await check.press("Space");
        assert.notEqual(await check.isChecked(),prior);
        const box=await check.boundingBox();
        assert(box && box.width>=16 && box.width<=18 && box.height>=16 && box.height<=18);
      }
      assert(await page.locator(".content").evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    }
  }
  let unblock, started;
  const held = new Promise(resolve=>{unblock=resolve});
  const arrived = new Promise(resolve=>{started=resolve});
  await page.route("**/forecasts/filter-values", async route => {
    const body=route.request().postDataJSON();
    if(body.column !== "Mağaza") return route.continue();
    const response=await route.fetch();
    started(); await held; await route.fulfill({response});
  });
  await field("Seri filtresi").selectOption("Mağaza");
  await arrived;
  await field("Seri filtresi").selectOption("Bölge");
  const choices=field("Filtre değeri");
  await choices.selectOption({label:"Bölge 2"});
  const delivered=page.waitForResponse(response=>response.url().endsWith("/filter-values") && response.request().postDataJSON().column==="Mağaza");
  unblock(); await delivered;
  await page.evaluate(()=>new Promise(requestAnimationFrame));
  assert.equal(await choices.inputValue(),"1Bölge 2");
  assert.equal(await choices.locator("option").count(),5);
  await field("Filtre değeri ara").fill("bulunmayan");
  await page.getByRole("status").filter({hasText:"Aramayla eşleşen değer yok"}).waitFor();
} finally { await browser.close(); }
