import type { Connection, ImportItem, QueryResult } from "@floem/client";
import { useEffect, useRef, useState } from "react";
import { toUiError, useClient, useConnectorCatalog, type UiError } from "../api";
import { ErrorBox } from "./ErrorBox";
import { ResultGrid, resultSummary } from "./ResultGrid";
import { SqlEditor, type SqlEditorHandle } from "./SqlEditor";

const LIMITS = [100, 1000, 10000];

export interface SqlSource {
  id: string;
  database: string | null;
  databases?: string[];
}

/** SQL penceresi: bağlantı + veritabanı seç, yalnızca SELECT çalıştır, sonucu gör. */
export function SqlView({
  connections, source, onSourceChange, onNewConnection, onImport, onProcedure,
}: {
  connections: Connection[];
  source: SqlSource | null;
  onSourceChange: (source: SqlSource) => void;
  onProcedure?: (connectionId: string, item: ImportItem) => Promise<boolean>;
  onNewConnection: () => void;
  /** Sorguyu modele tablo olarak yükler (Power BI: "SQL deyimi" ile veri al) */
  onImport?: (connectionId: string, database: string | undefined, sql: string, name: string) => Promise<boolean>;
}) {
  const client = useClient();
  const { types } = useConnectorCatalog();
  const sqlConnections = connections.filter(c => types?.some(t => t.kind === c.kind && t.capabilities.sql_import));
  const conn = sqlConnections.find(c => c.id === source?.id) ?? sqlConnections[0];
  const connId = conn?.id ?? "";
  const selected = source?.id === connId ? source : null;
  const [catalog, setCatalog] = useState<{ id: string; databases: string[]; error?: UiError } | null>(null);
  const available = selected?.databases ?? (catalog?.id === connId ? catalog.databases : []);
  const database = selected?.database ?? conn?.database ?? (available.length === 1 ? available[0] : "");
  const databases = database && !available.includes(database) ? [database, ...available] : available;
  const defaultDatabase = databases.length === 0 && (!!selected?.databases || catalog?.id === connId);
  const sourceReady = !!connId && (!!database || defaultDatabase);
  const [limit, setLimit] = useState(100);
  const [result, setResult] = useState<QueryResult | null>(null);
  const [error, setError] = useState<UiError | null>(null);
  const [running, setRunning] = useState(false);
  const [importing, setImporting] = useState(false);
  const previewRequest = useRef(0);
  const [tableName, setTableName] = useState("Sorgu1");
  const editor = useRef<SqlEditorHandle>(null);
  const [schema, setSchema] = useState("dbo");
  const [routine, setRoutine] = useState("");
  const [args, setArgs] = useState<string[]>([]);

  function queryText() {
    const sql = editor.current?.getRunnableText().trim();
    if (!sql) {
      setError({ message: "Bir SELECT sorgusu girin." });
      editor.current?.focus();
    }
    return sql;
  }

  async function importQuery() {
    if (!sourceReady || !onImport || running || importing) return;
    const sql = queryText();
    if (!sql) return;
    if (!tableName.trim()) {
      setError({ message: "Modele yüklemek için bir tablo adı girin" });
      return;
    }
    setError(null);
    setImporting(true);
    try {
      await onImport(connId, database || undefined, sql, tableName.trim());
    } finally {
      setImporting(false);
    }
  }

  useEffect(() => {
    if (!connId || selected?.databases) return;
    let active = true;
    client.databases(connId).then((items) => {
      if (active) setCatalog({ id: connId, databases: items });
    }).catch((err) => {
      if (active) setCatalog({ id: connId, databases: [], error: toUiError(err) });
    });
    return () => { active = false; };
  }, [client, connId, selected?.databases]);

  useEffect(() => {
    setResult(null);
    setError(null);
    setRunning(false);
    return () => { previewRequest.current++; };
  }, [connId, database]);

  async function run() {
    if (!sourceReady || running || importing) return;
    const sql = queryText();
    if (!sql) return;
    const request = ++previewRequest.current;
    setRunning(true);
    setError(null);
    try {
      const data = await client.runSql(connId, database || null, sql, limit);
      if (request === previewRequest.current) setResult(data);
    } catch (e) {
      if (request === previewRequest.current) {
        setResult(null);
        setError(toUiError(e));
      }
    } finally {
      if (request === previewRequest.current) setRunning(false);
    }
  }

  if (sqlConnections.length === 0) {
    return (
      <div className="empty-state">
        <h2>SQL sorgusu</h2>
        <p>Sorgu yazmak için SQL Server, SAP HANA veya SQLite bağlantısı ekleyin.</p>
        <button className="primary" onClick={onNewConnection}>
          Veri kaynağı ekle
        </button>
      </div>
    );
  }

  return (
    <div className="sql-view">
      <div className="toolbar">
        <label>
          Bağlantı
          <select value={connId} onChange={(e) => onSourceChange({ id: e.target.value, database: null })}>
            {sqlConnections.map((c) => (
              <option key={c.id} value={c.id}>
                {[c.server, c.database, c.auth === "windows" ? "Windows" : c.user].filter(Boolean).join(" · ")}
              </option>
            ))}
          </select>
        </label>
        <button onClick={onNewConnection}>Bağlantı ekle</button>
        <label>
          Veritabanı
          <select value={database} onChange={(e) => onSourceChange({ id: connId, database: e.target.value, databases: selected?.databases })}>
            {!database && <option value="">{defaultDatabase ? "Bağlantının varsayılanı" : "Veritabanı seçin"}</option>}
            {databases.map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        </label>
        <label>
          Önizleme satır sınırı
          <select value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
            {LIMITS.map((l) => (
              <option key={l} value={l}>
                {l.toLocaleString("tr-TR")}
              </option>
            ))}
          </select>
        </label>
        <button className="primary" onClick={run} disabled={running || importing || !sourceReady}>
          {running ? "Çalışıyor…" : "Önizle"}
        </button>
        <span className="muted">Ctrl+Enter veya F5 ile önizleyin. Seçili metin varsa o sorgu kullanılır.</span>
        {onImport && (
          <>
            <span className="spacer" />
            <label>
              Tablo adı
              <input type="text" value={tableName} onChange={(e) => setTableName(e.target.value)} />
            </label>
            <button onClick={importQuery} disabled={running || importing || !sourceReady}
              title="Önizleme sınırı yalnızca ekranda gösterilen satırlara uygulanır">
              {importing ? "Başlatılıyor…" : "Tüm sonucu modele yükle"}
            </button>
          </>
        )}
      </div>
      {onProcedure && conn?.kind === "sqlserver" && <details>
        <summary>Saklı yordamdan veri al</summary>
        <div className="toolbar"><label>Şema<input value={schema} onChange={e => setSchema(e.target.value)} /></label>
          <label>Yordam adı<input value={routine} onChange={e => setRoutine(e.target.value)} /></label>
          {args.map((v,i) => <label key={i}>Parametre {i+1}<input value={v} onChange={e => setArgs(args.map((a,j) => j===i ? e.target.value : a))} /></label>)}
          <button onClick={() => setArgs([...args,""])}>Parametre ekle</button>{args.length > 0 && <button onClick={() => setArgs(args.slice(0,-1))}>Son parametreyi kaldır</button>}
          <button disabled={!sourceReady || !schema.trim() || !routine.trim() || !tableName.trim()} onClick={() => onProcedure(connId, {
            database: database || undefined, procedure: routine.trim(), schema: schema.trim(), arguments: args, name: tableName.trim()
          })}>Yordamı çalıştır ve sonucu içe aktar</button></div>
        <small>Parametreleri yordamın tanım sırasıyla girin. İlk sonuç kümesi belgeye anlık görüntü olarak kaydedilir.</small>
      </details>}
      <div className="sql-split">
        <SqlEditor ref={editor} initial="" onRun={run} />
        <div className="sql-results">
          {!selected?.databases && catalog?.id === connId && catalog.error && <ErrorBox error={catalog.error} />}
          {error && <ErrorBox error={error} onClose={() => setError(null)} />}
          {result && (
            <>
              <div className="status">{resultSummary(result)}</div>
              <ResultGrid result={result} />
            </>
          )}
          {!result && !error && <p className="muted pad">Sonuçlar burada görünecek.</p>}
        </div>
      </div>
    </div>
  );
}
