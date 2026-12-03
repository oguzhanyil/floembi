import { ModalBackdrop } from "@floem/designer/src/ModalBackdrop";
import type { ArrowField, PythonCapability, PythonStep, TransformPreview, TransformStep } from "@floem/client";
import { useEffect, useRef, useState } from "react";
import { useClient, toUiError } from "../api";

import { CodeEditor, messageDiagnostics } from "@floem/designer/src/code";
import { useStepSchema } from "./useStepSchema";

export function PythonStepDialog({table, preceding, initial, onApply, onClose}: {
  table: string; preceding: TransformStep[]; initial?: PythonStep;
  onApply: (s: PythonStep) => void; onClose: () => void;
}) {
  const client = useClient();
  const [code, setCode] = useState(initial?.code ?? "def transform(batch):\n    return batch");
  const [schema, setSchema] = useState(initial ? JSON.stringify(initial.output_schema, null, 2) : "");
  const [access, setAccess] = useState<PythonCapability>({available:false, reason:"İşçi yapılandırması kontrol ediliyor…"});
  const [error, setError] = useState("");
  const input = useStepSchema(table,preceding,access.available);
  const [busy, setBusy] = useState(false);
  const [sample, setSample] = useState<{recipe:PythonStep; preview:TransformPreview} | null>(null);
  const op = useRef<string | null>(null);
  useEffect(() => {
    let alive = true;
    client.pythonCapability().then(v => { if (alive) setAccess(v); })
      .catch(e => { if (alive) setAccess({available:false, reason:toUiError(e).message}); });
    return () => {
      alive = false;
      const id = op.current;
      op.current = null;
      if (id) void client.cancelTransform(id).catch(() => {});
    };
  }, [client]);

  async function preview() {
    if (op.current || !access.available) return;
    let output: ArrowField[] | null = null;
    if (schema.trim()) {
      try { output = JSON.parse(schema); if (!Array.isArray(output)) throw Error(); }
      catch { setError("Çıktı şemasını name ve type alanları olan bir JSON dizisi olarak girin."); return; }
    }
    const id = crypto.randomUUID();
    op.current = id;
    setBusy(true); setError(""); setSample(null);
    try {
      const recipe = await client.pythonDraft(table, preceding, code, output, id);
      if (op.current !== id) return;
      const data = await client.transformPreview(table, [...preceding, recipe], null, 50, id);
      if (op.current === id) {
        if (data.error) setError(data.error.message);
        else setSample({recipe, preview:data});
      }
    } catch (e) { if (op.current === id) setError(toUiError(e).message); }
    finally { if (op.current === id) { op.current = null; setBusy(false); } }
  }
  return <ModalBackdrop className="modal-backdrop"><section className="modal pq-sql" role="dialog" aria-label="Python dönüşümü">
    <header className="modal-head"><h2>Python dönüşümü</h2></header><div className="modal-body">
      <p>Her Arrow parçası için bir RecordBatch döndürün. Sütun işlemlerinde <code>pc</code> kullanabilirsiniz.</p>
      {!access.available && <p role="status">{access.reason}</p>}
      <div>Python kodu<CodeEditor operations={access.operations} dialect="python" {...input} label="Python kodu" value={code} readOnly={busy || !access.available}
        diagnostics={messageDiagnostics(error)} onPreview={() => void preview()} onChange={v => {setCode(v); setSample(null); setError("");}} /></div>
      {input.error && <p role="alert">{input.error}</p>}
      <label>Çıktı şeması <small>Boş bırakırsanız girdi şeması kullanılır.</small>
        <textarea className="pq-python-code" rows={3} value={schema} disabled={busy || !access.available} spellCheck={false}
          placeholder={'[{"name":"Tutar","type":"double"}]'} onChange={e=>{setSchema(e.target.value); setSample(null);}} /></label>
      {error && <p role="alert">{error}</p>}
      {sample && <div className="pq-sql-result"><p>Girdi · {sample.recipe.input_schema.map(f=>f.name+" ("+f.type+")").join(", ")}</p>
        <table className="grid"><thead><tr>{sample.recipe.output_schema.map(f=><th key={f.name}>{f.name} <small>{f.type}</small></th>)}</tr></thead>
          <tbody>{sample.preview.rows.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v == null ? "null" : String(v)}</td>)}</tr>)}</tbody></table>
        <p>{sample.preview.rows.length} satır · Python {sample.recipe.runtime.python} · PyArrow {sample.recipe.runtime.pyarrow}</p></div>}
    </div><footer className="modal-foot"><button onClick={onClose}>Vazgeç</button>
      {busy ? <button onClick={()=>{const id=op.current; op.current=null; setBusy(false); setError("Önizleme iptal edildi."); if(id) void client.cancelTransform(id).catch(()=>{});}}>Durdur</button>
        : <button disabled={!access.available || !code.trim()} onClick={()=>void preview()}>Doğrula ve önizle</button>}
      <button className="primary" disabled={!sample || busy} onClick={()=>sample && onApply(sample.recipe)}>Uygula</button>
    </footer></section></ModalBackdrop>;
}
