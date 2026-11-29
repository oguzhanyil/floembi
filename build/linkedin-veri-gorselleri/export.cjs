const {app,BrowserWindow} = require('electron');
const path=require('node:path');
const fs=require('node:fs');
const dest=path.resolve(__dirname,'../../output/Floem-BI-LinkedIn-Gorsellestirme');
app.setPath('userData',path.join(__dirname,'render-profile'));
app.disableHardwareAcceleration();
app.commandLine.appendSwitch('force-device-scale-factor','1');
app.commandLine.appendSwitch('disable-background-networking');
const settle=()=>new Promise(done=>setTimeout(done,150));
async function run(){
  fs.mkdirSync(dest,{recursive:true});
  const win=new BrowserWindow({show:false,useContentSize:true,width:1200,height:1500,enableLargerThanScreen:true,frame:false,webPreferences:{offscreen:true,backgroundThrottling:false}});
  await win.loadFile(path.join(__dirname,'card.html'));
  const capture=win.webContents.debugger;
  capture.attach('1.3');
  await capture.sendCommand('Emulation.setDeviceMetricsOverride',{width:1200,height:1500,deviceScaleFactor:1,mobile:false});
  const js=s=>win.webContents.executeJavaScript(s);
  for(let n=0;n<50;n++){
    const state=await js('({...document.documentElement.dataset})');
    if(state.error)throw Error(state.error);
    if(state.ready)break;
    await settle();
  }
  const meta=await js(`(()=>({
    done:document.documentElement.dataset.ready, cards:cards.map(c=>c.file),
    size:[innerWidth,innerHeight], company:document.querySelector('.fiction').textContent,
    values:[internet.findIndex((n,i)=>n>store[i]),internet.at(-1)-store.at(-1),tickets[4][3],Math.max(...tickets.flat()),late.reduce((a,b)=>a+b),late[0]+late[1],net,profit,Math.round(100*profit/net)],
    charts:[...document.querySelectorAll('.chart svg')].map(s=>s.querySelectorAll('path').length)
  }))()`);
  if(!meta.done||meta.cards.length!==4||!meta.charts.every(n=>n>=6)||meta.size.join('x')!=='1200x1500')throw Error(JSON.stringify(meta));
  if(meta.values.slice(0,7).join(',')!=='4,115,86,86,120,80,16'||Math.abs(meta.values[7]-5.6)>1e-8||meta.values[8]!==35)throw Error('Data validation failure');
  for(let i=0;i<4;i++){
    const layout=await js(`(()=>{document.querySelectorAll('.sheet').forEach((s,j)=>s.classList.toggle('active',j===${i}));const s=document.querySelector('.active'),h=s.querySelector('h1').getBoundingClientRect(),g=s.querySelector('.chart').getBoundingClientRect(),n=s.querySelector('.note').getBoundingClientRect();return {heading:h.bottom,plot:g.bottom,note:n.y};})()`);
    if(layout.heading>476||layout.plot>layout.note)throw Error(JSON.stringify(layout));
    await settle();
    const page=await capture.sendCommand('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y:0,width:1200,height:1500,scale:1}});
    const bitmap=Buffer.from(page.data,'base64');
    if(bitmap.readUInt32BE(16)!==1200||bitmap.readUInt32BE(20)!==1500)throw Error('Unexpected bitmap dimensions');
    fs.writeFileSync(path.join(dest,meta.cards[i]+'.png'),bitmap);
  }
  await js("document.querySelectorAll('.sheet').forEach(x=>x.classList.add('active'))");
  const pdf=await win.webContents.printToPDF({printBackground:true,preferCSSPageSize:true,displayHeaderFooter:false,generateTaggedPDF:true,margins:{top:0,bottom:0,left:0,right:0}});
  fs.writeFileSync(path.join(dest,'Floem-BI-Gorsellestirme-Kaydirma.pdf'),pdf);
  console.log(JSON.stringify(meta));win.destroy();
}
app.whenReady().then(run).then(()=>app.exit(0)).catch(e=>{fs.writeFileSync(path.join(__dirname,'render-error.log'),String(e.stack||e));console.error(e);app.exit(1)});
