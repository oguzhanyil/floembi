import { useEffect, useRef, useState } from "react";
import type { ExpressionCheck } from "@floem/client";
import { CodeEditor, type Diagnostic, type EditorProps } from "./index";

interface Props extends Omit<EditorProps,"dialect"|"onPreview"> {
  dialect:"fdx"|"rls";
  expression?:string;
  offset?:number;
  validate(text:string, preview:boolean):Promise<ExpressionCheck>;
  onPreview?():void;
}
export function ExpressionEditor({validate,expression,offset=0,onPreview,...props}:Props) {
  const text = expression ?? props.value;
  const key = JSON.stringify([props.scope,text,offset]);
  const latest = useRef({key,validate});
  latest.current = {key,validate};
  const sequence = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const [result,setResult] = useState<{key:string; diagnostics:Diagnostic[]; summary?:string}>();
  async function check(preview:boolean) {
    if (preview) clearTimeout(timer.current);
    const seq = ++sequence.current;
    if (!text.trim()) return;
    try {
      const r = await latest.current.validate(text,preview);
      if (seq !== sequence.current || key !== latest.current.key) return;
      const position = (n:number|null) => n == null ? null : offset + Array.from(text).slice(0,n).join("").length;
      const diagnostics = r.errors.map(d => ({message:d.message,start:position(d.start),end:position(d.end)}));
      const summary = preview && r.ok && "value" in r
        ? (props.dialect === "rls" ? "Filtreye uyan satır: " : "Önizleme: ") + String(r.value ?? "Boş") : undefined;
      setResult({key,diagnostics,summary});
    } catch(e) {
      if (seq === sequence.current && key === latest.current.key) setResult({key, diagnostics:[{message:e instanceof Error ? e.message : "İfade doğrulanamadı."}]});
    }
  }
  useEffect(() => {
    timer.current = setTimeout(() => void check(false),300);
    return () => {clearTimeout(timer.current); sequence.current++;};
  },[key]);
  const active = result?.key === key ? result : undefined;
  const first = active?.diagnostics[0];
  const lines = first?.start != null ? props.value.slice(0,first.start).split("\n") : undefined;
  return <><CodeEditor {...props} diagnostics={active?.diagnostics} onPreview={() => onPreview ? onPreview() : void check(true)} />
    {first && <small role="alert">{lines && "Satır "+lines.length+", sütun "+(lines[lines.length-1].length+1)+" · "}{first.message}</small>}
    {active?.summary && <small role="status">{active.summary}</small>}</>;
}
