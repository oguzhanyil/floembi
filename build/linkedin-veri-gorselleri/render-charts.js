const months = ['May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki'];
const internet = [360, 400, 440, 495, 600, 670];
const store = [550, 535, 530, 520, 545, 555];
const weekdays = ['Pazartesi', 'Salı', 'Çarşamba', 'Perşembe', 'Cuma'];
const hours = ['08–10', '10–12', '12–14', '14–16', '16–18'];
const tickets = [[18,31,22,37,27],[21,34,26,39,28],[23,38,30,45,33],[24,40,33,54,39],[28,48,41,86,58]];
const reasons = ['Paketleme sırası', 'Taşıyıcının geç alımı', 'Eksik adres', 'Stok bekleme', 'Diğer'];
const late = [52,28,20,12,8];
const gross=18, returned=1.2, discount=.8, cost=10.4, net=gross-returned-discount, profit=net-cost;
const tr = n=>n.toLocaleString('tr-TR',{maximumFractionDigits:1});
const chartWidth=1056, chartHeight=465;
const palettes = {
  indigo:{ink:'#f5f5ed', muted:'#c1cce0', grid:'#364564', accent:'#aaf5c6', second:'#a6b9ff'},
  paper:{ink:'#262728', muted:'#55514c', grid:'#d6caba', accent:'#a44221'},
  teal:{ink:'#f5f6e9', muted:'#c0d7cb', grid:'#365c51', accent:'#d3ef74'},
  ice:{ink:'#182c46', muted:'#456177', grid:'#c4d3de', accent:'#006b61'}
};
const heatScale=['#f7e7c9','#f3cca4','#e99d75','#c86549','#843b37'];
const lineKey=(name,color,type='dot')=>'<span class="key"><i class="sample '+type+'" style="--color:'+color+'"></i>'+name+'</span>';
const cards=[
 {file:'01-Satis-Kanallari',theme:'indigo',area:'Satış',type:'ÇİZGİ GRAFİK',head:'İnternet satışları<br>eylülde mağazayı geçti.',sub:'Kanala göre satılan bisiklet',units:'Mayıs – Ekim 2026 · Adet',keys:lineKey('İnternet','#aaf5c6')+lineKey('Mağaza','#a6b9ff','dash'),figure:tr(internet.at(-1)-store.at(-1)),unit:'adet',meaning:'Ekimde internetten 670, mağazadan 555 bisiklet satıldı.'},
 {file:'02-Destek-Yogunlugu',theme:'paper',area:'Müşteri desteği',type:'ISI HARİTASI',head:'Destek talepleri<br>ne zaman yoğunlaşıyor?',sub:'Gün ve saate göre gelen talep',units:'Ekim 2026 · Hafta içi',keys:'<span>Az talep</span><span class="heatkey">'+heatScale.map(c=>'<i style="background:'+c+'"></i>').join('')+'</span><span>Çok talep</span>',figure:tr(Math.max(...tickets.flat())),unit:'talep',meaning:'Cuma günleri 14.00–16.00 aralığında, aynı günün 08.00–10.00 aralığına göre üç katı aşkın talep geldi.'},
 {file:'03-Teslimat-Gecikmeleri',theme:'teal',area:'Operasyon',type:'ÇUBUK GRAFİK',head:'Teslimatlar en çok<br>neden gecikti?',sub:'Ana nedene göre gecikme sayısı',units:'Ekim 2026 · Teslimat',keys:'<span>Her teslimat için bir ana neden</span>',figure:tr(late[0]+late[1]),unit:'/ '+late.reduce((a,b)=>a+b),meaning:'Geciken her üç teslimatın ikisinde neden paketleme sırası veya taşıyıcının geç alımıydı.'},
 {file:'04-Brut-Kar',theme:'ice',area:'Finans',type:'ŞELALE GRAFİK',head:'Net satışın ne kadarı<br>brüt kâra dönüştü?',sub:'Brüt satıştan brüt kâra',units:'Ekim 2026 · Milyon TL, KDV hariç',keys:lineKey('Satış','#45679f','chip')+lineKey('Düşülen tutar','#af5439','chip')+lineKey('Brüt kâr','#007c72','chip'),figure:'%'+tr(100*profit/net),unit:'',meaning:'16 milyon TL net satıştan maliyetler düşüldüğünde 5,6 milyon TL brüt kâr kaldı.'}
];
document.querySelector('main').innerHTML=cards.map((c,i)=>`<section class="sheet ${c.theme} active" data-name="${c.file}"><header class="head"><div class="brand"><span class="mark"></span>Floem BI</div><span class="department">${c.area}</span></header><div class="lead"><div class="topic">${c.type}</div><h1>${c.head}</h1></div><div class="chartblock"><div class="charthead"><h2>${c.sub}</h2><span class="units">${c.units}</span></div><div class="keys">${c.keys}</div><div class="chart" role="img" aria-label="${c.sub}"></div></div><div class="note"><span class="figure">${c.figure}${c.unit?'<small>'+c.unit+'</small>':''}</span><span class="meaning">${c.meaning}</span></div><footer class="foot"><span class="fiction">Pusula Pedal · Kurgusal şirket ve veriler</span><span class="stamp">floemdata.com</span></footer></section>`).join('');
const text={fontFamily:'Inter, Segoe UI, sans-serif',fontSize:25};
function axis(c){
  return {axisLabel:{color:c.muted,fontSize:26,fontFamily:text.fontFamily,margin:17,interval:0},axisLine:{show:false},axisTick:{show:false},splitLine:{show:false}};
}
function valAxis(c,max,interval){
  return {...axis(c),type:'value',min:0,max,interval,splitLine:{show:true,lineStyle:{color:c.grid,width:1.5,type:[5,6]}}};
}
function lineChart(c){
  const series=(name,values,ink,dash)=>({type:'line',name,data:values,symbol:dash?'diamond':'circle',symbolSize:dash?15:17,showSymbol:true,
    lineStyle:{width:6,color:ink,type:dash?'dashed':'solid'},itemStyle:{color:ink},endLabel:{show:true,formatter:p=>String(p.value),fontFamily:text.fontFamily,fontSize:29,fontWeight:650,color:ink,distance:12},labelLayout:{moveOverlap:'shiftY'},clip:false});
  const online=series('İnternet',internet,c.accent,false);
  online.markArea={silent:true,itemStyle:{color:'rgba(170,245,198,.075)'},data:[[{xAxis:'Eyl'},{xAxis:'Eki'}]]};
  return {grid:{left:74,right:90,top:44,bottom:61},xAxis:{...axis(c),type:'category',data:months,boundaryGap:false},yAxis:valAxis(c,800,200),series:[series('Mağaza',store,c.second,true),online]};
}
function heatChart(c){
  const values=[];
  for(let y=0;y<weekdays.length;y++)for(let x=0;x<hours.length;x++){
    const n=tickets[y][x],idx=n<26?0:n<35?1:n<48?2:n<60?3:4;
    values.push({value:[x,y,n],itemStyle:{color:heatScale[idx],borderColor:'#fbf4e8',borderWidth:6,borderRadius:10},label:{color:idx>=3?'#ffffff':'#33251f',fontWeight:n===86?750:600}});
  }
  const pieces=[{lt:26},{gte:26,lt:35},{gte:35,lt:48},{gte:48,lt:60},{gte:60}].map((limit,i)=>({...limit,color:heatScale[i]}));
  return {visualMap:{show:false,type:'piecewise',dimension:2,pieces},grid:{left:154,right:8,top:65,bottom:10},xAxis:{...axis(c),type:'category',position:'top',data:hours},yAxis:{...axis(c),type:'category',inverse:true,data:weekdays},series:[{type:'heatmap',data:values,label:{show:true,formatter:p=>p.value[2],fontSize:33,fontFamily:text.fontFamily}}]};
}
function bars(c){
  return {grid:{left:274,right:62,top:19,bottom:57},xAxis:valAxis(c,60,20),yAxis:{...axis(c),type:'category',inverse:true,data:reasons,axisLabel:{...axis(c).axisLabel,fontSize:26,margin:18,color:c.ink}},
    series:[{type:'bar',barWidth:42,data:late.map((n,i)=>({value:n,itemStyle:{color:i<2?c.accent:'#62aa99',borderRadius:[0,6,6,0]}})),label:{show:true,position:'right',distance:13,color:c.ink,fontSize:31,fontFamily:text.fontFamily,fontWeight:620}}]};
}
function waterfall(c){
  const rows=[[0,gross],[gross,gross-returned],[gross-returned,net],[0,net],[net,profit],[0,profit]];
  const names=['Brüt\nsatış','İade','İskonto','Net\nsatış','Satışların\nmaliyeti','Brüt\nkâr'];
  return {grid:{left:62,right:8,top:40,bottom:88},xAxis:{...axis(c),type:'category',data:names,axisLabel:{...axis(c).axisLabel,lineHeight:31,fontSize:25,color:c.ink}},yAxis:valAxis(c,20,5),
    series:[{type:'custom',encode:{x:0,y:[1,2]},data:rows.map((r,i)=>[i,...r]),renderItem(params,api){
      const i=api.value(0),start=api.value(1),end=api.value(2),a=api.coord([i,start]),b=api.coord([i,end]);
      const step=api.size([1,0])[0],bar=step*.55,top=Math.min(a[1],b[1]),drop=start>end;
      const color=drop?'#af5439':i===5?'#007c72':'#45679f';
      const children=[];
      if(i<rows.length-1)children.push({type:'line',shape:{x1:a[0]+bar/2,y1:b[1],x2:a[0]+step-bar/2,y2:b[1]},style:{stroke:'#738a9b',lineWidth:2,lineDash:[5,5]}});
      children.push({type:'rect',shape:{x:a[0]-bar/2,y:top,width:bar,height:Math.max(2,Math.abs(a[1]-b[1])),r:3},style:{fill:color}});
      const value=(drop?'−':'')+Math.abs(end-start).toLocaleString('tr-TR',{minimumFractionDigits:1,maximumFractionDigits:1});
      children.push({type:'text',x:a[0],y:top-11,style:{text:value,fill:c.ink,font:'620 27px Inter, Segoe UI, sans-serif',align:'center',verticalAlign:'bottom'}});
      return {type:'group',children};
    }}]};
}
async function drawCharts(){
  await document.fonts.ready;
  const options=[lineChart,heatChart,bars,waterfall];
  document.querySelectorAll('.chart').forEach((el,i)=>{
    const chart=echarts.init(el,null,{renderer:'svg',width:chartWidth,height:chartHeight});
    chart.setOption({animation:false,textStyle:text,...options[i](palettes[cards[i].theme])});
  });
  document.documentElement.dataset.ready='yes';
}
drawCharts().catch(e=>document.documentElement.dataset.error=String(e));
