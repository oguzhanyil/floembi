import assert from "node:assert/strict";
import {createRequire} from "node:module";
const {chromium}=createRequire(new URL("../../build/h9-browser/package.json",import.meta.url))("playwright-core");
const [url,role,source,rid,mid]=process.argv.slice(2);
const browser=await chromium.launch({executablePath:process.env.FLOEM_TEST_BROWSER});
try {
  const context=await browser.newContext();
  const page=await context.newPage();
  const dialog=page.getByRole("dialog");
  page.setDefaultTimeout(9000);
  async function signIn(isAdmin) {
    await page.goto(url+"/workspaces/1");
    await page.getByLabel("E-posta",{exact:true}).fill(isAdmin?"yonetici@floembi.test":"izleyici@floembi.test");
    await page.getByLabel("Şifre",{exact:true}).fill(isAdmin?"Floem.Yonetici1":"Floem.Izleyici1");
    await page.getByRole("button",{name:"Oturum aç"}).press("Enter");
    await page.getByRole("heading",{name:"İçerik kataloğu"}).waitFor();
  }
  if(role==="admin") {
    await signIn(false);
    await page.getByLabel("İçerik ara").fill("Özet");
    assert.equal(await page.getByRole("button",{name:/sil ·/i}).count(),0);
    await page.getByLabel("Tür",{exact:true}).selectOption("Rapor");
    await page.getByRole("link",{name:"Özet",exact:true}).waitFor();
    await page.getByRole("button",{name:"Çıkış",exact:true}).click();
  }
  await signIn(role==="admin");
  const del=(name)=>page.getByRole("button",{name,exact:true});
  const model=del("Modeli sil · Anlam modeli · Ciro"), data=del("Veri kümesini sil · Hazırlanmış veri kümesi · Kaynak");
  for(const mode of ["light","dark"]){
    await page.getByRole("button",{name:/Tema$/}).press("Enter");
    await page.getByLabel("Uygulama renk ailesi görünümü").selectOption(mode);
    await page.getByRole("button",{name:"Kapat",exact:true}).press("Enter");
    for(const width of [1440,1366,768,390]){
      await page.setViewportSize({width,height:900});
      await data.focus();
      assert(await data.evaluate(el=>el.getBoundingClientRect().width>=32 && el.querySelector("svg").getBoundingClientRect().width===18));
      assert(await page.locator(".content").evaluate(el=>el.scrollWidth<=el.clientWidth+1));
      await data.press("Enter");
      await dialog.getByRole("link",{name:"Ciro"}).waitFor();
      await page.keyboard.press("Escape");
      await dialog.waitFor({state:"detached"});
      assert(await data.evaluate(el=>el===document.activeElement));
    }
  }
  await page.setViewportSize({width:1366,height:768});
  await model.press("Enter"); await dialog.getByRole("link",{name:"Özet"}).waitFor(); await page.keyboard.press("Escape");
  const report=del("Raporu sil · Rapor · Özet");
  await report.press("Enter");await dialog.getByRole("button",{name:"Vazgeç"}).press("Enter");
  await report.press("Enter");
  await page.route("**/catalog/report/*/removal?revision=*",r=>r.fulfill({status:503,body:"{}"}),{times:1});
  await dialog.getByRole("button",{name:"Raporu sil",exact:true}).press("Enter");
  await dialog.getByRole("alert").waitFor();await page.keyboard.press("Escape");
  for(const [action,label,route] of [[report,"Raporu sil","/api/reports/"+rid],[model,"Modeli sil","/api/datasets/"+mid+"/removal"],[data,"Veri kümesini sil","/api/prepared-datasets/"+source]]){
    await action.press("Enter");await dialog.getByRole("button",{name:label,exact:true}).press("Enter");
    await action.waitFor({state:"detached"});
    const tab=await context.newPage();await tab.goto(url+"/");
    const status=await tab.evaluate(async path=>(await fetch(path,{headers:{Authorization:"Bearer "+JSON.parse(localStorage.getItem("floem.session")).token}})).status,route);
    assert.equal(status,404);await tab.close();
  }
} finally {await browser.close()}
