import type { Connection } from "@floem/client";
import { useEffect, useState, type FormEvent } from "react";
import { toUiError, useClient, useConnectorCatalog, type UiError } from "../api";
import { useDocument } from "../document";
import { ErrorBox } from "../components/ErrorBox";
import { GetDataDialog } from "../components/GetDataDialog";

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
  return <div className="modal-backdrop">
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
          {sqlMode ? <label>Kaynak SQL sorgusu<textarea rows={10} value={sql} spellCheck={false}
            onChange={e => setSql(e.target.value)} required /></label> : <>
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
  </div>;
}
