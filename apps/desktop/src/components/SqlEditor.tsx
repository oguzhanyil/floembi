import { forwardRef, useState } from "react";
import { CodeEditor, type EditorHandle } from "@floem/designer/src/code";

export type SqlEditorHandle = EditorHandle;
interface Props { initial:string; onRun():void; onChange?(v:string):void; readOnly?:boolean; ariaLabel?:string }
export const SqlEditor = forwardRef<EditorHandle,Props>(function SqlEditor({initial,onRun,onChange,readOnly,ariaLabel},ref) {
  const [value,setValue] = useState(initial);
  return <div className="code-editor"><CodeEditor dialect="source" scope="source" handle={ref}
    height="100%" value={value} label={ariaLabel ?? "SQL sorgusu"} readOnly={readOnly} onPreview={onRun}
    onChange={v => {setValue(v); onChange?.(v);}} /></div>;
});
