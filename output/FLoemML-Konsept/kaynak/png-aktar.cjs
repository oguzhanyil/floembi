// Ortamda Playwright Core ve Edge veya Chromium gerekir. Kaynak HTML'ler çevrimdışı açılır.
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const { chromium } = require(process.env.FLOEM_PLAYWRIGHT || "playwright-core");
const root = path.resolve(__dirname, "..");
const exe = process.env.FLOEM_BROWSER || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const targets = [
  {name:"sunum", width:1280, height:720, scale:1.5},
  {name:"linkedin", width:1200, height:628, scale:2},
  {name:"mobil", width:390, height:600, scale:2}
];

async function render() {
  const browser = await chromium.launch({executablePath:exe, headless:true});
  try {
    for (const {name,width,height,scale} of targets) {
      const page = await browser.newPage({viewport:{width,height},deviceScaleFactor:scale,locale:"tr-TR"});
      await page.route(/^https?:/, route => route.abort());
      const folder = path.join(root,"png",name);
      fs.mkdirSync(folder,{recursive:true});
      for (const file of fs.readdirSync(path.join(root,"ekranlar")).filter(x=>x.endsWith(".html")).sort()) {
        await page.goto(pathToFileURL(path.join(root,"ekranlar",file)).href);
        await page.evaluate(()=>document.fonts.ready);
        assert.equal(await page.locator(".concept").innerText(),"FLoemML konsepti · Sentetik veri");
        const mentions = (await page.locator("body").innerText()).match(/floemml/gi) || [];
        assert.ok(mentions.length>0 && mentions.every(m=>m==="FLoemML"), "Ürün adının yazımı");
        const bounds = await page.evaluate(()=>{
          const bad = [...document.querySelectorAll("body *")].filter(el=>{
            if (el.closest(".brand") || el instanceof SVGElement) return false;
            const r=el.getBoundingClientRect();
            return r.width>0 && (r.right>innerWidth+1 || r.left < -1);
          }).map(el=>el.className);
          return {width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,bad};
        });
        if (process.argv.includes("--olc")) {
          console.log(name,file,bounds,await page.locator(".work,.intro,.flow,.page-title,.two,.card,.action-row").evaluateAll(els=>els.map(e=>[e.className,Math.round(e.getBoundingClientRect().y),Math.round(e.getBoundingClientRect().height)])));
          continue;
        }
        assert.equal(bounds.width,width, file+" yatay taşma");
        assert.deepEqual(bounds.bad,[],file+" ekran dışına taşan öğeler");
        if (name!=="mobil") assert.ok(bounds.height<=height, file+" dikey taşma "+bounds.height+" > "+height);
        const out=path.join(folder,file.replace(/\.html$/, ".png"));
        await page.screenshot({path:out, fullPage:name==="mobil", animations:"disabled"});
        const png=fs.readFileSync(out);
        assert.equal(png.readUInt32BE(16),width*scale);
        assert.equal(png.readUInt32BE(20),(name==="mobil"?bounds.height:height)*scale);
        console.log(name,file,png.readUInt32BE(16),png.readUInt32BE(20));
        if(file.startsWith("03")) {
          await page.locator("summary").click();
          assert.equal(await page.locator("details").getAttribute("open"),"");
        }
        if(file.startsWith("05")) {
          await page.locator(".result-act button").click();
          assert.equal(await page.locator("dialog").isVisible(),true);
          await page.locator("dialog button").click();
        }
      }
      await page.close();
    }
  } finally {await browser.close();}
}
render().catch(error=>{console.error(error);process.exitCode=1;});
