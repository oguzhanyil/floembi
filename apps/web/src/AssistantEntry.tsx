import { lazy, Suspense, useRef, useState } from "react";
import type { FieldRef, FilterRef, ValueRef } from "@floem/client";
import { FloemIcon } from "@floem/report/src/FloemIcon";
import { message } from "./ExploreResult";

export type AssistantContext = {
  wid: number; modelId?: number; reportId?: number; draftId?: string; pageId?: string; visualId?: string;
  source?: string; version?: number; table?: string; filters?: FilterRef[]; group?: FieldRef[]; values?: ValueRef[];
  modelDraft?: {id: string; revision: number}; experiment?: string;
};

const Assistant = lazy(() => import("./ProductAssistant"));

export function AssistantEntry({context, beforeOpen, onDraftChange}: {
  context: AssistantContext; beforeOpen?: () => Promise<void>; onDraftChange?: () => Promise<void>;
}) {
  const [open,setOpen]=useState(false), [error,setError]=useState("");
  const ref=useRef<HTMLButtonElement>(null);
  return <><button type="button" ref={ref} aria-haspopup="dialog" onClick={async()=>{
    setError("");
    try { await beforeOpen?.();setOpen(true); } catch(e){setError(message(e));}
  }}><FloemIcon name="explore"/> Asistan</button>
    {error && <span role="alert">{error}</span>}
    {open && <Suspense fallback={<span role="status">Asistan açılıyor…</span>}><Assistant context={context}
      onDraftChange={onDraftChange} onClose={()=>{setOpen(false);ref.current?.focus();}}/></Suspense>}
  </>;
}
