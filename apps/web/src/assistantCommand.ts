import { useCallback, useRef } from "react";
import type { AssistantOperations } from "@floem/client";
import { useSession } from "./session";

export type Command = <K extends keyof AssistantOperations>(op:K,args:AssistantOperations[K][0])=>Promise<AssistantOperations[K][1]>;

function uuid() {
  const bytes=crypto.getRandomValues(new Uint8Array(16));
  bytes[6]=(bytes[6]&15)|64;
  bytes[8]=(bytes[8]&63)|128;
  return Array.from(bytes,(byte,i)=>([4,6,8,10].includes(i)?"-":"")+byte.toString(16).padStart(2,"0")).join("");
}

export function useAssistantCommand(wid:number,onCompleted:(id:string)=>void):Command {
  const {client,guard,user}=useSession();
  const pending=useRef(new Map<string,string>());
  return useCallback(async <K extends keyof AssistantOperations>(op:K,args:AssistantOperations[K][0])=>{
    const signature=JSON.stringify([wid,user?.id,op,args]);
    const readOnly=["semantic.query","forecast.status","model.validate"].includes(op);
    let storage="";
    if(!readOnly && crypto.subtle) {
      const digest=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(signature));
      storage="floem.assistant.pending."+Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,"0")).join("");
    }
    let key=readOnly ? uuid() : pending.current.get(signature);
    if(!key && storage) try{key=sessionStorage.getItem(storage) || undefined;}catch{/* özel oturum */}
    key??=uuid();
    if(!readOnly) pending.current.set(signature,key);
    if(storage) try{sessionStorage.setItem(storage,key);}catch{/* yalnız bellek */}
    const response=await guard(client.assistantCommand(wid,op,key,args));
    pending.current.delete(signature);
    if(storage) try{sessionStorage.removeItem(storage);}catch{/* yalnız bellek */}
    if(op!=="forecast.status")onCompleted(response.request_id);
    return response.result;
  },[client,guard,wid,user?.id,onCompleted]);
}
