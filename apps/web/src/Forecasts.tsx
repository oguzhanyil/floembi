import { useEffect, useState } from "react";
import type { ForecastExperiment, ForecastRights, ForecastSettings, PreparedVersion, WebClient } from "@floem/client";
import { message } from "./ExploreResult";
import { SeriesAccess, SeriesTable } from "./ForecastSeries";
import { Link, useSession } from "./session";

type Catalog = Awaited<ReturnType<WebClient["forecasts"]>>;
type Version = PreparedVersion["tables"][number];
const number = (v:number|null) => v === null ? "—" : v.toLocaleString("tr-TR", {maximumFractionDigits:3});
const pct = (v:number|null) => v === null ? "—" : number(v*100) + " %";
const statuses:Record<string,string> = {previewing:"Önizleme hazırlanıyor",ready:"Önizleme hazır",training:"Eğitiliyor",
  queued:"Eğitim sırası bekleniyor",completed:"Eğitim tamamlandı",cancelled:"İptal edildi",failed:"Başarısız"};
const names:Record<string,string> = {best:"Her serinin en düşük MAE veren modeli",last:"Son değer",holt:"Holt düzey ve eğilim",seasonal:"Mevsimsel tekrar"};
const blankRights = {train:false,results:false,publish:false};

function Access({wid}:{wid:number}) {
  const {client,guard} = useSession();
  const [email,setEmail] = useState(""), [rights,setRights] = useState<ForecastRights>(blankRights);
  const [info,setInfo] = useState("");
  return <details><summary>Deney yetkileri</summary><form className="explore-form" onSubmit={async e=>{
    e.preventDefault();
    try { await guard(client.forecastRights(wid,email,rights)); setInfo("Üyenin yetkileri kaydedildi."); }
    catch(e){setInfo(message(e));}
  }}>
    <label>Çalışma alanı üyesinin e-postası<input required type="email" value={email} onChange={e=>{setEmail(e.target.value);setInfo("");}}/></label>
    {([["train","Eğitim"],["results","Sonuçları inceleme"],["publish","Tahmin yayımlama"]] as const).map(([key,label])=>
      <label key={key}><input type="checkbox" checked={rights[key]} onChange={e=>setRights({...rights,[key]:e.target.checked})}/>{label}</label>)}
    <button>Yetkileri kaydet</button>{info && <span role="status">{info}</span>}
  </form></details>;
}

function Configure({wid,id,version,table,onCreate}:{wid:number;id:string;version:number;table:Version;onCreate:(id:string)=>void}) {
  const {client,guard} = useSession();
  const dates=table.columns.filter(c=>/^(date|timestamp)/i.test(c.type));
  const targets=table.columns.filter(c=>/^(u?int|float|half_float|double|decimal)/i.test(c.type));
  const [cfg,setCfg]=useState<ForecastSettings>({dataset_id:id,version,table:table.name,date:dates[0]?.name??"",
    target:targets[0]?.name??"",frequency:"monthly",aggregation:"sum",missing:"reject",horizon:3,filter_column:"",filter_value:""});
  const [error,setError]=useState(""), [busy,setBusy]=useState(false);
  function field<K extends keyof ForecastSettings>(key:K,value:ForecastSettings[K]) {setCfg(c=>({...c,[key]:value}));}
  return <form className="explore-form" onSubmit={async e=>{
    e.preventDefault();setBusy(true);setError("");
    try { const r=await guard(client.createForecast(wid,cfg));onCreate(r.id); }
    catch(e){setError(message(e));}finally{setBusy(false);}
  }}>
    <label>Tarih sütunu<select aria-label="Tarih sütunu" required value={cfg.date} onChange={e=>field("date",e.target.value)}>{dates.map(c=><option key={c.name}>{c.name}</option>)}</select></label>
    <label>Sayısal hedef<select aria-label="Sayısal hedef" required value={cfg.target} onChange={e=>field("target",e.target.value)}>{targets.map(c=><option key={c.name}>{c.name}</option>)}</select></label>
    <label>Sıklık<select aria-label="Sıklık" value={cfg.frequency} onChange={e=>field("frequency",e.target.value as ForecastSettings["frequency"])}>
      <option value="daily">Günlük</option><option value="weekly">Haftalık</option><option value="monthly">Aylık</option></select></label>
    <label>Dönem içi birleştirme<select aria-label="Dönem içi birleştirme" value={cfg.aggregation} onChange={e=>field("aggregation",e.target.value as ForecastSettings["aggregation"])}>
      <option value="sum">Toplam</option><option value="mean">Ortalama</option></select></label>
    <label>Tahmin ufku (dönem)<input type="number" required min={1} max={60} value={cfg.horizon||""} onChange={e=>field("horizon",Number(e.target.value))}/></label>
    <label>Boş dönemler<select aria-label="Boş dönemler" value={cfg.missing} onChange={e=>field("missing",e.target.value as ForecastSettings["missing"])}>
      <option value="reject">Eğitimi durdur</option><option value="forward">Önceki değeri kullan</option></select></label>
    <label>Seri filtresi<select aria-label="Seri filtresi" value={cfg.filter_column} onChange={e=>field("filter_column",e.target.value)}>
      <option value="">Filtre uygulanmasın</option>{table.columns.map(c=><option key={c.name}>{c.name}</option>)}</select></label>
    <fieldset><legend>Seri kırılımları</legend>{table.columns.filter(c=>c.name!==cfg.date && c.name!==cfg.target &&
      /^(string|large_string|u?int|bool)/i.test(c.type)).map(c=><label key={c.name}><input type="checkbox"
      checked={cfg.series_by?.includes(c.name)??false} onChange={e=>field("series_by",e.target.checked?
        [...cfg.series_by??[],c.name]:(cfg.series_by??[]).filter(k=>k!==c.name))}/>{c.name}</label>)}</fieldset>
    <label><input type="checkbox" checked={!!cfg.automatic} onChange={e=>field("automatic",e.target.checked)}/>
      Uyumlu kaynak sürümü yayımlandığında yeniden eğit</label>
    {cfg.filter_column && <label>Filtre değeri<input value={cfg.filter_value} onChange={e=>field("filter_value",e.target.value)}/></label>}
    <button disabled={busy||!cfg.date||!cfg.target}>Seriyi önizle</button>
    {(!dates.length||!targets.length) && <span>Bu tablo için tarih ve sayısal hedef sütunu gerekir.</span>}
    {error && <span role="alert">{error}</span>}
  </form>;
}

