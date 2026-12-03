import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { AssistantOperations, AssistantPlan, ExploreFields, WebClient, WorkspaceContent } from "@floem/client";
import type { AssistantContext } from "./AssistantEntry";
import { AssistantAnalysis } from "./AssistantAnalysis";
import { AssistantForecast } from "./AssistantForecast";
import { useAssistantCommand } from "./assistantCommand";
import { message } from "./ExploreResult";
import { useSession } from "./session";
import { semanticFields } from "./semanticFields";
import "./assistant.css";

type Catalog = Awaited<ReturnType<WebClient["exploreCatalog"]>>;
type Options = {space: WorkspaceContent; catalog: Catalog; forecasts?: Awaited<ReturnType<WebClient["forecasts"]>>};
type Props = {context: AssistantContext; onDraftChange?: () => Promise<void>};

export default function ProductAssistant({context,onClose,onDraftChange}:Props & {onClose:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null);
  const [options,setOptions]=useState<Options>(), [error,setError]=useState("");
  const {client,guard}=useSession();
  useLayoutEffect(()=>{const d=dialog.current;d?.showModal();return ()=>d?.close();},[]);
  useEffect(()=>{
    let active=true;
    async function load(){
      const [space,catalog]=await Promise.all([guard(client.content(context.wid)),guard(client.exploreCatalog(context.wid))]);
      const forecasts=space.can_forecast ? await guard(client.forecasts(context.wid)) : undefined;
      if(active)setOptions({space,catalog,forecasts});
    }
    void load().catch(e=>active && setError(message(e)));
    return ()=>{active=false;};
  },[context.wid,client,guard]);
  return <dialog ref={dialog} className="assistant-dialog" aria-labelledby="product-assistant-title" onCancel={e=>{e.preventDefault();onClose();}}>
    <header><div><h2 id="product-assistant-title">Floem BI Asistanı</h2>{options && <span>{options.space.workspace.name}</span>}</div>
      <button type="button" onClick={onClose}>Kapat</button></header>
    {error ? <p role="alert">{error}</p> : options ? <Scope context={context} options={options} onDraftChange={onDraftChange}/> :
      <p role="status">Çalışma alanı okunuyor…</p>}
  </dialog>;
}

