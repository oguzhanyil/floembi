import { strict as assert } from "node:assert";
import { createRequire } from "node:module";

const { chromium } = createRequire(new URL("../../build/h9-browser/package.json", import.meta.url))("playwright-core");
const browser = await chromium.launch({ executablePath: process.env.FLOEM_TEST_BROWSER });
const page = await browser.newPage();
page.setDefaultTimeout(15000);
const url = process.argv[2];
const button = name => page.getByRole("button",{name,exact:true});
const label = name => page.getByLabel(name,{exact:true});
const errors = [];
page.on("pageerror", e => errors.push(e.message));
try {
  await page.goto(url+"/workspaces/1");
  await label("E-posta").fill("yonetici@floembi.test");
  await label("Şifre").fill("Floem.Yonetici1");
  await button("Oturum aç").click();
  await page.getByRole("link",{name:"FLoemML",exact:true}).click();
  await page.getByText("Bu çalışma alanında henüz deney yok.",{exact:true}).waitFor();
  await button("Yeni tahmin").click();
  await label("Veri kaynağı").selectOption({label:"Mağaza satışları · v1"});
  await button("FLoemML’de kullan").click();
  await button("Tahmini ayarla").click();
  await label("Sıklık").selectOption("daily");
  await label("Seri filtresi").selectOption("Bölge");
  await label("Filtre değeri ara").fill("Do");
  await label("Filtre değeri").selectOption({label:"Doğu"});
  await button("Seriyi önizle").click();
  await page.getByText("70 dönem", {exact:false}).first().waitFor();
  const experimentId = await label("Deney seç").inputValue();
  const jobWrites = [];
  page.on("request", r => {
    if (r.method() === "POST" && /\/forecasts(?:$|\/[^/]+\/(train|cancel|runs)$)/.test(r.url())) jobWrites.push(r.url());
  });
  await button("Uygun serileri eğit").click();
  await page.getByText("Eğitiliyor",{exact:true}).waitFor();
  await button("Önizlemeye dön").click();
  const steps = page.getByRole("list",{name:"Deney ilerlemesi"});
  assert.equal(await steps.locator('[aria-current="step"]').innerText(),"Önizle");
  await page.getByRole("columnheader",{name:"Eğitim girdisi"}).waitFor();
  await button("Tahmin ayarlarına dön").click();
  await button("Yeni deneyde önizle").waitFor();
  assert.equal(await label("Sıklık").inputValue(),"daily");
  assert.equal(await label("Filtre değeri").inputValue(),"1Doğu");
  await label("Tahmin ufku (dönem)").fill("4");
  await button("Deneye dön").click();
  assert.equal(await label("Deney seç").inputValue(),experimentId);
  await page.getByRole("heading",{name:"Geçmiş dönem karşılaştırması"}).waitFor();
  assert.deepEqual(jobWrites,[url+"/api/workspaces/1/forecasts/"+experimentId+"/train"]);
  await label("İncelenecek model").selectOption("last");
  await label("Yeni veri kümesinin adı").fill("Beklenen talep");
  const published = page.waitForResponse(r=>r.url().endsWith("/publish") && r.ok());
  await button("Tahminleri yayımla").click();
  const {prepared_id} = await (await published).json();
  await page.getByRole("link",{name:"Tahmin veri kümesini aç"}).click();
  await page.getByRole("heading",{name:"Beklenen talep"}).waitFor();
  // Mevcut bağlı-model yayın sözleşmesini kullan, gerçek görüntüleyicinin sorgusunu ve kartını kontrol et.
  const report = await page.evaluate(async key=>{
    const hdr={"Content-Type":"application/json",Authorization:"Bearer "+JSON.parse(localStorage.getItem("floem.session")).token};
    const data={target:{model_name:"Talep modeli",report_name:"Talep planı",prepared_id:key},
      semantic_model:{model:{ad:"Talep modeli"},tablolar:[{ad:"Tahmin",kaynak:{tablo:"t"},
        sutunlar:[{ad:"Adet",kaynak:"Tahmin",tip:"double"},{ad:"Dönem",tip:"string"}],
        olculer:[{ad:"Tahmin toplamı",ifade:"SUM('Tahmin'[Adet])"}]}]},
      report:{version:1,pages:[{id:"p",name:"Gelecek dönem",width:1000,height:600,visuals:[
        {id:"öngörü",type:"card",title:"Gelecek üç gün",x:20,y:20,w:260,h:160,format:{},group:[],
          values:[{measure:"Tahmin toplamı"}],filters:[{table:"Tahmin",column:"Dönem",op:"in",values:["Tahmin"]}]}]}]}};
    const res=await fetch("/api/workspaces/1/semantic-publications",{method:"POST",headers:hdr,body:JSON.stringify(data)});
    if(!res.ok)throw Error("Semantik model yayını "+res.status+" "+await res.text());
    return (await res.json()).report_id;
  }, prepared_id);
  const query=page.waitForResponse(r=>r.url().endsWith("/query") && r.ok());
  await page.goto(url+"/reports/"+report);
  assert.deepEqual((await (await query).json()).rows,[[210]]);
  await page.locator(".v-card-value").filter({hasText:"210"}).waitFor();
  await page.goto(url+"/workspaces/1");
  await page.getByRole("link",{name:"FLoemML",exact:true}).click();
  await button("Yeni tahmin").click();
  await label("Veri kaynağı").selectOption({label:"Mağaza satışları"});
  await button("Tahmini ayarla").click();
  await label("Sıklık").selectOption("daily");
  await label("Bölge").check();
  await page.getByText("Uzman ayarları",{exact:true}).click();
  await label("Uyumlu kaynak sürümü yayımlandığında yeniden eğit").check();
  await button("Seriyi önizle").click();
  await page.getByRole("heading",{name:"Seri önizlemesi"}).waitFor();
  await button("Uygun serileri eğit").click();
  await page.getByRole("heading",{name:"Seri sonuçları"}).waitFor();
  await button("Önizlemeye dön").click();
  await page.getByRole("heading",{name:"Seri önizlemesi"}).waitFor();
  assert.equal(await page.getByRole("heading",{name:"Seri sonuçları"}).isVisible(),false);
  await button("Deneye dön").click();
  await page.getByRole("heading",{name:"Seri sonuçları"}).waitFor();
  await label("İncelenecek seri").selectOption({label:"Bölge = Doğu"});
  await page.getByText("Aday modeller ve sınama dönemleri").click();
  await label("Yeni veri kümesinin adı").fill("Bölgesel tahminler");
  await button("Tahminleri yayımla").click();
  await page.getByRole("link",{name:"Tahmin veri kümesini aç"}).waitFor();
  const groupedId = await label("Deney seç").inputValue();
  await button("Önizlemeye dön").click();
  await button("Tahmin ayarlarına dön").click();
  assert.equal(await label("Deney seç").inputValue(),groupedId);
  await button("Yeni deneyde önizle").waitFor();
  assert(await label("Bölge").isChecked());
  await page.getByText("Uzman ayarları",{exact:true}).click();
  assert(await label("Uyumlu kaynak sürümü yayımlandığında yeniden eğit").isChecked());
  await label("Tahmin ufku (dönem)").fill("5");
  await label("Uyumlu kaynak sürümü yayımlandığında yeniden eğit").uncheck();
  await button("Yeni deneyde önizle").click();
  await page.getByRole("heading",{name:"Seri önizlemesi"}).waitFor();
  assert.notEqual(await label("Deney seç").inputValue(),groupedId);
  await page.getByRole("status").filter({hasText:"5 dönem"}).waitFor();
  await label("Deney seç").selectOption(groupedId);
  await page.getByRole("link",{name:"Tahmin veri kümesini aç"}).waitFor();
  await page.getByRole("status").filter({hasText:"3 dönem"}).waitFor();
  assert.deepEqual(errors,[]);
} catch(e) {
  console.error("FLoemML kabul testi",errors,(await page.locator("main").last().innerText({timeout:1000}).catch(()=>"")).slice(0,700));
  throw e;
} finally { await browser.close(); }
