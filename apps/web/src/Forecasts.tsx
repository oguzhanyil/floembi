import { FloemIcon } from "@floem/report/src/FloemIcon";
import { AssistantEntry } from "./AssistantEntry";
import { ForecastTrend } from "./ForecastTrend";
import { useEffect, useState } from "react";
import type { ForecastExperiment, ForecastRights, ForecastSettings, PreparedVersion, WebClient } from "@floem/client";
import { message } from "./ExploreResult";
import { ForecastFilter } from "./ForecastFilter";
import { Steps, MultiSelect, Feedback, Badge, OptionSelect } from "./Studio";
const stages=["Veri seç","Tahmini ayarla","Önizle","Eğit","Sonuçları incele","Yayımla"];
import { SeriesAccess, SeriesTable } from "./ForecastSeries";
import { Link, useSession } from "./session";

type Catalog = Awaited<ReturnType<WebClient["forecasts"]>>;
type Version = PreparedVersion["tables"][number];
const number = (v:number|null) => v === null ? "—" : v.toLocaleString("tr-TR", {maximumFractionDigits:3});
const pct = (v:number|null) => v === null ? "—" : number(v*100) + " %";
const statuses:Record<string,string> = {previewing:"Önizleme hazırlanıyor",ready:"Önizleme hazır",training:"Eğitiliyor",
  queued:"Eğitim sırası bekleniyor",starting:"Eğitim başlatılıyor",completed:"Eğitim tamamlandı",cancelled:"İptal edildi",failed:"Başarısız"};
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

