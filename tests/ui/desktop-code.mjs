import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { resolve, join } from "node:path";
import { enterCode, suggestions } from "./code-editor.mjs";

const { _electron } = createRequire(new URL("../../build/h9-browser/package.json",import.meta.url))("playwright-core");
const [input,isolated] = process.argv.slice(2);
const env = {...process.env,APPDATA:isolated,LOCALAPPDATA:isolated,FLOEM_DEV_URL:""};
delete env.ELECTRON_RUN_AS_NODE;
const app = await _electron.launch({timeout:25000, executablePath:resolve("node_modules/electron/dist/electron.exe"),
  args:["--user-data-dir="+join(isolated,"profile"),resolve("apps/desktop"),input],
  env});
let page;
const errors = [];
try {
  page = await app.firstWindow({timeout:25000});
  page.setDefaultTimeout(12000);
  page.on("pageerror",e => errors.push(e.message));
  await page.getByTitle("Yeni FDX ölçüsü (formül çubuğu)").waitFor();
  assert.equal(await page.evaluate(() => performance.getEntriesByType("resource").some(r => /\/Monaco-.*\.js/.test(r.name))),false);
  if(process.env.FLOEM_STUDIO_OUTPUT) {
    const {mkdir}=await import("node:fs/promises");
    const dir=join(process.env.FLOEM_STUDIO_OUTPUT,process.env.FLOEM_STUDIO_PHASE || "sonra");
    await mkdir(dir,{recursive:true});
    await page.screenshot({path:join(dir,"desktop-rapor.png"),mask:[page.locator(".doc-path")],maskColor:"#101A2C"});
  }
  if (process.env.FLOEM_STUDIO_PHASE !== "once") {
    const symbols=await page.locator('svg use[href^="#fl-"]').evaluateAll(nodes=>nodes.filter(n=>n.getBoundingClientRect().width>0).map(n=>{
      const svg=n.ownerSVGElement;
      const id=n.getAttribute("href").slice(1);
      return {found:!!document.getElementById(id),size:Number(svg.getAttribute("width"))};
    }));
    assert(symbols.length>3 && symbols.every(s=>s.found));
    assert(symbols.some(s=>s.size>=16 && s.size<=24));
    for (const [width,height] of [[1366,768],[820,1180],[390,844],[1440,900]]) {
      await app.evaluate(({BrowserWindow},[w,h]) => BrowserWindow.getAllWindows()[0].setContentSize(w,h), [width,height]);
      await page.waitForFunction(w=>Math.abs(innerWidth-w)<3,width);
      const go=async name=>{
        if(width<721) await page.getByRole("button",{name:"Gezintiyi aç",exact:true}).click();
        await page.getByRole("button",{name,exact:true}).click();
      };
      await go("Tablo görünümü");
      const grid=page.getByRole("region",{name:"Tablo görünümü"});
      const sort=grid.getByRole("button",{name:"Puan",exact:true});
      await sort.click();
      await grid.locator('th[aria-sort="ascending"]').waitFor();
      if(width===390) {
        const opener=page.getByRole("button",{name:/Veri al$/}).first();
        await opener.click();
        const modal=page.getByRole("dialog").last();
        const input=modal.getByRole("textbox").first();
        await input.fill("ornek");
        await modal.getByRole("button",{name:"Kapat",exact:true}).click();
      }
      await go("Model görünümü");
      await go("Rapor görünümü");
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      if(process.env.FLOEM_STUDIO_OUTPUT) await page.screenshot({path:join(process.env.FLOEM_STUDIO_OUTPUT,"sonra","desktop-"+width+".png"),scale:"css",mask:[page.locator(".doc-path:visible")],maskColor:"#101A2C"});
    }
    await page.getByRole("button",{name:"Gezintiyi daralt"}).click();
    await page.getByRole("button",{name:"Gezintiyi genişlet"}).click();
    const opener=page.getByRole("button",{name:/Veri al$/}).first();
    await opener.click();
    const modal=page.getByRole("dialog").last();
    await modal.getByRole("button",{name:"Kapat",exact:true}).click();
    assert(await opener.evaluate(node=>document.activeElement===node));
    await page.getByRole("button",{name:"Şekil",exact:true}).click();
    const shape=page.locator(".shape-frame").last();
    await shape.press("Escape");
    const bounds=await shape.boundingBox();
    await shape.click();
    assert.deepEqual(await shape.boundingBox(),bounds);
    assert.equal(await shape.locator(".visual-head").evaluate(node=>getComputedStyle(node).backgroundColor),"rgba(0, 0, 0, 0)");
    const head=shape.locator(".visual-head");
    const box=await head.boundingBox();
    await page.mouse.move(box.x+8,box.y+7);await page.mouse.down();
    await page.mouse.move(box.x+40,box.y+32,{steps:6});await page.mouse.up();
    assert((await shape.boundingBox()).x>bounds.x);
    await shape.press("Delete");
    await shape.waitFor({state:"detached"});
  }
  await page.getByTitle("Yeni FDX ölçüsü (formül çubuğu)").click();
  await enterCode(page,"fdx","Deneme = SUM");
  await page.keyboard.type("(");
  await page.locator(".parameter-hints-widget.visible").getByText("Sütundaki sayıların toplamı").waitFor();
  await enterCode(page,"fdx","Deneme = SUM(OCRD[Puan])");
  await page.keyboard.press("Control+Enter");
  await page.getByText("Önizleme: 20",{exact:true}).waitFor();
  await page.getByTitle("Vazgeç (Esc)").click();

  await page.getByTitle("Satır düzeyi güvenlik rolleri ve FDX filtreleri").click();
  await page.getByRole("dialog",{name:"Rolleri yönet"}).getByRole("button",{name:/Yeni$/}).click();
  await enterCode(page,"rls","[Puan] = 20");
  await page.keyboard.press("Control+Enter");
  await page.getByText("Filtreye uyan satır: 1").waitFor();
  await page.getByRole("button",{name:"İptal",exact:true}).click();

  await page.getByTitle(/Floem Query düzenleyicisi:/).click();
  await page.getByRole("button",{name:"SQL dönüşümünü düzenle"}).click();
  // This is the middle SQL step: the preceding rename produced Sayi, the later output Puan is absent.
  await enterCode(page,"prepare","SELECT input.");
  await page.keyboard.press("Control+Space");
  const columns = page.locator(".suggest-widget.visible");
  await columns.getByText("Sayi",{exact:true}).first().waitFor();
  assert.equal(await columns.getByText("Puan",{exact:true}).count(),0);
  assert.equal(await columns.getByText("SlpCode",{exact:true}).count(),0);
  await page.keyboard.press("Escape");
  await enterCode(page,"prepare","SELECT Sa");
  await suggestions(page,"Sayi");
  await enterCode(page,"prepare","SELECT * FROM ");
  await page.keyboard.press("Control+Space");
  const list = page.locator(".suggest-widget.visible");
  await list.getByText("input",{exact:true}).waitFor();
  assert.equal(await list.getByText("OCRD",{exact:true}).count(),0);
  await page.keyboard.press("Escape");
  await enterCode(page,"prepare","SELECT MAX(Sayi) AS EnBuyuk FROM input");
  await page.keyboard.press("Control+Enter");
  await page.locator(".pq-sql-result").getByRole("cell",{name:"2",exact:true}).waitFor();
  assert.deepEqual(errors,[]);
} catch(e) {
  console.error("Desktop editör kabulü",errors,await page?.locator("body").innerText({timeout:2000}).then(s => s.slice(-1400)).catch(() => ""));
  throw e;
} finally {
  // Playwright closes the isolated Electron instance. Bound cleanup if Windows blocks quit in a native dialog.
  const child = app.process();
  const stop = setTimeout(() => {if (child.exitCode === null) child.kill();},5000);
  try {await app.close();} finally {clearTimeout(stop);}
}
