import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import { monaco } from "../monaco";

export interface SqlEditorHandle {
  /** Seçili metin varsa onu, yoksa tüm metni döndürür (SSMS davranışı). */
  getRunnableText(): string;
  focus(): void;
}

interface EditorProps {
  initial: string;
  onRun: () => void;
  language?: string;
  onChange?: (text: string) => void;
  readOnly?: boolean;
  ariaLabel?: string;
}

export const SqlEditor = forwardRef<SqlEditorHandle, EditorProps>(
  function SqlEditor({ initial, onRun, onChange, readOnly, ariaLabel, language = "sql" }, ref) {
    const host = useRef<HTMLDivElement>(null);
    const editor = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);
    const runRef = useRef(onRun);
    runRef.current = onRun;
    const changeRef = useRef(onChange);
    changeRef.current = onChange;

    useEffect(() => {
      const ed = monaco.editor.create(host.current!, {
        value: initial,
        language,
        ariaLabel,
        placeholder: "SELECT … FROM … WHERE …",
        automaticLayout: true,
        minimap: { enabled: false },
        fontSize: 13,
        lineNumbers: "on",
        scrollBeyondLastLine: false,
        renderWhitespace: "none",
        tabSize: 4,
      });
      ed.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter, () => runRef.current());
      ed.addCommand(monaco.KeyCode.F5, () => runRef.current());
      ed.onDidChangeModelContent(() => changeRef.current?.(ed.getValue()));
      editor.current = ed;
      return () => ed.dispose();
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    useEffect(() => { editor.current?.updateOptions({ readOnly: !!readOnly }); }, [readOnly]);

    useImperativeHandle(ref, () => ({
      getRunnableText() {
        const ed = editor.current;
        if (!ed) return "";
        const sel = ed.getSelection();
        const model = ed.getModel();
        if (sel && model && !sel.isEmpty()) return model.getValueInRange(sel);
        return ed.getValue();
      },
      focus() {
        editor.current?.focus();
      },
    }));

    return <div className="code-editor" ref={host} />;
  },
);
