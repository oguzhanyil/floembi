import {useEffect,useState} from "react";
import type {ForecastSettings} from "@floem/client";
import {useSession} from "./session";
import {SearchSelect,Feedback,userMessage} from "./Studio";

type Props={wid:number;settings:ForecastSettings;selected:string;onSelect:(key:string)=>void};
export function ForecastFilter({wid,settings,selected,onSelect}:Props) {
  const {client,guard}=useSession();
  const [query,setQuery]=useState(""),[cursors,setCursors]=useState<(string|null)[]>([null]);
  const [page,setPage]=useState<{values:(string|null)[];next:string|null;overlong?:boolean}>();
  const [error,setError]=useState("");
  const after=cursors.at(-1)??null;
  const {dataset_id,version,table,filter_column:column}=settings;
  useEffect(()=>{
    let active=true;
    setPage(undefined);setError("");
    const timer=setTimeout(()=>{
      guard(client.forecastFilterValues(wid,{dataset_id,version,table,column,search:query,after}))
        .then(p=>{if(active)setPage(p);}).catch(e=>{if(active)setError(userMessage(e));});
    },160);
    return ()=>{active=false;clearTimeout(timer);};
  },[wid,client,guard,dataset_id,version,table,column,query,after]);
  const entries=new Map((page?.values??[]).map(s=>[s===null?"0":"1"+s,s===null?"(boş)":s||"(boş metin)"]));
  if(selected&&!entries.has(selected))entries.set(selected,selected==="0"?"(boş)":selected.slice(1)||"(boş metin)");
  return <div className="studio-search-panel"><SearchSelect label="Filtre değeri" query={query} value={selected} onChange={onSelect}
    onQuery={q=>{setQuery(q);setPage(undefined);setCursors([null]);}}>
    <option value="">Değer seçin</option>{[...entries].map(([k,v])=><option key={k} value={k}>{v}</option>)}</SearchSelect>
    {error ? <Feedback error>{error}</Feedback> : !page ? <Feedback>Değerler aranıyor…</Feedback> : !page.values.length && <Feedback>Aramayla eşleşen değer yok.</Feedback>}
    {page?.overlong && <Feedback>256 karakteri aşan değerler seri filtresi olarak seçilemiyor.</Feedback>}
    <div className="studio-actions"><button type="button" disabled={cursors.length===1} onClick={()=>setCursors(c=>c.slice(0,-1))}>Önceki değerler</button>
    <span>Sayfa {cursors.length}</span><button type="button" disabled={!page?.next} onClick={()=>{if(page?.next){setCursors(c=>[...c,page.next]);setPage(undefined);}}}>Sonraki değerler</button></div></div>;
}