function Source({wid,id,onCreate}:{wid:number;id:string;onCreate:(id:string)=>void}) {
  const {client,guard}=useSession();
  const [versions,setVersions]=useState<number[]>([]),[version,setVersion]=useState(0);
  const [tables,setTables]=useState<Version[]>([]),[index,setIndex]=useState(0),[error,setError]=useState("");
  useEffect(()=>{let active=true;guard(client.preparedDataset(id)).then(s=>{
    if(active){setVersions(s.versions.map(v=>v.version));setVersion(s.version);}
  }).catch(e=>active&&setError(message(e)));return ()=>{active=false;};},[id,client,guard]);
  useEffect(()=>{if(!version)return;let active=true;guard(client.preparedVersion(id,version)).then(r=>{
    if(active){setIndex(0);setTables(r.tables);}
  }).catch(e=>active&&setError(message(e)));return ()=>{active=false;};},[id,version,client,guard]);
  return <><div className="explore-actions"><label>Veri sürümü<select aria-label="Veri sürümü" value={version} onChange={e=>{
    setTables([]);setVersion(Number(e.target.value));setError("");}}>{versions.map(v=><option key={v} value={v}>v{v}</option>)}</select></label>
    <label>Tablo<select aria-label="Tablo" value={index} onChange={e=>setIndex(Number(e.target.value))}>{tables.map((t,i)=><option key={t.name} value={i}>{t.name}</option>)}</select></label></div>
    {tables[index] && <Configure key={version+":"+index} wid={wid} id={id} version={version} table={tables[index]} onCreate={onCreate}/>}
    {error && <p role="alert">{error}</p>}</>;
}

