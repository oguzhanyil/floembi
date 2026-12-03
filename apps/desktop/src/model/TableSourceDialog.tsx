import { ModalBackdrop } from "@floem/designer/src/ModalBackdrop";
import type { Connection, QueryResult } from "@floem/client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { toUiError, useClient, useConnectorCatalog, type UiError } from "../api";
import { useDocument } from "../document";
import { ErrorBox } from "../components/ErrorBox";
import { GetDataDialog } from "../components/GetDataDialog";

import { CodeEditor, messageDiagnostics } from "@floem/designer/src/code";
import { ResultGrid } from "../components/ResultGrid";

function SourceSql({sql,setSql,id,database,busy}:{sql:string; setSql(v:string):void; id?:string; database:string; busy:boolean}) {
  const client = useClient();
  const [sample,setSample] = useState<QueryResult>();
  const [error,setError] = useState("");
  const [running,setRunning] = useState(false);
  const request = useRef(0);
  useEffect(() => () => {request.current++;},[]);
  async function preview() {
    if (running || busy || !sql.trim()) return;
    if (!id) {setError("Önizleme için listeden kayıtlı bağlantıyı seçin."); return;}
    const seq = ++request.current;
    setRunning(true); setError(""); setSample(undefined);
    try {
      const data = await client.runSql(id,database || null,sql,50);
      if (seq === request.current) setSample(data);
    } catch(e) {if (seq === request.current) setError(toUiError(e).message);}
    finally {if (seq === request.current) setRunning(false);}
  }
  return <div>Kaynak SQL sorgusu
    <CodeEditor dialect="source" scope={JSON.stringify([id,database])} label="Kaynak SQL sorgusu" value={sql}
      readOnly={running || busy} diagnostics={messageDiagnostics(error)} onPreview={() => void preview()}
      onChange={v => {setSql(v);setSample(undefined);setError("");}}/>
    <button type="button" disabled={running || busy || !sql.trim()} onClick={() => void preview()}>İlk 50 satırı önizle</button>
    {error && <p role="alert">{error}</p>}
    {sample && <ResultGrid result={sample}/>}
  </div>;
}