function Configure({wid,id,version,table,onCreate,initial,sourceName}:{sourceName:string;wid:number;id:string;version:number;table:Version;onCreate:(id:string)=>void;initial?:ForecastSettings}) {
  const {client,guard} = useSession();
  const dates=table.columns.filter(c=>/^(date|timestamp)/i.test(c.type));
  const targets=table.columns.filter(c=>/^(u?int|float|half_float|double|decimal)/i.test(c.type));
  const [cfg,setCfg]=useState<ForecastSettings>(initial ?? {dataset_id:id,version,table:table.name,date:dates[0]?.name??"",
    target:targets[0]?.name??"",frequency:"monthly",aggregation:"sum",missing:"reject",horizon:3,filter_column:"",filter_value:""});
  const [error,setError]=useState(""), [busy,setBusy]=useState(false);
  const [selectedValue,setSelectedValue]=useState(() => initial?.filter_column ? (initial.filter_null ? "0" : "1"+initial.filter_value) : "");
  function field<K extends keyof ForecastSettings>(key:K,value:ForecastSettings[K]) {setCfg(c=>({...c,[key]:value}));}
  return <form className="explore-form" onSubmit={async e=>{
    e.preventDefault();setBusy(true);setError("");
    try { const r=await guard(client.createForecast(wid,cfg));onCreate(r.id); }
    catch(e){setError(message(e));}finally{setBusy(false);}
  }}>
    <p className="forecast-summary">{sourceName} · Veri v{version} · {cfg.target || "Hedef seçin"} · {{daily:"Günlük",weekly:"Haftalık",monthly:"Aylık"}[cfg.frequency]} · {cfg.horizon} {{daily:"gün",weekly:"hafta",monthly:"ay"}[cfg.frequency]}</p>
    <label>Tarih sütunu<select aria-label="Tarih sütunu" required value={cfg.date} onChange={e=>field("date",e.target.value)}>{dates.map(c=><option key={c.name}>{c.name}</option>)}</select></label>
    <label>Sayısal hedef<select aria-label="Sayısal hedef" required value={cfg.target} onChange={e=>{const target=e.target.value;setCfg(c=>({...c,target,series_by:c.series_by?.filter(k=>k!==target)}));}}>{targets.map(c=><option key={c.name}>{c.name}</option>)}</select></label>
    <label>Sıklık<select aria-label="Sıklık" value={cfg.frequency} onChange={e=>field("frequency",e.target.value as ForecastSettings["frequency"])}>
      <option value="daily">Günlük</option><option value="weekly">Haftalık</option><option value="monthly">Aylık</option></select></label>
    <label>Tahmin ufku (dönem)<input type="number" required min={1} max={60} value={cfg.horizon||""} onChange={e=>field("horizon",Number(e.target.value))}/></label>
    <details><summary>Uzman ayarları</summary><label>Dönem içi birleştirme<select aria-label="Dönem içi birleştirme" value={cfg.aggregation} onChange={e=>field("aggregation",e.target.value as ForecastSettings["aggregation"])}>
      <option value="sum">Toplam</option><option value="mean">Ortalama</option></select></label>
    <label>Boş dönemler<select aria-label="Boş dönemler" value={cfg.missing} onChange={e=>field("missing",e.target.value as ForecastSettings["missing"])}>
      <option value="reject">Eğitimi durdur</option><option value="forward">Önceki değeri kullan</option></select></label>
    <label><input type="checkbox" checked={!!cfg.automatic} onChange={e=>field("automatic",e.target.checked)}/>
      Uyumlu kaynak sürümü yayımlandığında yeniden eğit</label>
    </details><label>Seri filtresi<select aria-label="Seri filtresi" value={cfg.filter_column} onChange={e=>{setSelectedValue("");setCfg(c=>({...c,filter_column:e.target.value,filter_value:"",filter_null:false}));}}>
      <option value="">Filtre uygulanmasın</option>{table.columns.map(c=><option key={c.name}>{c.name}</option>)}</select></label>
    <MultiSelect label="Seri kırılımları" limit={8} options={table.columns.filter(c=>c.name!==cfg.date && c.name!==cfg.target &&
      /^(string|large_string|u?int|bool)/i.test(c.type)).map(c=>c.name)} values={cfg.series_by??[]} onChange={v=>field("series_by",v)}/>

    {cfg.filter_column && <ForecastFilter key={cfg.filter_column} wid={wid} settings={cfg} selected={selectedValue} onSelect={k=>{
      setSelectedValue(k);setCfg(c=>({...c,filter_null:k==="0",filter_value:k.slice(1)}));}}/>}
    {cfg.filter_column&&!selectedValue&&<span>Önizleme için bir filtre değeri seçin.</span>}
    <button disabled={busy||!cfg.date||!cfg.target||!!cfg.filter_column&&!selectedValue}>{initial ? "Yeni deneyde önizle" : "Seriyi önizle"}</button>
    {(!dates.length||!targets.length) && <span>Bu tablo için tarih ve sayısal hedef sütunu gerekir.</span>}
    {error && <span role="alert">{error}</span>}
  </form>;
}

function Source({wid,id,onCreate,initialVersion,initial,sourceName}:{sourceName:string;wid:number;id:string;onCreate:(id:string)=>void;initialVersion?:number;initial?:ForecastSettings}) {
  const {client,guard}=useSession();
  const [setup,setSetup]=useState(!!initial),[notice,setNotice]=useState("");
  const [versions,setVersions]=useState<number[]>([]),[version,setVersion]=useState(0);
  const [tables,setTables]=useState<Version[]>([]),[index,setIndex]=useState(0),[error,setError]=useState("");
  useEffect(()=>{let active=true;guard(client.preparedDataset(id)).then(s=>{
    if(active){setVersions(s.versions.map(v=>v.version));setVersion(initialVersion??s.version);}
  }).catch(e=>active&&setError(message(e)));return ()=>{active=false;};},[id,client,guard,initialVersion]);
  useEffect(()=>{if(!version)return;let active=true;guard(client.preparedVersion(id,version)).then(r=>{
    if(active){
      const chosen = initial?.version === version ? r.tables.findIndex(t => t.name === initial.table) : 0;
      setIndex(chosen);setTables(r.tables);
      if(chosen < 0){setSetup(false);setError("Deneyde kullanılan tablo bu veri sürümünde bulunamadı.");}
    }
  }).catch(e=>active&&setError(message(e)));return ()=>{active=false;};},[id,version,client,guard,initial]);
  return <><Steps labels={stages} active={setup?1:0}/>{notice&&<Feedback>{notice}</Feedback>}
    {setup ? <div className="studio-actions"><strong>{tables[index]?.name} · v{version}</strong><button onClick={()=>setSetup(false)}>Veri seçimine dön</button></div> :
    <div className="explore-actions"><label>Veri sürümü<select aria-label="Veri sürümü" value={version} onChange={e=>{
    setTables([]);setVersion(Number(e.target.value));setError("");setNotice("Sürüm değişti. Tablo ve alan seçimleri yenilendi.");}}>{versions.map(v=><option key={v} value={v}>v{v}</option>)}</select></label>
    <label>Tablo<select aria-label="Tablo" value={index} onChange={e=>{setIndex(Number(e.target.value));setNotice("Tablo değişti. Önceki alan ve filtre seçimleri temizlendi.");}}>{tables.map((t,i)=><option key={t.name} value={i}>{t.name}</option>)}</select></label>
    <button className="primary" disabled={!tables[index]} title={!tables[index]?"Önce veri sürümü ve tablosu yüklenmeli.":undefined} onClick={()=>setSetup(true)}>Tahmini ayarla</button></div>}
    {tables[index] && <div hidden={!setup}><Configure sourceName={sourceName} key={version+":"+index} wid={wid} id={id} version={version} table={tables[index]} onCreate={onCreate}
      initial={initial?.version===version && initial.table===tables[index].name ? initial : undefined}/></div>}
    {error && <p role="alert">{error}</p>}</>;
}

