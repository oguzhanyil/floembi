import { useState } from "react";
import type { ForecastExperiment, WebClient } from "@floem/client";
import { message } from "./ExploreResult";
import { useSession } from "./session";

const fmt = (n:number) => n.toLocaleString("tr-TR",{maximumFractionDigits:3});
type Sources = Awaited<ReturnType<WebClient["forecasts"]>>["sources"];

export function SeriesTable({row,previewOnly=false}:{row:ForecastExperiment;previewOnly?:boolean}) {
  const [query,setQuery]=useState(""),[status,setStatus]=useState("");
  const [selected,select] = useState("");
  const showResults = !previewOnly && row.series_results.length > 0;
  const rows = showResults ? row.series_results : row.series_preview;
  if (!rows.length) return null;
  const label = (keys:Record<string,string|null>) => Object.entries(keys).map(([k,v])=>k+" = "+(v ?? "(boş)")).join(" · ");
  const filtered=rows.filter(s=>label(s.keys).toLocaleLowerCase("tr").includes(query.toLocaleLowerCase("tr"))&&(!status||(s.reason?"error":"ok")===status));
  return <section><h3>{showResults ? "Seri sonuçları" : "Seri önizlemesi"}</h3>
    <div className="studio-toolbar"><label>Seri ara<input type="search" value={query} onChange={e=>{setQuery(e.target.value);select("");}}/></label>
    <label>Seri durumu<select aria-label="Seri durumu" value={status} onChange={e=>{setStatus(e.target.value);select("");}}><option value="">Tümü</option><option value="ok">Uygun</option><option value="error">Hatalı</option></select></label>
    <label>İncelenecek seri<select aria-label="İncelenecek seri" value={selected} onChange={e=>select(e.target.value)}>
      <option value="">Tüm seriler</option>{filtered.map(s=><option key={JSON.stringify(s.keys)} value={JSON.stringify(s.keys)}>{label(s.keys)}</option>)}
    </select></label></div>
    <p className="muted" role="status">{selected ? 1 : filtered.length} / {rows.length} seri gösteriliyor</p>
    <div className="studio-scroll studio-series" role="region" tabIndex={0} aria-label="Seri sonuç tablosu"><table><thead><tr><th>Seri</th><th>Geçmiş dönem</th><th>Boş dönem</th><th>Uygunluk / model</th><th>MAE ({row.settings.target})</th><th>WAPE</th><th>İlk dönem / ufuk toplamı ({row.settings.target})</th></tr></thead>
    <tbody>{filtered.filter(s=>!selected||JSON.stringify(s.keys)===selected).map(s=>{
      const result = "models" in s ? s as ForecastExperiment["series_results"][number] : undefined;
      const best = result?.winner && result.models ? result.models[result.winner] : undefined;
      return <tr key={JSON.stringify(s.keys)}><th>{label(s.keys)}</th><td>{s.periods}</td>
        <td>{s.missing_ranges?.length ? <details><summary>{s.missing_count} boş dönem</summary>
          {s.missing_ranges.map(g=><div key={g.start}>{g.start===g.end ? g.start : g.start+" – "+g.end}</div>)}</details> : s.missing_count}</td>
        <td>{s.reason||best?.label||"Eğitime uygun"}</td><td>{best ? fmt(best.mae) : "—"}</td>
        <td>{best?.wape != null ? fmt(best.wape*100)+" %" : "—"}</td>
        <td>{best && <details><summary>{fmt(best.future[0])} / {fmt(best.future.reduce((sum,v)=>sum+v,0))} · {result?.future_dates?.[0]} – {result?.future_dates?.at(-1)}</summary>
          {best.future.map((v,i)=><div key={i}>{result?.future_dates?.[i]} · {fmt(v)}</div>)}</details>}</td></tr>;
    })}</tbody></table></div>{!filtered.length&&<p role="status">Eşleşen seri yok.</p>}
    {showResults && selected && row.series_results.filter(s=>s.models && JSON.stringify(s.keys)===selected).map(s=><details key={selected}>
      <summary>Aday modeller ve sınama dönemleri</summary>
      <p>Referans · {s.baseline && s.models?.[s.baseline]?.label} · En düşük MAE · {s.winner && s.models?.[s.winner]?.label}</p><div className="studio-scroll" role="region" aria-label="Sınama dönemleri" tabIndex={0}><table><thead><tr><th>Aday</th><th>Eğitim sonu</th><th>Sınama dönemi</th><th>MAE ({row.settings.target})</th><th>WAPE</th></tr></thead><tbody>
      {Object.entries(s.models??{}).flatMap(([k,m])=>m.folds.map(f=><tr key={k+f.start}><td>{m.label}</td><td>{f.train_end}</td><td>{f.start} – {f.end}</td>
        <td>{fmt(f.mae)}</td><td>{f.wape == null ? "—" : fmt(f.wape*100)+" %"}</td></tr>))}</tbody></table></div></details>)}
  </section>;
}

export function SeriesAccess({wid,sources}:{wid:number;sources:Sources}) {
  const {client,guard}=useSession();
  const [source,setSource]=useState(""),[table,setTable]=useState(""),[email,setEmail]=useState("");
  const [column,setColumn]=useState(""),[values,setValues]=useState(""),[info,setInfo]=useState("");
  const [mode,setMode]=useState<"all"|"equals"|"none">("equals");
  return <details><summary>Seri veri rolleri</summary><form className="explore-form" onSubmit={async e=>{
    e.preventDefault();
    try {await guard(client.forecastSeriesAccess(wid,email,source,table,mode,column,values.split("\n").map(v=>v.trim()).filter(Boolean)));
      setInfo("Seri veri rolü güncellendi.");}catch(err){setInfo(message(err));}
  }}>
    <label>Üye e-postası<input required type="email" value={email} onChange={e=>setEmail(e.target.value)}/></label>
    <label>Kaynak veri kümesi<select required value={source} onChange={e=>setSource(e.target.value)}><option value="">Seçin</option>
      {sources.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
    <label>Kaynak tablo adı<input required value={table} onChange={e=>setTable(e.target.value)}/></label>
    <label>Seri erişimi<select value={mode} onChange={e=>setMode(e.target.value as typeof mode)}>
      <option value="equals">Belirli değerler</option><option value="all">Tüm seriler</option><option value="none">Erişimi kapat</option></select></label>
    {mode==="equals" && <><label>Rol sütunu<input required value={column} onChange={e=>setColumn(e.target.value)}/></label>
      <label>İzin verilen değerler (her satıra bir değer)<textarea required value={values} onChange={e=>setValues(e.target.value)}/></label></>}
    <button>Veri rolünü kaydet</button>{info && <span role="status">{info}</span>}
  </form></details>;
}
