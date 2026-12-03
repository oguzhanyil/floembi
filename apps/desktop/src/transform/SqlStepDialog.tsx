import { ModalBackdrop } from "@floem/designer/src/ModalBackdrop";
import type { TransformPreview, TransformStep } from "@floem/client";
import { useEffect, useRef, useState } from "react";
import { toUiError, useClient } from "../api";
import { CodeEditor, messageDiagnostics } from "@floem/designer/src/code";
import { useStepSchema } from "./useStepSchema";

export function SqlStepDialog({ table, preceding, initial, onApply, onClose }: {
  table: string; preceding: TransformStep[]; initial: string;
  onApply: (step: TransformStep) => void; onClose: () => void;
}) {
  const client = useClient();
  const input = useStepSchema(table,preceding);
  const [sql, setSql] = useState(initial);
  const [result, setResult] = useState<TransformPreview | null>(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const operation = useRef<string | null>(null);
  useEffect(() => () => {
    const id = operation.current;
    operation.current = null;
    if (id) void client.cancelTransform(id).catch(() => {});
  }, [client]);

  async function preview() {
    if (operation.current || !sql.trim()) return;
    if (sql.length > 16000) { setError("SQL sorgusu en fazla 16.000 karakter olabilir."); return; }
    const id = crypto.randomUUID();
    operation.current = id;
    setRunning(true);
    setResult(null);
    setError("");
    try {
      const data = await client.transformPreview(table, [...preceding, { tur: "sql_donusumu", sql }], null, 50, id);
      if (operation.current !== id) return;
      if (data.error) setError(data.error.message);
      else setResult(data);
    } catch (e) {
      if (operation.current === id) setError(toUiError(e).message);
    } finally {
      if (operation.current === id) { operation.current = null; setRunning(false); }
    }
  }

  return <ModalBackdrop className="modal-backdrop">
    <section className="modal pq-sql" role="dialog" aria-label="SQL dönüşümü">
      <header className="modal-head"><h2>SQL dönüşümü</h2></header>
      <div className="modal-body">
        <CodeEditor dialect="prepare" {...input} value={sql} label="DuckDB sorgusu" diagnostics={messageDiagnostics(error)} readOnly={running} onPreview={() => void preview()}
          onChange={value => { setSql(value); setResult(null); setError(""); }} />
        {input.error && <p role="alert">{input.error}</p>}
        <p className="hint">Önceki adımın sütunlarını <code>input</code> tablosundan seçin. Önizleme en fazla 50 satır gösterir.</p>
        {error && <p role="alert">{error}</p>}
        {result && <div className="pq-sql-result"><table className="grid"><thead><tr>
          {result.columns.map(c => <th key={c.name}>{c.name} <small>{c.type}</small></th>)}
        </tr></thead><tbody>{result.rows.map((row, i) =>
          <tr key={i}>{row.map((v, j) => <td key={j}>{v == null ? "null" : String(v)}</td>)}</tr>)}</tbody></table>
          <p>{result.rows.length} satır{result.truncated && " · devamı var"}</p></div>}
      </div>
      <footer className="modal-foot">
        <button onClick={onClose}>Vazgeç</button>
        {running ? <button onClick={() => operation.current && void client.cancelTransform(operation.current).catch(e => setError(toUiError(e).message))}>Sorguyu durdur</button>
          : <button onClick={() => void preview()} disabled={!sql.trim()}>Doğrula ve önizle</button>}
        <button className="primary" disabled={!result || running} onClick={() => onApply({ tur: "sql_donusumu", surum: 1, sql })}>Uygula</button>
      </footer>
    </section>
  </ModalBackdrop>;
}
