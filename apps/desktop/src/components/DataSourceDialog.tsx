import { ModalBackdrop } from "@floem/designer/src/ModalBackdrop";
import type { Connection, DataSource } from "@floem/client";
import { useState, type FormEvent } from "react";
import { toUiError, useClient, useConnectorCatalog, type UiError } from "../api";
import { useDocument } from "../document";
import { ErrorBox } from "./ErrorBox";
import { GetDataDialog } from "./GetDataDialog";

interface Props {
  sources: DataSource[];
  connections: Connection[];
  onConnected(connection: Connection): void;
  onClose(): void;
}

export function DataSourceDialog(props: Props) {
  const [id, setId] = useState(props.sources[0]?.id);
  const source = props.sources.find(s => s.id === id) ?? props.sources[0];
  return source && <SourceForm key={source.id} {...props} source={source} choose={setId} />;
}

function SourceForm({ sources, source, connections, choose, onConnected, onClose }: Props & {
  source: DataSource; choose(id: string): void;
}) {
  const client = useClient();
  const catalog = useConnectorCatalog();
  const { doc, trackJob, reload } = useDocument();
  const tables = doc!.model.tablolar.filter(t => t.sorgu?.kaynak === source.id);
  const databases = new Set(tables.map(t => t.sorgu?.veritabani).filter(Boolean));
  const options = connections.filter(c => c.kind === source.tur);
  const matching = options.filter(c => c.server === source.sunucu && c.auth === source.kimlik &&
    (c.user ?? "") === (source.kullanici ?? "") &&
    Object.entries(source.ayarlar ?? {}).every(([key, value]) => c.settings?.[key] === value));
  const [id, setId] = useState((matching.find(c => c.database === source.veritabani) ?? matching[0])?.id ?? "");
  const [database, setDatabase] = useState(databases.size > 1 ? "" : source.veritabani ?? [...databases][0] ?? "");
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<UiError | null>(null);
  const target = options.find(c => c.id === id);
  const hasDatabase = source.tur === "sqlserver" || source.tur === "hana";

  function select(connection?: Connection) {
    setId(connection?.id ?? "");
    setDatabase(source.tur === "hana" && connection?.database ? connection.database :
      databases.size > 1 ? "" : connection?.database ?? source.veritabani ?? [...databases][0] ?? "");
    setError(null);
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!target || busy) return;
    setBusy(true);
    setError(null);
    try {
      const job = await client.refreshSource(source.id, target.id, hasDatabase ? database.trim() || null : null);
      trackJob(job);
      if (job.status !== "running") await reload();
      onClose();
    } catch (e) {
      setError(toUiError(e));
    } finally {
      setBusy(false);
    }
  }
  if (adding) return <GetDataDialog sourceKind={source.tur} onClose={() => setAdding(false)}
    onConnected={c => { onConnected(c); select(c); setAdding(false); }} />;
  return <ModalBackdrop role="dialog" aria-modal="true" aria-label="Bağlantıyı değiştir" className="modal-backdrop">
    <form className="modal" onSubmit={submit} aria-label="Bağlantıyı değiştir">
      <header className="modal-head"><h2>Bağlantıyı değiştir</h2>
        <button type="button" className="link" onClick={onClose} disabled={busy} aria-label="Kapat">✕</button>
      </header>
      <div className="modal-body form">
        <label>Rapordaki veri kaynağı<select value={source.id} onChange={e => choose(e.target.value)} disabled={busy}>
          {sources.map(s => <option key={s.id} value={s.id}>
            {catalog.label(s.tur)} · {s.sunucu || s.id}{s.veritabani && " · " + s.veritabani}{s.kullanici && " · " + s.kullanici}
            {sources.length > 1 && " · " + doc!.model.tablolar.filter(t => t.sorgu?.kaynak === s.id).map(t => t.ad).join(", ")}
          </option>)}
        </select></label>
        <p className="hint">Yenilenecek tablolar ({tables.length}) · {tables.map(t => t.ad).join(", ")}</p>
        <label>Hedef bağlantı<select required value={id} onChange={e => select(options.find(c => c.id === e.target.value))} disabled={busy}>
          <option value="">Bağlantı seçin</option>
          {options.map(c => <option key={c.id} value={c.id}>{c.server || c.id}{c.database && " · " + c.database}{c.user && " · " + c.user}</option>)}
        </select></label>
        {hasDatabase && <label>{source.tur === "hana" ? "Hedef şema" : "Hedef veritabanı"}
          <input value={database} onChange={e => setDatabase(e.target.value)} disabled={busy}
            readOnly={source.tur === "hana" && !!target?.database}
            placeholder="Tabloların mevcut seçimini koru" maxLength={128} />
        </label>}
        {error && <ErrorBox error={error} />}
        <small>Uicons by <a href="https://www.flaticon.com/uicons" target="_blank" rel="noreferrer">Flaticon</a></small>
      </div>
      <footer className="modal-foot">
        <button type="button" onClick={() => setAdding(true)} disabled={busy}>Yeni {catalog.label(source.tur)} bağlantısı</button>
        <button className="primary" disabled={busy || !target}>{busy ? "Başlatılıyor…" : "Bağlantıyı uygula ve yenile"}</button>
      </footer>
    </form>
  </ModalBackdrop>;
}
