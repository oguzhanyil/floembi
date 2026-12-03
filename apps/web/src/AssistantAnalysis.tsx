import { useEffect, useState } from "react";
import type { AssistantOperations, AssistantPlan, ReportDraft, WebClient, WorkspaceContent } from "@floem/client";
import { CategoryChart, VISUAL_DEFS } from "@floem/report";
import { ResultGrid, message } from "./ExploreResult";
import { Link, useSession } from "./session";
import type { AssistantContext } from "./AssistantEntry";
import type { Command } from "./assistantCommand";

type Analysis = AssistantOperations["semantic.query"][1];
type Kind = AssistantOperations["draft.visual"][0]["kind"];
const kinds: Record<Kind,string>={column:"Sütun grafiği",table:"Tablo",line:"Çizgi grafiği",bar:"Çubuk grafik",card:"Kart"};
const fmt=(n:number)=>n.toLocaleString("tr-TR",{maximumFractionDigits:3});

function MonthlyChanges({data}:{data:Analysis}) {
  const groups=data.columns.map((c,i)=>c.kind==="group"?i:-1).filter(i=>i>=0);
  const metric=data.columns.findIndex(c=>c.kind==="value");
  if(groups.length!==2 || metric<0 || !data.rows.length)return null;
  if(data.truncated)return <p>Sorgu satır sınırına ulaştı. Dönemleri karşılaştırmak için kapsamı daraltın.</p>;
  const periods=new Set<number>();
  const regions=new Map<string,Map<number,number>>();
  for(const row of data.rows){
    const period=String(row[groups[1]]??"").match(/^(\d{4})[-/]?(0[1-9]|1[0-2])(?:$|-01(?:$|T))/);
    if(!period)return <p>Ay sırası belirlenemedi. Karşılaştırma için yıl ve ay içeren bir dönem alanı seçin.</p>;
    const month=Number(period[1])*12+Number(period[2])-1;
    const value=row[metric], region=String(row[groups[0]]??"(boş)");
    periods.add(month);
    if(typeof value!=="number")continue;
    if(!regions.has(region))regions.set(region,new Map());
    regions.get(region)!.set(month,value);
  }
  const latest=Math.max(...periods), previous=latest-1;
  if(!periods.has(previous))return <p>Karşılaştırmak için son aydan önceki aya ait gözlem gerekiyor.</p>;
  const label=(month:number)=>Math.floor(month/12)+"-"+String(1+(month%12)).padStart(2,"0");
  const changes=Array.from(regions,([region,months])=>({region,now:months.get(latest),prior:months.get(previous)}))
    .filter((r):r is {region:string;now:number;prior:number}=>r.now!==undefined&&r.prior!==undefined)
    .sort((a,b)=>(a.now-a.prior)-(b.now-b.prior));
  return <section><h3>Aylık değişim · {data.columns[metric].name}</h3>
    <div className="table-scroll"><table><thead><tr><th>Bölge</th><th>{label(previous)}</th><th>{label(latest)}</th><th>Fark</th></tr></thead>
    <tbody>{changes.map(r=><tr key={r.region}><td>{r.region}</td><td>{fmt(r.prior)}</td><td>{fmt(r.now)}</td><td>{fmt(r.now-r.prior)}</td></tr>)}</tbody></table></div>
    {!changes.length && <p>Her iki ayda da gözlemi bulunan bölge yok.</p>}</section>;
}

type Props = {context:AssistantContext;plan:Extract<AssistantPlan,{intent:"analyze"}>;data:Analysis;
  options:{space:WorkspaceContent;catalog:Awaited<ReturnType<WebClient["exploreCatalog"]>>};command:Command;onDraftChange?:()=>Promise<void>};

