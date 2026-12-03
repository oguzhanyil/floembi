import assert from "node:assert/strict";
import {createRequire} from "node:module";
import {mkdir} from "node:fs/promises";
import {join} from "node:path";
const {chromium}=createRequire(new URL("../../build/h9-browser/package.json",import.meta.url))("playwright-core");
const [url,key,model,draft]=process.argv.slice(2);
const phase=process.env.FLOEM_STUDIO_PHASE || "sonra";
const dir=process.env.FLOEM_STUDIO_OUTPUT && join(process.env.FLOEM_STUDIO_OUTPUT,phase);
if(dir) await mkdir(dir,{recursive:true});
const browser=await chromium.launch({executablePath:process.env.FLOEM_TEST_BROWSER});
try {
 for(const [role,email,password] of [["yonetici","yonetici@floembi.test","Floem.Yonetici1"],["uzman","uzman@example.test","Deneme.Uzman123"],["izleyici","izleyici@floembi.test","Floem.Izleyici1"]]) {
  const page=await browser.newPage({reducedMotion:"reduce"});
  await page.goto(url+"/workspaces/1");
  await page.getByLabel("E-posta",{exact:true}).fill(email);
  await page.getByLabel("Şifre",{exact:true}).fill(password);
  await page.getByRole("button",{name:"Oturum aç"}).click();
  const search=page.getByLabel("İçerik ara");
  for(const [width,height] of [[1366,768],[1440,900],[820,1180],[390,844]]) {
    await page.setViewportSize({width,height});
    await search.fill("Özet");
    const catalog=page.getByRole("region",{name:"İçerik kataloğu"});
    await catalog.getByRole("link",{name:"Özet",exact:true}).first().waitFor();
    await search.fill("");
    if (phase !== "once" && role !== "izleyici") {
      const management = page.locator(".studio-admin > summary").filter({hasText:"Yönetim"});
      const toolbar = page.locator(".studio-toolbar").filter({has:management});
      const bounds = await toolbar.boundingBox();
      const pos = await management.boundingBox();
      assert(Math.abs(pos.x + pos.width - bounds.x - bounds.width) < 1);
      const create = await page.locator(".studio-create > summary").boundingBox();
      assert(Math.abs(pos.height - create.height) < 1);
      if (width >= 820) assert(Math.abs(pos.y - create.y) < 1);
      const heading = page.getByRole("heading",{name:"İçerik kataloğu"});
      const before = await heading.boundingBox();
      await management.click();
      const panel = page.locator(".studio-admin:not(.studio-create) .studio-admin-panel");
      assert.equal(await panel.getByRole("button",{name:"Çalışma alanını sil"}).isVisible(),role==="yonetici");
      const open = await panel.boundingBox();
      assert(open && open.y >= pos.y + pos.height && open.x >= bounds.x - 1);
      assert(Math.abs(open.x + open.width - pos.x - pos.width) < 1);
      assert.deepEqual(await heading.boundingBox(), before);
      await page.keyboard.press("Tab");
      assert(await panel.getByRole("link").first().evaluate(el=>el===document.activeElement));
      await page.keyboard.press("Escape");
      assert(!(await panel.isVisible()) && await management.evaluate(el=>el===document.activeElement));
      await management.click();
      await heading.click({position:{x:2,y:2}});
      assert(!(await panel.isVisible()));
    }
    if(dir) await page.screenshot({path:join(dir,role+"-katalog-"+width+".png")});
    if(phase!=="once" && width===390) {
      const menu=page.getByRole("button",{name:"Gezintiyi aç",exact:true});
      await page.getByRole("button",{name:"Filtreler ve sıralama"}).click();
      await page.getByLabel("Tür",{exact:true}).selectOption("Rapor");
      await catalog.getByRole("link",{name:"Özet",exact:true}).waitFor();
      await page.getByLabel("Tür",{exact:true}).selectOption("");
      await page.getByRole("button",{name:"Filtreler ve sıralama"}).click();
      const widths=await catalog.evaluate(el=>[el.scrollWidth,el.clientWidth]);
      assert(widths[0] <= widths[1]+1);
      await menu.click();
      const drawer=page.getByRole("dialog",{name:"Gezinti"});
      await drawer.getByRole("link",{name:"Uygulamalar",exact:true}).waitFor();
      assert(await drawer.locator("a").evaluateAll(items=>items.every(a=>a.clientWidth>=a.scrollWidth-1)));
      if(dir && role==="yonetici") await page.screenshot({path:join(dir,"mobil-gezinti.png")});
      await page.keyboard.press("Escape");
      assert(await menu.evaluate(node=>document.activeElement===node));
    }
  }
  if(role!=="izleyici"){
    await page.setViewportSize({width:1440,height:900});
    if(phase!=="once") {
      await page.getByRole("button",{name:"Gezintiyi daralt"}).press("Enter");
      await page.getByRole("button",{name:"Gezintiyi genişlet"}).waitFor();
      const home=page.getByRole("link",{name:"Giriş",exact:true});
      await page.keyboard.press("Tab");
      assert(await home.evaluate(el=>el===document.activeElement));
      await page.locator(".studio-nav-tip").filter({hasText:"Giriş"}).waitFor();
      await page.getByRole("button",{name:"Gezintiyi genişlet"}).click();
      if(role==="yonetici") {
        await page.getByRole("button",{name:/Tema$/}).click();
        await page.getByLabel("Uygulama renk ailesi görünümü").selectOption("dark");
        await page.getByRole("button",{name:"Kapat",exact:true}).click();
        if(dir) await page.screenshot({path:join(dir,"katalog-koyu.png")});
        await page.getByRole("button",{name:/Tema$/}).click();
        await page.getByLabel("Uygulama renk ailesi görünümü").selectOption("light");
        await page.getByRole("button",{name:"Kapat",exact:true}).click();
      }
    }
    await page.goto(url+"/prepared-datasets/"+key);
    await page.getByRole("button",{name:"Önizleme",exact:true}).click();
    await page.getByRole("button",{name:"İlk 25 satırı önizle"}).click();
    await page.getByRole("region",{name:"Örnek veri"}).waitFor();
    if(phase!=="once" && role==="yonetici") {
      if(dir) await page.screenshot({path:join(dir,"veri-onizleme.png")});
      await page.getByRole("button",{name:"Şema",exact:true}).click();
      await page.getByRole("region",{name:"Tablo şeması"}).waitFor();
      if(dir) await page.screenshot({path:join(dir,"veri-semasi.png")});
      await page.getByRole("button",{name:"Floem Query",exact:true}).click();
      await page.getByRole("heading",{name:"Floem Query adımları"}).waitFor();
    }
  }
  if(dir && phase!=="once") {
    const surfaces={veri:"/prepared-datasets/"+key,model:"/model-drafts/"+model,taslak:"/report-drafts/"+draft,
      kesfet:"/workspaces/1/explore",floemml:"/workspaces/1/forecasts"};
    for(const [screen,route] of Object.entries(surfaces)) {
      await page.goto(url+route); await page.waitForLoadState("networkidle");
      for(const [width,height] of [[1366,768],[1440,900],[820,1180],[390,844]]) {
        await page.setViewportSize({width,height});
        await page.evaluate(()=>new Promise(requestAnimationFrame));
        await page.screenshot({path:join(dir,role+"-"+screen+"-"+width+".png")});
      }
    }
  }
  if(role==="yonetici" && phase!=="once") {
    await page.setViewportSize({width:1366,height:768});
    await page.goto(url+"/workspaces/1");
    await page.locator("summary").filter({hasText:/^Yönetim$/}).click();
    await page.getByRole("link",{name:"Floemway",exact:true}).click();
    await page.getByLabel("Floemway adı").fill("Sentetik bağlayıcı");
    for(const [route,heading] of [["/workspaces/1/developer","Geliştirici API’si"],["/workspaces/1/app","Uygulama oluştur"],
      ["/admin/users","Kullanıcılar ve yetkilendirme"],["/admin/mail","E-posta sunucusu"],["/inbox","Gelen e-postalar"]]) {
      await page.goto(url+route);
      await page.getByRole("heading",{level:1,name:heading,exact:true}).waitFor();
    }
    await page.goto(url+"/workspaces/1");
    await page.locator('a[href^="/reports/"]').filter({hasText:"Özet"}).first().click();
    const opener=page.getByRole("button",{name:"Paylaşım ve gömme",exact:true});
    await opener.click();
    await page.getByRole("dialog",{name:"Paylaşım ve gömme"}).waitFor();
    await page.keyboard.press("Escape");
    assert(await opener.evaluate(node=>document.activeElement===node));
  }
  await page.close();
 }
}finally{await browser.close();}
