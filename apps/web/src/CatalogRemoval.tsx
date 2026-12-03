import { useEffect, useRef, useState } from "react";
import { Link, useSession } from "./session";
import { Confirm, userMessage } from "./Studio";

export type RemovalTarget = {id:string|number; name:string; kind:"Rapor"|"Anlam modeli"|"Hazırlanmış veri kümesi"|"Rapor taslağı"|"Model taslağı"; revision?:number; editing?:boolean};
type Impact = {dependencies:{kind:string;name:string;url:string|null}[]; description:string; remove:()=>Promise<unknown>};
export const removalVerb = {"Rapor":"Raporu sil","Anlam modeli":"Modeli sil","Hazırlanmış veri kümesi":"Veri kümesini sil","Rapor taslağı":"Taslağı sil","Model taslağı":"Taslağı sil"};

export function CatalogRemoval({wid,target,onClose,refresh}:{wid:number;target:RemovalTarget;onClose:()=>void;refresh:()=>Promise<void>}) {
  const {client,guard} = useSession();
  const [impact,setImpact]=useState<Impact>(), [error,setError]=useState(""), [busy,setBusy]=useState(false);
  const submitting=useRef(false);
  useEffect(()=>{
    let active=true;
    async function load():Promise<Impact> {
      const {kind,id,revision}=target;
      if(kind==="Rapor taslağı" || kind==="Model taslağı") {
        if(revision===undefined) throw Error("Taslak sürümü alınamadı.");
        return {dependencies:[],description:target.editing?"Yalnız yayımlanmamış düzenlemeler kaldırılacak.":"Bu taslak henüz yayımlanmadı.",
          remove:()=>client.discardDraft(kind==="Rapor taslağı"?"report":"model",String(id),revision)};
      }
      if(kind==="Anlam modeli"){
        const info=await guard(client.modelRemoval(Number(id),wid));
        return {dependencies:info.dependencies,description:`Model v${info.version} ve rol atamaları kaldırılacak.`+(info.prepared_id?" Kaynak veri kümesi korunacak.":""),
          remove:()=>client.removeModel(Number(id),info.version,info.data_version,wid)};
      }
      const type=kind==="Rapor"?"report":"prepared";
      const info=await guard(client.catalogRemoval(wid,type,id));
      return {dependencies:info.dependencies,description:type==="report"?
        `Kaynak model korunacak. Kaldırılacak erişimler: ${info.shares} paylaşım, ${info.embeds} etkin gömme, ${info.invitations} bekleyen davet.`:
        `Küme ve tüm sürümleri kaldırılacak: ${info.versions?.map(v=>"v"+v).join(", ") || "yayımlanmış sürüm yok"}.`,
        remove:()=>client.removeCatalogItem(wid,type,id,info.revision)};
    }
    load().then(r=>{if(active)setImpact(r)}).catch(e=>{if(active)setError(userMessage(e))});
    return ()=>{active=false};
  },[client,guard,wid,target]);
  async function confirm(){
    if(!impact || submitting.current)return;
    submitting.current=true;setBusy(true);
    try {await guard(impact.remove());await refresh();onClose();}
    catch(e){setError(userMessage(e));setImpact(undefined);await refresh().catch(()=>{});}
    finally{submitting.current=false;setBusy(false);}
  }
  return <Confirm title={`${target.name} · ${target.editing?"düzenleme taslağı":target.kind} silinsin mi?`}
    confirmLabel={removalVerb[target.kind]} disabled={busy} onClose={onClose} onConfirm={impact && !impact.dependencies.length?confirm:undefined}>
    {error ? <p role="alert">{error}</p> : !impact ? <p role="status">Bağımlılıklar kontrol ediliyor…</p> :
      impact.dependencies.length ? <><p>{target.name} kullanımda. Silmeden önce bağlı öğeleri ayırın.</p><ul>
        {impact.dependencies.map((d,i)=><li key={i}>{d.kind} · {d.url?<Link to={d.url}>{d.name}</Link>:d.name}</li>)}</ul></> : <p>{impact.description}</p>}
  </Confirm>;
}