function Experiment({wid,id,reloadList,open}:{wid:number;id:string;reloadList:()=>void;open:(key:string)=>void}) {
  const {client,guard}=useSession();
  const [row,setRow]=useState<ForecastExperiment>(),[tick,setTick]=useState(0),[error,setError]=useState("");
  const [model,setModel]=useState(""),[name,setName]=useState(""),[busy,setBusy]=useState(false);
  useEffect(()=>{
    let active=true,timer:ReturnType<typeof setTimeout>;
    async function load(){
      try {
        const r=await guard(client.forecast(wid,id));
        if(!active)return;
        setRow(r);setModel(old=>old||r.chosen||r.result?.winner||r.choices[0]||"");
        setName(old=>old||r.output_name||"");
        if(["previewing","training","queued"].includes(r.status))timer=setTimeout(load,600);
        else if(r.automatic)timer=setTimeout(load,8000);
      }catch(e){if(active){setRow(undefined);setError(message(e));}}
    }
    void load();return ()=>{active=false;clearTimeout(timer);};
  },[wid,id,client,guard,tick]);
  async function act(fn:()=>Promise<unknown>){
    setBusy(true);setError("");
    try{await guard(fn());setTick(t=>t+1);reloadList();}catch(e){setError(message(e));}finally{setBusy(false);}
  }
  const preview=row?.preview,result=row?.result,score=result?.models[model];
  return <section aria-label="Deney ayrıntıları">
    {error && <p role="alert">{error}</p>}
    {row && <><h2>{row.settings.table} · {row.settings.target}</h2>
      <p role="status">{statuses[row.status]} · Veri sürümü {row.version} · {row.settings.horizon} dönem</p>
      <details><summary>Veri ve tahmin ayarları</summary>
        <p>Kaynak {row.source} · v{row.version}</p>
        <p>{row.settings.date} · {{daily:"Günlük",weekly:"Haftalık",monthly:"Aylık"}[row.settings.frequency]} ·
          {row.settings.aggregation==="sum"?" Toplam":" Ortalama"} · {row.settings.missing==="forward"?"Boş dönemlerde önceki değer":"Boş dönemde durdur"}</p>
        {row.settings.filter_column && <p>{row.settings.filter_column} = {row.settings.filter_value}</p>}
      </details>
      {row.quality==="warning" && <p role="alert">Bu veri sürümü kalite uyarısıyla yayımlanmış.</p>}
      {row.error && <p role="alert">{row.error}</p>}
      {row.can_manage && <details><summary>Yeniden eğitim ve çalışma geçmişi</summary>
        <label><input type="checkbox" checked={row.automatic} disabled={busy} onChange={e=>void act(()=>client.forecastPolicy(wid,id,e.target.checked))}/>
          Yeni uyumlu sürümle otomatik eğit</label>
        <button disabled={busy} onClick={()=>void act(async()=>{const r=await client.rerunForecast(wid,id,row.current_source);open(r.id);})}>
          Güncel kaynakla yeniden eğit (v{row.current_source})</button></details>}
      {row.history.length>1 && <label>Çalışma geçmişi<select aria-label="Çalışma geçmişi" value={id} onChange={e=>open(e.target.value)}>{row.history.map(r=>
        <option value={r.id} key={r.id}>v{r.version} · {r.trigger==="automatic"?"Otomatik":r.trigger==="manual"?"Elle":"İlk çalışma"} · {statuses[r.status]} · {r.id.slice(0,6)}</option>)}</select></label>}
      {row.can_manage && ["queued","training","previewing"].includes(row.status) && <button disabled={busy} onClick={()=>void act(()=>client.forecastAction(wid,id,"cancel"))}>İşi iptal et</button>}
      <SeriesTable row={row}/>
      {row.can_train && row.status==="ready" && row.series_preview.length>0 && <button className="primary" disabled={busy||row.series_preview.every(s=>s.reason)}
        onClick={()=>void act(()=>client.forecastAction(wid,id,"train"))}>Eğit ve karşılaştır</button>}
      {preview && <><p>{preview.start} – {preview.end} · {preview.periods} dönem · {preview.missing_count} boş dönem</p>
        <details open={!result}><summary>Seri önizlemesi</summary><table><thead><tr><th>Dönem</th><th>Gerçekleşen</th><th>Eğitim girdisi</th></tr></thead>
          <tbody>{preview.samples.map(s=><tr key={s.date}><td>{s.date}</td><td>{number(s.actual)}</td><td>{number(s.used)}</td></tr>)}</tbody></table></details>
        {preview.reason && <p role="alert">{preview.reason}</p>}
        {row.can_train && row.status==="ready" && <button className="primary" disabled={busy||!!preview.reason}
          onClick={()=>void act(()=>client.forecastAction(wid,id,"train"))}>Eğit ve karşılaştır</button>}</>}
      {result && <><h3>Geçmiş dönem karşılaştırması</h3><table><thead><tr><th>Model</th><th>MAE</th><th>WAPE</th><th>Gözlenen dönem</th></tr></thead>
        <tbody>{Object.entries(result.models).map(([k,m])=><tr key={k}><td>{m.label}</td><td>{number(m.mae)}</td><td>{pct(m.wape)}</td><td>{m.count}</td></tr>)}</tbody></table>
        <p>{result.winner==="holt"?"Holt modeli en düşük MAE değerini verdi.":"Holt modeli referansı geçemedi."} Önerilen model: {names[result.winner]}.</p></>}
      {(result||!!row.choices.length) && <label>İncelenecek model<select aria-label="İncelenecek model" value={model} onChange={e=>setModel(e.target.value)}>
        {(result?Object.keys(result.models):row.choices).map(k=><option key={k} value={k}>{names[k]}</option>)}</select></label>}
      {score && result && <><details><summary>Değerlendirme dönemleri ve model ayarları</summary>
        <p>{result.runtime.model} · Python {result.runtime.python} · PyArrow {result.runtime.pyarrow}</p>
        {Object.entries(score.parameters).map(([k,v])=><span key={k}>{k} = {number(v)}　</span>)}
        <table><thead><tr><th>Son eğitim dönemi</th><th>Sınama aralığı</th><th>MAE</th><th>WAPE</th></tr></thead>
        <tbody>{score.folds.map(f=><tr key={f.start}><td>{f.train_end}</td><td>{f.start} – {f.end}</td><td>{number(f.mae)}</td><td>{pct(f.wape)}</td></tr>)}</tbody></table></details>
        <h3>Gelecek dönem tahminleri</h3><table><thead><tr><th>Dönem</th><th>Tahmin</th></tr></thead><tbody>
          {result.future_dates.map((d,i)=><tr key={d}><td>{d}</td><td>{number(score.future[i])}</td></tr>)}</tbody></table></>}
      {row.output ? <p>{names[row.chosen??""]} yayımlandı · Tahmin verisi v{row.output_version}. {row.choices.length>0 && <Link to={`/prepared-datasets/${row.output}`}>Tahmin veri kümesini aç</Link>}</p> :
        row.choices.length>0 && <form className="explore-form" onSubmit={e=>{e.preventDefault();void act(()=>client.publishForecast(wid,id,model,name.trim()));}}>
          <p>Eğitim tamamlandı. Tahminleri yayımlamak için onayınız bekleniyor.</p>
          <label>{row.output_name?"Tahmin veri kümesinin adı":"Yeni veri kümesinin adı"}<input required maxLength={200} value={name} onChange={e=>setName(e.target.value)}/></label>
          <button disabled={busy||!name.trim()||!model}>Tahminleri yayımla</button></form>}
    </>}
  </section>;
}

