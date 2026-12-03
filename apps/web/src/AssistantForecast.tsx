import { useEffect, useState } from "react";
import type { ForecastExperiment, ForecastRights, ForecastSettings } from "@floem/client";
import { SeriesTable } from "./ForecastSeries";
import type { Command } from "./assistantCommand";
import { Link } from "./session";
import { message } from "./ExploreResult";

const statuses:Record<string,string>={previewing:"Önizleme hazırlanıyor",ready:"Önizleme hazır",queued:"Eğitim sırada",
  starting:"İş başlatılıyor",training:"Eğitiliyor",completed:"Eğitim tamamlandı",cancelled:"İptal edildi",failed:"Başarısız"};
const names:Record<string,string>={best:"Her seri için en düşük MAE",last:"Son değer",holt:"Holt",seasonal:"Mevsimsel tekrar"};
export function AssistantForecast({wid,settings,initialId,rights,command}:{
  wid:number;settings?:ForecastSettings;initialId?:string;rights:ForecastRights;command:Command;
}) {
  const [id,setId]=useState(initialId??""),[row,setRow]=useState<ForecastExperiment>(),[tick,setTick]=useState(0);
  const [error,setError]=useState(""),[busy,setBusy]=useState(false),[model,setModel]=useState(""),[name,setName]=useState("");
  const [horizon,setHorizon]=useState(settings?.horizon??1),[missing,setMissing]=useState<ForecastSettings["missing"]>(settings?.missing??"reject");
  const [output,setOutput]=useState<{prepared_id:string;version:number}>();
  useEffect(()=>{
    if(!id)return;
    let active=true, timer:ReturnType<typeof setTimeout>;
    async function read(){
      try{const r=await command("forecast.status",{experiment_id:id});
        if(!active)return;setRow(r);
        setModel(m=>r.choices.includes(m)?m:(r.chosen??r.result?.winner??r.choices[0]??""));
        setName(n=>n||r.output_name||"");
        if(["previewing","queued","starting","training"].includes(r.status))timer=setTimeout(read,900);
      }catch(e){if(active){setError(message(e));setRow(undefined);}}
    }
    void read();
    return ()=>{active=false;clearTimeout(timer);};
  },[id,tick,command]);
  async function act(fn:()=>Promise<void>){setBusy(true);setError("");try{await fn();setTick(t=>t+1);}catch(e){setError(message(e));}finally{setBusy(false);}}
  const cfg=row?.settings??settings;
  const version=row?.version??settings?.version;
  const eligible=row ? row.settings.series_by?.length ? row.series_preview.filter(s=>!s.reason).length : row.preview&&!row.preview.reason?1:0 : 0;
  const published=output || (row?.output && row.output_version ? {prepared_id:row.output,version:row.output_version} : null);
  return <section><h3>FLoemML deneyi</h3>
    {cfg && <p>{cfg.table} · Veri v{version} · {cfg.date} → {cfg.target} · {{daily:"Günlük",weekly:"Haftalık",monthly:"Aylık"}[cfg.frequency]}
      <br/>Seri · {cfg.series_by?.join(" + ")||"Tek seri"} · {cfg.filter_column?cfg.filter_column+" = "+(cfg.filter_null?"(boş)":cfg.filter_value):"Filtre yok"}</p>}
    {!id && settings && <form onSubmit={e=>{e.preventDefault();void act(async()=>{const created=await command("forecast.create",{...settings,horizon,missing});
      setId(created.id);});}}>
      <div className="choices"><label>Tahmin ufku<input type="number" min={1} value={horizon} onChange={e=>setHorizon(Number(e.target.value))} required/></label>
        <label>Boş dönemler<select value={missing} onChange={e=>setMissing(e.target.value as typeof missing)}><option value="reject">Eğitimi durdur</option>
          <option value="forward">Önceki değeri taşı</option></select></label></div>
      <button className="primary" disabled={busy||!rights.train||horizon<1}>Deneyi oluştur ve önizle</button></form>}
    {row && <><p role="status">{statuses[row.status]??row.status} · Veri v{row.version} · {row.settings.horizon} dönem</p>
      {row.quality==="warning"&&<p role="alert">Kaynak veri sürümü kalite uyarısı içeriyor.</p>}
      {row.error&&<p role="alert">{row.error}</p>}
      {row.preview && <p>Geçmiş · {row.preview.start} – {row.preview.end} · {row.preview.periods} dönem · {row.preview.missing_count} boş dönem. {row.preview.reason}</p>}
      <SeriesTable row={row}/>
      {row.status==="ready" && <p>{eligible} seri eğitime uygun.</p>}
      {row.result && <div className="table-scroll"><table><thead><tr><th>Model</th><th>MAE ({row.settings.target})</th><th>WAPE</th></tr></thead>
        <tbody>{Object.entries(row.result.models).map(([k,m])=><tr key={k}><td>{m.label}{k===row.result?.baseline?" · Referans":""}</td>
          <td>{m.mae.toLocaleString("tr-TR")}</td><td>{m.wape===null?"—":m.wape.toLocaleString("tr-TR",{style:"percent",maximumFractionDigits:2})}</td></tr>)}</tbody></table></div>}
      {row.status==="ready" && row.can_train && <button className="primary" disabled={!eligible||busy} onClick={()=>void act(async()=>{
        await command("forecast.train",{experiment_id:id});})}>Uygun serileri eğit</button>}
      {row.can_manage && ["previewing","queued","starting","training"].includes(row.status) && <button disabled={busy}
        onClick={()=>void act(async()=>{await command("forecast.cancel",{experiment_id:id});})}>Eğitimi iptal et</button>}
      {!published && row.status==="completed" && rights.publish && row.choices.length>0 && <form onSubmit={e=>{e.preventDefault();void act(async()=>{
        setOutput(await command("forecast.publish",{experiment_id:id,model,name:name.trim()}));});}}>
        <div className="choices"><label>Yayımlanacak model<select value={model} onChange={e=>setModel(e.target.value)}>{row.choices.map(m=><option key={m} value={m}>{names[m]??m}</option>)}</select></label>
          <label>Tahmin veri kümesinin adı<input value={name} maxLength={200} onChange={e=>setName(e.target.value)} required/></label></div>
        <button disabled={!name.trim()||!model||busy}>Tahminleri yayımla</button></form>}
      {published && <p role="status">Tahmin yayımlandı · Veri v{published.version}</p>}
      <Link to={`/workspaces/${wid}/forecasts/${id}`}>Deney ayrıntılarını aç</Link>
    </>}
    {error && <p role="alert">{error} {id && <button onClick={()=>{setError("");setTick(t=>t+1);}}>Durumu yeniden oku</button>}</p>}
  </section>;
}