export function AssistantAnalysis({context,plan,data,options,command,onDraftChange}:Props) {
  const [kind,setKind]=useState<Kind>(plan.kind);
  const [draftId,setDraftId]=useState(context.draftId ?? "");
  const [draft,setDraft]=useState<ReportDraft>(),[page,setPage]=useState(context.pageId??"");
  const [title,setTitle]=useState(plan.title),[reportName,setReportName]=useState(plan.title),[newPage,setNewPage]=useState("");
  const [updateVisual,setUpdateVisual]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const [published,setPublished]=useState(0),[saved,setSaved]=useState(""),[reload,setReload]=useState(0);
  const [lastApplied,setLastApplied]=useState("");
  const {client,guard}=useSession();
  const model=context.modelId!;
  const drafts=options.catalog.drafts.filter(d=>d.dataset_id===model);
  useEffect(()=>{
    let active=true;setDraft(undefined);
    if(draftId)guard(client.reportDraft(draftId)).then(d=>{if(active){setDraft(d);setPage(p=>d.definition.pages.some(v=>v.id===p)?p:d.definition.pages[0]?.id??"");}})
      .catch(e=>active&&setError(message(e)));
    return ()=>{active=false;};
  },[draftId,client,guard,reload]);
  async function modify(fn:()=>Promise<void>){
    setBusy(true);setError("");setSaved("");
    try{await fn();await onDraftChange?.();}catch(e){setError(message(e));}finally{setBusy(false);}
  }
  const query=data.query ?? plan.query;
  const allowedKinds=(Object.keys(kinds) as Kind[]).filter(k=>k==="table" || k==="card" && !query.group.length && query.values.length===1 ||
    k!=="card" && query.group.length>0 && query.values.length>0);
  const rev=data.revision.split(":");
  const fingerprint=JSON.stringify([draftId,page,kind,title,updateVisual,query]);
  return <><p>Model v{rev[1]} · Veri v{rev.at(-1)} · {data.rows.length} sonuç{data.truncated?" (sınırlandı)":""}</p>
    <p>Kırılım · {query.group.map(g=>g.table+"["+g.column+"]"+(g.granularity==="month"?" · Ay":"")).join(", ")||"Tümü"}<br/>Ölçü · {query.values.map(v=>"measure" in v?v.measure:v.agg+"("+v.table+"["+v.column+"])").join(", ")}<br/>
      Filtre · {query.filters?.map(f=>f.table+"["+f.column+"] "+f.op+" "+f.values.map(String).join(", ")).join(" · ") || "Yok"}</p>
    {plan.analysis==="regional_change" && <MonthlyChanges data={data}/>}
    <label>Görselleştirme<select value={kind} onChange={e=>setKind(e.target.value as Kind)}>
      {allowedKinds.map(k=><option key={k} value={k}>{kinds[k]}</option>)}</select></label>
    {kind==="table" ? <ResultGrid result={data}/> : kind==="card" ? <p>{data.columns[0]?.name} · {data.rows[0]?.[0]?.toLocaleString("tr-TR")??"—"}</p> :
      <div className="explore-grid" aria-label="Grafik önizlemesi"><CategoryChart result={data} def={VISUAL_DEFS[kind]} format={{}} hasLegend={false}/></div>}
    {options.space.workspace.role!=="viewer" && <fieldset disabled={busy}><legend>Rapor tasarımı</legend>
      <div className="choices"><label>Rapor taslağı<select value={draftId} onChange={e=>{setDraftId(e.target.value);setPublished(0);setSaved("");setError("");setUpdateVisual(false);}}>
        <option value="">Yeni taslak</option>{drafts.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}
        {draftId && !drafts.some(d=>d.id===draftId) && <option value={draftId}>{draft?.name??reportName}</option>}</select></label>
      {!draftId && <label>Yeni rapor adı<input value={reportName} maxLength={200} onChange={e=>setReportName(e.target.value)}/></label>}
      {draft && <label>Taslak sayfası<select value={page} onChange={e=>{setPage(e.target.value);setUpdateVisual(false);}}>{draft.definition.pages.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>}</div>
      {!draftId && <div className="actions"><button disabled={!reportName.trim()} onClick={()=>void modify(async()=>{
        const r=await command("draft.create",{model_id:model,name:reportName.trim()});setDraftId(r.id);setPage(r.page_id);setSaved("Rapor taslağı oluşturuldu.");
      })}>Rapor taslağı oluştur</button>
        {!!context.reportId && <button onClick={()=>void modify(async()=>{const r=await command("draft.open",{report_id:context.reportId!});setDraftId(r.id);setPage(context.pageId??r.page_id);})}>Bu raporun taslağını aç</button>}</div>}
      {draft && <><details><summary>Sayfa ekle</summary><label>Yeni sayfa adı<input value={newPage} maxLength={120} onChange={e=>setNewPage(e.target.value)}/></label>
        <button disabled={!newPage.trim()} onClick={()=>void modify(async()=>{const r=await command("draft.page",{draft_id:draft.id,revision:draft.revision,name:newPage.trim()});
          setPage(r.page_id);setReload(v=>v+1);setNewPage("");setSaved("Sayfa taslağa eklendi.");})}>Sayfayı ekle</button></details>
        {context.visualId && context.draftId===draft.id && context.pageId===page && <label><input type="checkbox" checked={updateVisual} onChange={e=>setUpdateVisual(e.target.checked)}/>Seçili görseli güncelle</label>}
        <label>Görsel başlığı<input value={title} maxLength={160} onChange={e=>setTitle(e.target.value)}/></label>
        <div className="actions"><button className="primary" disabled={!page||!title.trim()||fingerprint===lastApplied} onClick={()=>void modify(async()=>{
          const r=await command("draft.visual",{draft_id:draft.id,page_id:page,revision:draft.revision,model_id:model,expected_revision:data.revision,kind,title:title.trim(),
            visual_id:updateVisual?context.visualId:undefined,group:query.group,values:query.values,filters:query.filters??[]});
          setDraft({...draft,revision:r.revision});setLastApplied(fingerprint);setPublished(0);setSaved(updateVisual?"Seçili görsel güncellendi.":"Görsel taslağa eklendi.");
        })}>{updateVisual?"Görseli güncelle":"Görseli taslağa ekle"}</button><Link to={`/report-drafts/${draft.id}`}>Taslağı aç</Link>
          <button disabled={!!published} onClick={()=>void modify(async()=>{const r=await command("draft.publish",{draft_id:draft.id,revision:draft.revision});
            setPublished(r.report_id);setSaved("Rapor v"+r.version+" yayımlandı.");setReload(v=>v+1);})}>Raporu yayımla</button></div>
      </>}{saved && <p role="status">{saved} {published>0 && <Link to={`/reports/${published}`}>Yayımlanan raporu aç</Link>}</p>}
      {error && <p role="alert">{error} {draftId && <button onClick={()=>{setError("");setReload(v=>v+1);}}>Güncel taslağı yükle</button>}</p>}
    </fieldset>}
  </>;
}