function Experiment({wid,id,reloadList,open,editSettings,sourceName,rawAccess}:{sourceName:string;rawAccess:boolean;wid:number;id:string;reloadList:()=>void;open:(key:string)=>void;editSettings:(row:ForecastExperiment)=>void}) {
  const {client,guard}=useSession();
  const [row,setRow]=useState<ForecastExperiment>(),[tick,setTick]=useState(0),[error,setError]=useState("");
  const [model,setModel]=useState(""),[name,setName]=useState(""),[busy,setBusy]=useState(false);
  const [reviewPreview,setReviewPreview]=useState(false);
  useEffect(()=>{
    let active=true,timer:ReturnType<typeof setTimeout>;
    async function load(){
      try {
        const r=await guard(client.forecast(wid,id));
        if(!active)return;
        setRow(r);setModel(old=>old||r.chosen||r.result?.winner||r.choices[0]||"");
        setName(old=>old||r.output_name||"");
        if(["previewing","training","starting","queued"].includes(r.status))timer=setTimeout(load,600);
        else if(r.automatic)timer=setTimeout(load,8000);
      }catch(e){if(active){setRow(undefined);setError(message(e));}}
    }
    void load();return ()=>{active=false;clearTimeout(timer);};
  },[wid,id,client,guard,tick]);
  async function act(fn:()=>Promise<unknown>){
    setBusy(true);setError("");
    try{await guard(fn());setTick(t=>t+1);reloadList();}catch(e){setError(message(e));}finally{setBusy(false);}
  }
  const stage = row?.output ? 5 : row?.status==="completed" ? 4 : ["queued","starting","training"].includes(row?.status??"") ? 3 : 2;
  const preview=row?.preview,result=reviewPreview ? null : row?.result,score=result?.models[model];
  const seriesCount = row?.settings.series_by?.length ? row.series_preview.length : preview ? 1 : 0;
  const eligible = row?.settings.series_by?.length ? row.series_preview.filter(s=>!s.reason).length : preview && !preview.reason ? 1 : 0;
  const periods = result?.future_dates ?? row?.series_results.flatMap(series=>series.future_dates ?? []) ?? [];
  const dates = [...new Set(periods)].sort();
  const seriesErrors = !reviewPreview && row ? row.series_results.flatMap(s=>{
    const best=s.winner && s.models?.[s.winner];
    return best ? [best.mae] : [];
  }) : [];
  return <section aria-label="Deney ayrıntıları">
    {error && <p role="alert">{error}</p>}
    {row && <><Steps labels={stages} active={reviewPreview ? 2 : stage}/><h2>{row.settings.table} · {row.settings.target}</h2>
      <p role="status"><Badge tone={row.status==="failed"?"error":row.status==="completed"?"good":"neutral"}>{statuses[row.status]}</Badge> · Veri sürümü {row.version} · {row.settings.horizon} dönem</p>
      <div className="studio-actions">
        {stage > 2 && !reviewPreview && (row.can_train || !!preview || row.series_preview.length>0) &&
          <button onClick={()=>setReviewPreview(true)}>Önizlemeye dön</button>}
        {(reviewPreview || stage===2) && row.can_train && <button onClick={()=>editSettings(row)}>Tahmin ayarlarına dön</button>}
        {reviewPreview && <button onClick={()=>setReviewPreview(false)}>Deneye dön</button>}
      </div>
      <p className="forecast-summary">{rawAccess?<Link to={`/prepared-datasets/${row.source}/versions/${row.version}`}>{sourceName} · Veri v{row.version}</Link>:sourceName} · {row.settings.table} · Hedef: {row.settings.target} · {row.output?`Yayımlandı · Veri v${row.output_version}`:"Yayımlanmadı"}</p>
      {dates.length>0 && <p>{row.settings.series_by?.join(" + ") || "Tek seri"} · Tahmin dönemi {dates[0]} – {dates.at(-1)} · Birim: {row.settings.target}</p>}
      {!reviewPreview && score && <p>{score.label} · Ortalama mutlak hata {number(score.mae)} {row.settings.target}{score.wape!=null && " · WAPE "+pct(score.wape)}</p>}
      {seriesErrors.length>0 && <p>{seriesErrors.length} seride seçilen modellerin MAE aralığı · {number(Math.min(...seriesErrors))} – {number(Math.max(...seriesErrors))} {row.settings.target}</p>}
      <details><summary>Veri ve tahmin ayarları</summary>
        <p>Seri kırılımı · {row.settings.series_by?.join(" + ") || "Tek seri"}</p>
        <p>{row.settings.date} · {{daily:"Günlük",weekly:"Haftalık",monthly:"Aylık"}[row.settings.frequency]} ·
          {row.settings.aggregation==="sum"?" Toplam":" Ortalama"} · {row.settings.missing==="forward"?"Boş dönemlerde önceki değer":"Boş dönemde durdur"}</p>
        {row.settings.filter_column && <p>{row.settings.filter_column} = {row.settings.filter_null ? "(boş)" : row.settings.filter_value || "(boş metin)"}</p>}
      </details>
      {row.quality==="warning" && <p role="alert">Bu veri sürümü kalite uyarısıyla yayımlanmış.</p>}
      {row.error && <p role="alert">{row.error}</p>}
      {!reviewPreview && row.can_manage && <details><summary>Yeniden eğitim ve çalışma geçmişi</summary>
        <label><input type="checkbox" checked={row.automatic} disabled={busy} onChange={e=>void act(()=>client.forecastPolicy(wid,id,e.target.checked))}/>
          Yeni uyumlu sürümle otomatik eğit</label>
        <button disabled={busy} onClick={()=>void act(async()=>{const r=await client.rerunForecast(wid,id,row.current_source);open(r.id);})}>
          Güncel kaynakla yeniden eğit (v{row.current_source})</button></details>}
      {row.history.length>1 && <label>Çalışma geçmişi<select aria-label="Çalışma geçmişi" value={id} onChange={e=>open(e.target.value)}>{row.history.map(r=>
        <option value={r.id} key={r.id}>v{r.version} · {r.trigger==="automatic"?"Otomatik":r.trigger==="manual"?"Elle":"İlk çalışma"} · {statuses[r.status]} · {r.id.slice(0,6)}</option>)}</select></label>}
      {row.can_manage && ["queued","training","previewing"].includes(row.status) && <button disabled={busy} onClick={()=>void act(()=>client.forecastAction(wid,id,"cancel"))}><FloemIcon name="stop"/> İşi iptal et</button>}
      <SeriesTable key={reviewPreview?"preview":"current"} row={row} previewOnly={reviewPreview}/>
      {reviewPreview && !preview && !row.series_preview.length && <p>Bu çalışma için görüntülenebilir bir seri önizlemesi bulunmuyor.</p>}
      {seriesCount>0 && (!result || reviewPreview) && <p>{seriesCount} seriden {eligible} tanesi eğitime uygun.</p>}
      {row.can_train && row.status==="ready" && <button className="primary" disabled={busy||!eligible}
        onClick={()=>void act(()=>client.forecastAction(wid,id,"train"))}><FloemIcon name="train"/> Uygun serileri eğit</button>}
      {preview && <><p>{preview.start} – {preview.end} · {preview.periods} dönem · {preview.missing_count} boş dönem</p>
        <details open={!result}><summary>Seri önizlemesi</summary><table><thead><tr><th>Dönem</th><th>Gerçekleşen</th><th>Eğitim girdisi</th></tr></thead>
          <tbody>{preview.samples.map(s=><tr key={s.date}><td>{s.date}</td><td>{number(s.actual)}</td><td>{number(s.used)}</td></tr>)}</tbody></table></details>
        {preview.reason && <p role="alert">{preview.reason}</p>}
        </>}
      {result && <><h3>Geçmiş dönem karşılaştırması</h3><table><thead><tr><th>Model</th><th>MAE ({row.settings.target})</th><th>WAPE</th><th>Gözlenen dönem</th></tr></thead>
        <tbody>{Object.entries(result.models).map(([k,m])=><tr key={k}><td>{m.label}</td><td>{number(m.mae)}</td><td>{pct(m.wape)}</td><td>{m.count}</td></tr>)}</tbody></table>
        <p>Referans · {names[result.baseline]} (MAE {number(result.models[result.baseline].mae)}). Holt MAE · {number(result.models.holt.mae)}. En düşük hata · {names[result.winner]}.</p></>}
      {!reviewPreview && (result||!!row.choices.length) && <label>İncelenecek model<select aria-label="İncelenecek model" value={model} onChange={e=>setModel(e.target.value)}>
        {(result?Object.keys(result.models):row.choices).map(k=><option key={k} value={k}>{names[k]}</option>)}</select></label>}
      {score && result && <><p>İlk dönem · {number(score.future[0])} {row.settings.target} · Ufuk toplamı · {number(score.future.reduce((sum,v)=>sum+v,0))} {row.settings.target}</p>
        {preview && <ForecastTrend preview={preview} dates={result.future_dates} values={score.future} unit={row.settings.target}/>}
        <details><summary>Değerlendirme dönemleri ve model ayarları</summary>
        <p>{result.runtime.model} · Python {result.runtime.python} · PyArrow {result.runtime.pyarrow}</p>
        {Object.entries(score.parameters).map(([k,v])=><span key={k}>{k} = {number(v)}　</span>)}
        <table><thead><tr><th>Son eğitim dönemi</th><th>Sınama aralığı</th><th>MAE ({row.settings.target})</th><th>WAPE</th></tr></thead>
        <tbody>{score.folds.map(f=><tr key={f.start}><td>{f.train_end}</td><td>{f.start} – {f.end}</td><td>{number(f.mae)}</td><td>{pct(f.wape)}</td></tr>)}</tbody></table></details>
        <h3>Gelecek dönem tahminleri</h3><table><thead><tr><th>Dönem</th><th>Tahmin</th></tr></thead><tbody>
          {result.future_dates.map((d,i)=><tr key={d}><td>{d}</td><td>{number(score.future[i])}</td></tr>)}</tbody></table></>}
      {!reviewPreview && (row.output ? <p>{names[row.chosen??""]} yayımlandı · Tahmin verisi v{row.output_version}. {rawAccess && <Link to={`/prepared-datasets/${row.output}/versions/${row.output_version}`}>Tahmin veri kümesini aç</Link>}</p> :
        row.choices.length>0 && <form className="explore-form" onSubmit={e=>{e.preventDefault();void act(()=>client.publishForecast(wid,id,model,name.trim()));}}>
          <p>Eğitim tamamlandı. Tahminleri yayımlamak için onayınız bekleniyor.</p>
          <label>{row.output_name?"Tahmin veri kümesinin adı":"Yeni veri kümesinin adı"}<input required maxLength={200} value={name} onChange={e=>setName(e.target.value)}/></label>
          <button disabled={busy||!name.trim()||!model}><FloemIcon name="publish"/> Tahminleri yayımla</button></form>)}
    </>}
  </section>;
}

