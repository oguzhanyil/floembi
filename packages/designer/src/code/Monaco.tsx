import { useImperativeHandle, useLayoutEffect, useRef } from "react";
import * as m from "monaco-editor/editor/editor.api.js";
import "monaco-editor/editor/contrib/bracketMatching/browser/bracketMatching.js";
import "monaco-editor/editor/contrib/hover/browser/hoverContribution.js";
import "monaco-editor/editor/contrib/parameterHints/browser/parameterHints.js";
import "monaco-editor/editor/contrib/snippet/browser/snippetController2.js";
import "monaco-editor/editor/contrib/suggest/browser/suggestController.js";
import "monaco-editor/editor/contrib/tokenization/browser/tokenization.js";
import "monaco-editor/languages/definitions/msdax/register.js";
import "monaco-editor/languages/definitions/sql/register.js";
import "monaco-editor/languages/definitions/python/register.js";
import EditorWorker from "monaco-editor/editor/editor.worker.js?worker";
import { contexts } from "./providers";
import type { EditorProps } from "./index";

(self as unknown as {MonacoEnvironment:m.Environment}).MonacoEnvironment = {getWorker:() => new EditorWorker()};

export default function Monaco(props: EditorProps) {
  const latest = useRef(props);
  const host = useRef<HTMLDivElement>(null);
  const editor = useRef<m.editor.IStandaloneCodeEditor | null>(null);
  useLayoutEffect(() => { latest.current = props; });
  useLayoutEffect(() => {
    const p = latest.current;
    const lang = p.dialect === "python" ? "python" : ["fdx","rls"].includes(p.dialect) ? "msdax" : "sql";
    const model = m.editor.createModel(p.value,lang);
    model.updateOptions({tabSize:4,insertSpaces:true});
    contexts.set(model,() => latest.current);
    const ed = m.editor.create(host.current!, {model, ariaLabel:p.label, automaticLayout:true,
      readOnly:!!p.readOnly, editContext:false, minimap:{enabled:false}, lineNumbers:p.compact ? "off" : "on",
      glyphMargin:false, folding:false, lineNumbersMinChars:3, fontSize:13, scrollBeyondLastLine:false,
      wordWrap:"on", autoIndent:"full", matchBrackets:"always", bracketPairColorization:{enabled:true},
      fixedOverflowWidgets:true, wordBasedSuggestions:"off", suggest:{showWords:false,shareSuggestSelections:false},
      renderLineHighlight:"none", overviewRulerLanes:0});
    editor.current = ed;
    if (p.compact) {
      const resize = () => {if (host.current) host.current.style.height = Math.min(160,Math.max(32,ed.getContentHeight()+4))+"px";};
      ed.onDidContentSizeChange(resize);
      resize();
    }
    ed.onDidChangeModelContent(() => {
      if (model.getValue() !== latest.current.value) latest.current.onChange(model.getValue());
    });
    const preview = () => {if (!latest.current.readOnly) latest.current.onPreview();};
    ed.addCommand(m.KeyMod.CtrlCmd | m.KeyCode.Enter,preview);
    if (p.dialect === "source") ed.addCommand(m.KeyCode.F5,preview);
    if (p.onSave) ed.addCommand(m.KeyCode.Enter,() => latest.current.onSave?.(),"!suggestWidgetVisible && !inSnippetMode");
    if (p.onCancel) ed.addCommand(m.KeyCode.Escape,() => latest.current.onCancel?.(),"!suggestWidgetVisible && !parameterHintsVisible");
    if (p.autoFocus) {ed.setPosition(model.getPositionAt(model.getValueLength())); ed.focus();}
    return () => {contexts.delete(model); ed.dispose(); model.dispose(); editor.current=null;};
  },[]);
  useLayoutEffect(() => {
    const ed = editor.current;
    ed?.updateOptions({readOnly:!!props.readOnly});
    if (ed && ed.getValue() !== props.value) ed.setValue(props.value);
  },[props.value,props.readOnly]);
  useLayoutEffect(() => {
    const model = editor.current?.getModel();
    if (!model) return;
    const markers = (props.diagnostics ?? []).flatMap(d => {
      if (d.start == null && (!d.line || !d.column)) return [];
      const s = d.start != null ? model.getPositionAt(d.start) : new m.Position(d.line!,d.column!);
      const e = d.end != null ? model.getPositionAt(d.end) : new m.Position(s.lineNumber,s.column+1);
      return [{message:d.message,severity:m.MarkerSeverity.Error,startLineNumber:s.lineNumber,startColumn:s.column,
        endLineNumber:e.lineNumber,endColumn:e.equals(s) ? s.column+1 : e.column}];
    });
    m.editor.setModelMarkers(model,"floem",markers);
  },[props.diagnostics,props.value]);
  useImperativeHandle(props.handle,() => ({
    getRunnableText() {
      const ed = editor.current, sel = ed?.getSelection();
      return sel && !sel.isEmpty() ? ed?.getModel()?.getValueInRange(sel) ?? "" : ed?.getValue() ?? "";
    },
    focus:() => editor.current?.focus()
  }),[]);
  return <div ref={host} data-floem-editor={props.dialect} style={{height:props.height ?? 150,minWidth:0,width:"100%",textAlign:"left"}}/>;
}