export default function Forecasts({wid}:{wid:number}) {
  const {client,guard}=useSession();
  const [catalog,setCatalog]=useState<Catalog>(),[id,setId]=useState(""),[source,setSource]=useState("");
  const [error,setError]=useState(""),[revision,setRevision]=useState(0);
  useEffect(()=>{let active=true;guard(client.forecasts(wid)).then(c=>{
    if(active){setCatalog(c);setSource(s=>s||c.sources[0]?.id||"");}
  }).catch(e=>active&&setError(message(e)));return ()=>{active=false;};},[wid,client,guard,revision]);
  const reload=()=>setRevision(r=>r+1);
  return <main className="page-wrap explore forecasts"><Link to={`/workspaces/${wid}`}>Çalışma alanına dön</Link>
    <h1>FLoemML</h1>{error && <p role="alert">{error}</p>}{catalog && <>
    {catalog.experiments.length>0 && <label>Deney seç<select aria-label="Deney seç" value={id} onChange={e=>setId(e.target.value)}>
      <option value="">Veri seç</option>{catalog.experiments.map(r=><option key={r.id} value={r.id}>
        {r.name} v{r.version} · {r.target} · {new Date(r.created_at).toLocaleString("tr-TR")} · {r.id.slice(0,6)}</option>)}</select></label>}
    {id ? <Experiment key={id} wid={wid} id={id} reloadList={reload} open={key=>{setId(key);reload();}}/> : catalog.permissions.train && <>
      <h2>Veri seç ve tahmini ayarla</h2>{catalog.sources.length>0 ? <>
      <label>Hazırlanmış veri kümesi<select aria-label="Hazırlanmış veri kümesi" value={source} onChange={e=>setSource(e.target.value)}>
        {catalog.sources.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
      {source && <Source key={source} wid={wid} id={source} onCreate={key=>{setId(key);reload();}}/>}</> :
      <p>Deney oluşturmak için çalışma alanına hazırlanmış bir veri kümesi yayımlayın.</p>}</>}
    {!catalog.permissions.train && !catalog.experiments.length && <p>Bu çalışma alanında henüz deney yok.</p>}
    {catalog.manage && <><Access wid={wid}/><SeriesAccess wid={wid} sources={catalog.sources}/></>}</>}</main>;
}