export function TableSourceDialog({ table, onClose }: { table: string; onClose(): void }) {
  const client = useClient();
  const { doc, trackJob, reload } = useDocument();
  const original = doc!.model.tablolar.find(t => t.ad === table)?.sorgu;
  const source = doc!.model.veri_kaynaklari.find(s => s.id === original?.kaynak);
  const [connections, setConnections] = useState<Connection[]>([]);
  const [connectionId, setConnectionId] = useState("");
  const [sqlMode, setSqlMode] = useState(!!original?.sql);
  const [sql, setSql] = useState(original?.sql ?? "");
  const [name, setName] = useState(original?.tablo ?? "");
  const [headerRow, setHeaderRow] = useState(String(original?.baslik_satiri ?? 1));
  const [sheets, setSheets] = useState<string[]>([]);
  const [schema, setSchema] = useState(original?.sema ?? "");
  const [database, setDatabase] = useState(original?.veritabani ?? source?.veritabani ?? "");
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<UiError | null>(null);
  const current = connections.find(c => c.id === connectionId);
  const kind = current?.kind ?? source?.tur;
  const { types } = useConnectorCatalog();
  const file = types?.find(t => t.kind === kind)?.family === "file";
  const excel = kind === "xlsx";
  const workbookId = excel ? current?.id ?? connections.find(c => c.id === original?.kaynak
    || (c.kind === "xlsx" && c.server === source?.sunucu))?.id : undefined;
  useEffect(() => {
    let active = true;
    setSheets([]);
    if (workbookId) client.objects(workbookId, "Dosya")
      .then(items => { if (active) setSheets(items.map(item => item.name)); })
      .catch(e => { if (active) setError(toUiError(e)); });
    return () => { active = false; };
  }, [client, workbookId]);
  const singleTable = file || kind === "rest";
  useEffect(() => {
    let active = true;
    client.listConnections().then(cs => { if (active) setConnections(cs); })
      .catch(e => { if (active) setError(toUiError(e)); });
    return () => { active = false; };
  }, [client]);

  function choose(connection?: Connection) {
    setConnectionId(connection?.id ?? "");
    setDatabase(connection ? connection.database ?? "" : original?.veritabani ?? source?.veritabani ?? "");
    setSchema(connection ? (connection.kind === "hana" ? connection.database ?? "" : "") : original?.sema ?? "");
    setError(null);
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy || !kind) return;
    setBusy(true);
    setError(null);
    try {
      const job = await client.changeTableSource(doc!.id, {
        model_table: table, connection_id: connectionId || null, database: database.trim() || null,
        schema_name: schema.trim() || null, table: excel ? name : singleTable ? "Kayıtlar" : sqlMode ? null : name.trim(),
        sql: !singleTable && sqlMode ? sql.trim() : null,
        header_row: excel ? Number(headerRow) : undefined,
      });
      trackJob(job);
      if (job.status !== "running") await reload();
      onClose();
    } catch (e) { setError(toUiError(e)); } finally { setBusy(false); }
  }
  if (adding) return <GetDataDialog onClose={() => setAdding(false)} onConnected={c => {
    setConnections(cs => [...cs.filter(v => v.id !== c.id), c]);
    choose(c); setAdding(false);
  }} />;
  return <ModalBackdrop className="modal-backdrop">
    <form className="modal navigator" role="dialog" aria-label="Tablo kaynağını düzenle" onSubmit={submit}>
      <header className="modal-head"><h2>{table} · Kaynağı düzenle</h2>
        <button type="button" className="link" disabled={busy} onClick={onClose} aria-label="Kapat">✕</button>
      </header>
      <div className="modal-body form">
        <label>Bağlantı<select value={connectionId} onChange={e => choose(connections.find(c => c.id === e.target.value))}>
          <option value="" disabled={!source}>{source ? "Mevcut bağlantı · " + source.sunucu : "Bağlantı seçin"}</option>
          {connections.map(c => <option key={c.id} value={c.id}>{[c.kind, c.server, c.database, c.user].filter(Boolean).join(" · ")}</option>)}
        </select></label>
        {(kind === "sqlserver" || kind === "hana") && <label>Veritabanı / şema<input value={database}
          onChange={e => setDatabase(e.target.value)} /></label>}
        {singleTable ? <label>{file ? "Dosya yolu" : "REST kaynak yolu"}<input readOnly
          value={file ? current?.server ?? source?.sunucu ?? "" : database} /></label> : <>
          <label>Veri alma yöntemi<select value={sqlMode ? "sql" : "table"} onChange={e => setSqlMode(e.target.value === "sql")}>
            <option value="table">Tablo veya görünüm</option><option value="sql">SQL sorgusu</option>
          </select></label>
          {sqlMode ? <SourceSql key={JSON.stringify([connectionId,database])} sql={sql} setSql={setSql} busy={busy}
            id={connectionId || connections.find(c => c.id === original?.kaynak)?.id} database={database} /> : <>
            <label>Şema<input value={schema} onChange={e => setSchema(e.target.value)} /></label>
            <label>Kaynak tablo veya görünüm adı<input value={name} onChange={e => setName(e.target.value)} required /></label>
          </>}
        </>}
        {excel && <>
          <label>Çalışma sayfası{sheets.length ? <select value={name} onChange={e => setName(e.target.value)} required>
            {!sheets.includes(name) && <option value="">Sayfa seçin</option>}
            {sheets.map(sheet => <option key={sheet}>{sheet}</option>)}
          </select> : <input value={name} onChange={e => setName(e.target.value)} required />}</label>
          <label>Başlık satırı<input type="number" min={1} max={1048576} step={1} value={headerRow}
            onChange={e => setHeaderRow(e.target.value)} required /></label>
        </>}
        <p className="hint">Raporlarda ve dönüşüm adımlarında kullanılan sütun adlarını yeni kaynakta koruyun.</p>
        {error && <ErrorBox error={error} />}
      </div>
      <footer className="modal-foot">
        <button type="button" onClick={() => setAdding(true)} disabled={busy}>Yeni bağlantı</button>
        <button className="primary" disabled={busy || !kind || !types || (!singleTable && !(sqlMode ? sql : name).trim())
          || (excel && (!name || (sheets.length > 0 && !sheets.includes(name))))}>Uygula ve yenile</button>
      </footer>
    </form>
  </ModalBackdrop>;
}