function PublishedSource({wid,source,onPrepared}:{wid:number;source:Catalog["published_sources"][number];
  onPrepared:(id:string,version:number)=>void}) {
  const {client,guard}=useSession();
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  return <section><p>Sunucudaki v{source.version} sürümünün görünür tabloları bu çalışma alanında hazırlanmış veri kümesi olarak kullanılacak.</p>
    <button className="primary" disabled={busy} onClick={async()=>{
      setBusy(true);setError("");
      try {const r=await guard(client.prepareForecastSource(wid,source.id,source.version));onPrepared(r.id,r.version);}
      catch(e){setError(message(e));} finally {setBusy(false);}
    }}>{busy?"Veri hazırlanıyor…":"FLoemML’de kullan"}</button>{error && <p role="alert">{error}</p>}</section>;
}

export default function Forecasts({wid,initialId}:{wid:number;initialId?:string}) {
  const {client,guard}=useSession();
  const [catalog,setCatalog]=useState<Catalog>(),[id,setId]=useState(initialId??""),[source,setSource]=useState("");
  const [error,setError]=useState(""),[revision,setRevision]=useState(0);
  const [notice,setNotice]=useState("");
  const [initialVersion,setInitialVersion]=useState<number>();
  const [creating,setCreating]=useState(false),[historySearch,setHistorySearch]=useState("");
  const [resume,setResume]=useState<{experiment:string;settings:ForecastSettings}>();
  useEffect(()=>{let active=true;guard(client.forecasts(wid)).then(c=>{
    if(active){setCatalog(c);setSource(s=>s||c.sources[0]?.id||(c.published_sources[0]?`published:${c.published_sources[0].id}`:""));}
  }).catch(e=>active&&setError(message(e)));return ()=>{active=false;};},[wid,client,guard,revision]);
  useEffect(()=>{
    if(id || creating || !catalog?.experiments.some(r=>["previewing","starting","queued","training"].includes(r.status)))return;
    const timer=setTimeout(()=>setRevision(r=>r+1),2000);
    return ()=>clearTimeout(timer);
  },[id,creating,catalog]);
  const reload=()=>setRevision(r=>r+1);
  function editSettings(row:ForecastExperiment) {
    setResume({experiment:row.id,settings:{...row.settings,dataset_id:row.source,version:row.version,automatic:row.automatic}});
    setSource(row.source);setInitialVersion(row.version);setNotice("");setCreating(true);setId("");
  }
  function selectExperiment(key:string) {
    setResume(undefined);setCreating(!key);setId(key);
  }
  const historyRows=catalog?.experiments.filter(r=>(r.target+" "+r.name+" "+statuses[r.status]).toLocaleLowerCase("tr").includes(historySearch.toLocaleLowerCase("tr").trim())) ?? [];
  const published=catalog?.published_sources.find(s=>source===`published:${s.id}`);
  return <main className="page-wrap explore forecasts"><Link to={`/workspaces/${wid}`}>Çalışma alanına dön</Link>
    <h1>FLoemML</h1>{error && <p role="alert">{error}</p>}{catalog && <>
    <header className="studio-actions forecast-nav">
      <AssistantEntry context={{wid,source:source.startsWith("published:")?undefined:source,experiment:id||undefined}}/>
      {(id || creating) && <button onClick={()=>{setCreating(false);setId("");setResume(undefined);reload();}}><FloemIcon name="history"/> Deney geçmişi</button>}
      {catalog.permissions.train && (!creating || id) && <button className="primary" onClick={()=>selectExperiment("")}><FloemIcon name="add"/> Yeni tahmin</button>}
      {catalog.manage && <WorkspaceForecastAccess wid={wid} sources={catalog.sources}/>}
    </header>
    {!id && !creating && <section><h2>Deney geçmişi</h2>{catalog.experiments.length ? <>
      <label className="history-search">Deney ara<input type="search" value={historySearch} onChange={e=>setHistorySearch(e.target.value)}/></label>
      <div className="studio-scroll"><table className="items"><thead><tr><th>Hedef</th><th>Kaynak</th><th>Başlatma zamanı</th><th>Eğitim durumu</th></tr></thead><tbody>
      {historyRows.map(r=>
        <tr key={r.id}><td><button className="link" data-experiment={r.id} aria-label={"Deneyi aç · "+r.target+" · "+r.name} onClick={()=>selectExperiment(r.id)}>{r.target}</button></td><td>{r.name} · Veri v{r.version}</td>
          <td>{new Date(r.created_at).toLocaleString("tr-TR")}</td><td>{statuses[r.status]??r.status}</td></tr>)}</tbody></table></div>{!historyRows.length && <p role="status">Aramayla eşleşen deney yok.</p>}</> : <p>Bu çalışma alanında henüz deney yok.</p>}</section>}
    {(id || resume) && catalog.experiments.length > 0 && <OptionSelect label="Deney seç" value={id || resume?.experiment || ""} onChange={selectExperiment}
      options={[{value:"",label:"Veri seç"}, ...catalog.experiments.map(r=>({value:r.id,
        label:`${r.name} · Veri v${r.version} · ${r.target} · ${new Date(r.created_at).toLocaleString("tr-TR")} · ${r.id.slice(0,6)}`}))]}/>}
    {id && <Experiment key={id} wid={wid} id={id} rawAccess={catalog.can_open_data??catalog.manage} sourceName={catalog.experiments.find(e=>e.id===id)?.name??"Kaynak veri"} reloadList={reload} editSettings={editSettings} open={key=>{selectExperiment(key);reload();}}/>}
    {catalog.permissions.train && <div hidden={!!id || !creating}>
      {resume && <button onClick={()=>setId(resume.experiment)}>Deneye dön</button>}
      <h2>Veri seç ve tahmini ayarla</h2>{(!source||published)&&<Steps labels={stages} active={0}/>}{catalog.sources.length>0 || catalog.published_sources.length>0 ? <>
      <OptionSelect label="Veri kaynağı" value={source} onChange={value=>{
        setSource(value);setInitialVersion(undefined);setNotice("Kaynak değişti. Sürüm, tablo ve tahmin alanları yeni kaynaktan seçilecek.");
      }} options={[...catalog.sources.map(s=>({value:s.id,label:s.name,group:"Hazırlanmış veri kümeleri"})),
        ...catalog.published_sources.map(s=>({value:`published:${s.id}`,label:`${s.name} · v${s.version}`,group:"Yayımlanmış veri kümeleri"}))]}/>
      {notice&&<Feedback>{notice}</Feedback>}
      {published ? <PublishedSource key={source} wid={wid} source={published} onPrepared={(id,v)=>{
        setCatalog(c=>c&&!c.sources.some(s=>s.id===id)?{...c,sources:[...c.sources,{id,name:published.name}]}:c);
        setInitialVersion(v);setSource(id);reload();
      }}/> : source && <Source sourceName={catalog.sources.find(s=>s.id===source)?.name??"Kaynak veri"} key={source+":"+(resume?.experiment??"")} wid={wid} id={source} initialVersion={initialVersion}
        initial={resume?.settings.dataset_id===source && resume.settings.version===initialVersion ? resume.settings : undefined}
        onCreate={key=>{selectExperiment(key);reload();}}/>}</> :
      <p>Bu çalışma alanında tahmin için kullanılabilecek yayımlanmış veri kümesi bulunmuyor.</p>}</div>}
    </>}</main>;
}

function WorkspaceForecastAccess({wid,sources}:{wid:number;sources:Catalog["sources"]}) {
  return <details className="forecast-access"><summary><FloemIcon name="settings"/> Yönetim</summary>
    <Access wid={wid}/><SeriesAccess wid={wid} sources={sources}/></details>;
}