function Scope({context,options,onDraftChange}:Props & {options:Options}) {
  const {space,catalog,forecasts}=options, {client,guard}=useSession();
  const models=catalog.models, sources=forecasts?.sources ?? [];
  const initialModel=models.find(m=>m.id===context.modelId)?.id ?? models[0]?.id ?? 0;
  const linked=space.datasets.find(d=>d.id===initialModel)?.binding;
  const [model,setModel]=useState(initialModel);
  const [source,setSource]=useState(sources.find(s=>s.id===(context.source??linked?.prepared_id))?.id ?? sources[0]?.id ?? "");
  const [report,setReport]=useState(context.reportId ?? 0);
  const [version,setVersion]=useState(0), [versions,setVersions]=useState<number[]>([]);
  const [table,setTable]=useState(""), [tables,setTables]=useState<string[]>([]);
  const [fields,setFields]=useState<ExploreFields>(),[fieldError,setFieldError]=useState(""),[sourceError,setSourceError]=useState("");
  useEffect(()=>{
    let active=true;setFields(undefined);setFieldError("");
    if(model)guard(client.exploreFields(model,report || undefined)).then(r=>active&&setFields(r)).catch(e=>active&&setFieldError(message(e)));
    return ()=>{active=false;};
  },[client,guard,model,report]);
  useEffect(()=>{
    let active=true;setVersion(0);setVersions([]);setSourceError("");
    if(source)guard(client.preparedDataset(source)).then(r=>{
      if(active){setVersions(r.versions.map(v=>v.version));setVersion(source===context.source && context.version ? context.version :
        source===linked?.prepared_id && r.versions.some(v=>v.version===linked.data_version) ? linked.data_version : r.version);}
    }).catch(e=>active&&setSourceError(message(e)));
    return ()=>{active=false;};
  },[client,guard,source,context.source,context.version,linked?.prepared_id,linked?.data_version]);
  useEffect(()=>{
    let active=true;setTable("");setTables([]);
    if(source&&version)guard(client.preparedVersion(source,version)).then(r=>{
      if(active){const names=r.tables.map(t=>t.name);setTables(names);setTable(names.includes(context.table??"")?context.table!:names[0]??"");}
    }).catch(e=>active&&setSourceError(message(e)));
    return ()=>{active=false;};
  },[client,guard,source,version,context.table]);
  const matching=context.modelId===model && (!context.reportId||context.reportId===report);
  return <><section className="choices" aria-label="Asistan bağlamı">
    {!!models.length && <label>Anlam modeli<select value={model} onChange={e=>{setModel(Number(e.target.value));setReport(0);}}>
      {models.map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</select></label>}
    {space.reports.some(r=>r.dataset_id===model) && <label>Rapor bağlamı<select value={report} onChange={e=>setReport(Number(e.target.value))}>
      <option value={0}>Modelin güncel sürümü</option>{space.reports.filter(r=>r.dataset_id===model).map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label>}
    {!!sources.length && <><label>Tahmin verisi<select value={source} onChange={e=>setSource(e.target.value)}>
      {sources.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
      <label>Hazırlanmış veri sürümü<select value={version} onChange={e=>setVersion(Number(e.target.value))}>
        {versions.map(v=><option key={v} value={v}>Veri v{v}</option>)}</select></label>
      <label>Kaynak tablo<select value={table} onChange={e=>setTable(e.target.value)}>
        {tables.map(t=><option key={t}>{t}</option>)}</select></label></>}
  </section>
  {fieldError && <p role="alert">{fieldError}</p>}{sourceError && <p role="alert">{sourceError}</p>}
  <Session key={JSON.stringify([model,report,source,version,table,fields?.revision])}
    context={{wid:context.wid,modelId:fields?model:undefined,reportId:report||undefined,source,version,table,
      ...(matching && {pageId:context.pageId,draftId:context.draftId,filters:context.filters,group:context.group,values:context.values,visualId:context.visualId}),
      modelDraft:context.modelDraft,experiment:context.experiment}}
    options={options} fields={fields} onDraftChange={onDraftChange}/></>;
}

function Session({context,options,fields,onDraftChange}:Props & {options:Options; fields?:ExploreFields}) {
  const [receipt,setReceipt]=useState("");
  const {client,guard}=useSession(), command=useAssistantCommand(context.wid,setReceipt);
  const {dates,metrics}=semanticFields(fields);
  const [periodKey,setPeriodKey]=useState(()=>dates.find(d=>context.group?.some(g=>g.table===d.table&&g.column===d.column))?.key??"");
  const [metricKey,setMetricKey]=useState("");
  const [text,setText]=useState(""), [plan,setPlan]=useState<AssistantPlan>(),[data,setData]=useState<AssistantOperations["semantic.query"][1]>();
  const [busy,setBusy]=useState(false), [error,setError]=useState("");
  const current=useRef<AbortController|null>(null);
  useEffect(()=>()=>{current.current?.abort();},[]);
  async function ask(){
    if(current.current || !text.trim()) return;
    const controller=new AbortController();current.current=controller;
    setBusy(true);setError("");setData(undefined);setPlan(undefined);
    try {
      const p=await guard(client.assistantPlan(context.wid,{text:text.trim(), model_id:context.modelId,report_id:context.reportId,
        prepared_id:context.source||undefined,version:context.version||undefined,table:context.table||undefined,
        filters:context.filters,group:context.group,values:metricKey?metrics.filter(m=>m.key===metricKey).map(m=>m.value):context.values,
        period:dates.find(d=>d.key===periodKey)?.field},controller.signal));
      if(controller.signal.aborted)return;
      setPlan(p);
      if(p.intent==="analyze" && context.modelId) {
        const answer=await command("semantic.query",{model_id:context.modelId,report_id:context.reportId,expected_revision:p.revision,query:p.query});
        if(!controller.signal.aborted)setData(answer);
      }
    } catch(e){if(!controller.signal.aborted)setError(message(e));}
    finally{if(current.current===controller){current.current=null;setBusy(false);}}
  }
  return <>{fields && <details><summary>Modeldeki alanlar ve ölçüler</summary><dl>{fields.tables.map(t=><div key={t.name}>
    <dt>{t.name}</dt><dd>{[...t.columns.map(c=>c.name),...t.measures].join(", ")}</dd></div>)}</dl></details>}
    <form onSubmit={e=>{e.preventDefault();void ask();}}>
      {fields&&<fieldset disabled={busy}><legend>Analiz alanları</legend><div className="choices">
        {!!dates.length&&<label>Aylık analiz tarihi<select aria-label="Aylık analiz tarihi" value={periodKey} onChange={e=>{setPeriodKey(e.target.value);setPlan(undefined);setData(undefined);}}>
          <option value="">İstekten belirle</option>{dates.map(d=><option key={d.key} value={d.key}>{d.label}</option>)}</select></label>}
        {!!metrics.length&&<label>Analiz ölçüsü<select aria-label="Analiz ölçüsü" value={metricKey} onChange={e=>{setMetricKey(e.target.value);setPlan(undefined);setData(undefined);}}>
          <option value="">{context.values?.length?"Seçili görselin ölçüleri":"İstekten belirle"}</option>
          {metrics.map(m=><option key={m.key} value={m.key}>{m.label}</option>)}</select></label>}
      </div></fieldset>}
      <label>Ne yapmak istiyorsun?
      <textarea value={text} maxLength={1800} onChange={e=>setText(e.target.value)} placeholder="Örneğin, bu veriden aylık satış grafiği oluştur" required/></label>
      <div className="actions"><button type="submit" className="primary" disabled={busy || !text.trim() || (!fields && !context.table)}>İsteği çalıştır</button>
        {busy && <><span role="status">İstek işleniyor…</span><button type="button" onClick={()=>{
          current.current?.abort();current.current=null;setBusy(false);setPlan(undefined);setError("İstek iptal edildi.");
        }}>İsteği iptal et</button></>}</div></form>
    {error && <p role="alert">{error}</p>}
    {plan && <section className="assistant-result"><h3>{plan.title}</h3>{plan.message && <p>{plan.message}</p>}<small>Planlayıcı · {plan.provider}</small>
      {plan.intent==="analyze" && data && <AssistantAnalysis context={context} plan={plan} data={data} options={options} command={command} onDraftChange={onDraftChange}/>}
      {plan.intent==="forecast" && options.forecasts?.permissions.train && <AssistantForecast key={JSON.stringify(plan.settings)} wid={context.wid} settings={plan.settings} rights={options.forecasts.permissions} command={command}/>}
    </section>}
    {context.experiment && !plan && options.forecasts && <AssistantForecast wid={context.wid} initialId={context.experiment} rights={options.forecasts.permissions} command={command}/>}
    {context.modelDraft && <Expression draft={context.modelDraft} command={command}/>}
    {receipt && <ReceiptId key={receipt} id={receipt}/>}
  </>;
}

function ReceiptId({id}:{id:string}) {
  const field=useRef<HTMLInputElement>(null);
  const [copied,setCopied]=useState(false);
  return <div className="actions"><label>Son işlem kimliği<input ref={field} type="text" value={id}
    readOnly size={38} onFocus={e=>e.currentTarget.select()}/></label>
    <button type="button" onClick={async()=>{
      try{await navigator.clipboard.writeText(id);setCopied(true);}
      catch{field.current?.focus();field.current?.select();}
    }}>{copied?"Kopyalandı":"Kimliği kopyala"}</button></div>;
}

function Expression({draft,command}:{draft:{id:string;revision:number};command:ReturnType<typeof useAssistantCommand>}) {
  const [code,setCode]=useState(""),[result,setResult]=useState(""),[busy,setBusy]=useState(false);
  return <details><summary>Model taslağında ölçü doğrula</summary><form onSubmit={async e=>{
    e.preventDefault();setBusy(true);
    try{const r=await command("model.validate",{draft_id:draft.id,revision:draft.revision,expression:code});setResult(r.ok?"FDX ifadesi geçerli.":r.errors.map(d=>d.message).join(" "));}
    catch(err){setResult(message(err));}finally{setBusy(false);}
  }}><label>FDX ifadesi<textarea value={code} onChange={e=>{setCode(e.target.value);setResult("");}}/></label>
    <button disabled={busy || !code.trim()}>Ölçüyü doğrula</button><p role="status">{result}</p></form></details>;
}
