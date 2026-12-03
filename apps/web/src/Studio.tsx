import { useLayoutEffect, useId, useRef, useState, type ReactNode } from "react";
import { FloemApiError } from "@floem/client";

export function userMessage(e: unknown) {
  return e instanceof FloemApiError && e.status < 500 ? e.message : "İşlem tamamlanamadı. Bağlantıyı kontrol edip tekrar deneyin.";
}
export function Feedback({error,children}:{error?:boolean;children:ReactNode}) {
  return <p className={"studio-feedback"+(error?" error":"")} role={error?"alert":"status"}>{children}</p>;
}
export function Empty({children}:{children:ReactNode}) {return <p className="studio-empty">{children}</p>;}
export function Badge({children,tone="neutral"}:{children:ReactNode;tone?:"neutral"|"good"|"warn"|"error"}) {
  return <span className={"studio-badge "+tone}>{children}</span>;
}
export function Sections({labels,active,onChange}:{labels:string[];active:string;onChange:(v:string)=>void}) {
  return <nav aria-label="Detay bölümleri" className="studio-tabs">{labels.map(n=>
    <button key={n} aria-current={n===active?"page":undefined} onClick={()=>onChange(n)}>{n}</button>)}</nav>;
}
export function Steps({labels,active}:{labels:string[];active:number}) {
  return <ol className="studio-steps" aria-label="Deney ilerlemesi">{labels.map((s,i)=>
    <li key={s} aria-current={active===i?"step":undefined}>{s}</li>)}</ol>;
}
export function DataTable({columns,rows,label}:{columns:string[];rows:ReactNode[][];label:string}) {
  if (!rows.length) return <Empty>Gösterilecek kayıt yok.</Empty>;
  return <div className="studio-scroll" role="region" aria-label={label} tabIndex={0}>
    <table className="items"><caption className="studio-sr">{label}</caption><thead><tr>{columns.map(c=><th scope="col" key={c}>{c}</th>)}</tr></thead>
    <tbody>{rows.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v??<span className="muted">(boş)</span>}</td>)}</tr>)}</tbody></table></div>;
}
export function MultiSelect({label,options,values,limit,onChange}:{label:string;options:string[];values:string[];limit:number;onChange:(v:string[])=>void}) {
  const hint=useId();
  return <fieldset className="studio-multi" aria-describedby={hint}><legend>{label}</legend><p id={hint}>{values.length} / {limit} alan seçildi</p>
    <div>{options.map(o=><label key={o}><input type="checkbox" checked={values.includes(o)} disabled={!values.includes(o)&&values.length>=limit}
      onChange={e=>onChange(e.target.checked?[...values,o]:values.filter(s=>s!==o))}/>{o}</label>)}</div></fieldset>;
}
export function SearchSelect({label,query,onQuery,children,value,onChange}:{label:string;query:string;onQuery:(q:string)=>void;
  children:ReactNode;value:string;onChange:(v:string)=>void}) {
  return <div className="studio-search-select"><label>{label} ara<input type="search" value={query} onChange={e=>onQuery(e.target.value)}/></label>
    <label>{label}<select aria-label={label} value={value} onChange={e=>onChange(e.target.value)}>{children}</select></label></div>;
}
export function OptionSelect({label, options, value, onChange}: {
  label:string; options:{value:string;label:string;group?:string}[]; value:string; onChange:(value:string)=>void;
}) {
  const [search,setSearch] = useState("");
  const needle = search.trim().toLocaleLowerCase("tr");
  const long = options.length > 10;
  const shown = options.filter(o=>!long || !needle || o.value === value || o.label.toLocaleLowerCase("tr").includes(needle));
  const groups = [...new Set(shown.map(o=>o.group))];
  const choices = groups.map(group => {
    const items = shown.filter(o=>o.group===group).map(o=><option key={o.value} value={o.value}>{o.label}</option>);
    return group ? <optgroup key={group} label={group}>{items}</optgroup> : items;
  });
  if (long) return <SearchSelect label={label} query={search} onQuery={setSearch} value={value} onChange={onChange}>{choices}</SearchSelect>;
  return <label>{label}<select aria-label={label} value={value} onChange={e=>onChange(e.target.value)}>{choices}</select></label>;
}
export function Confirm({title,children,onClose,onConfirm,disabled=false,confirmLabel="Silmeyi onayla"}:{confirmLabel?:string;title:string;children:ReactNode;onClose:()=>void;
  onConfirm?:()=>void;disabled?:boolean}) {
  const ref=useRef<HTMLDialogElement>(null), id=useId();
  useLayoutEffect(()=>{
    const node=ref.current, opener=document.activeElement;
    node?.showModal();
    return ()=>{node?.close();if(opener instanceof HTMLElement && opener.isConnected)opener.focus({preventScroll:true});};
  },[]);
  return <dialog className="studio-confirm" ref={ref} aria-labelledby={id} onCancel={e=>{e.preventDefault();if(!disabled)onClose();}}>
    <h2 id={id}>{title}</h2>{children}<footer><button autoFocus disabled={disabled} onClick={onClose}>{onConfirm?"Vazgeç":"Kapat"}</button>
    {onConfirm&&<button className="danger" disabled={disabled} onClick={onConfirm}>{disabled?"Siliniyor…":confirmLabel}</button>}</footer></dialog>;
}
