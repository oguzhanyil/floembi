import type { PreparedVersion, WebClient } from "@floem/client";
import { useEffect, useState } from "react";
import { Link, useSession } from "./session";
import { QualityPanel, statusLabel } from "./quality";

const date = (value: string) => new Date(value).toLocaleString("tr-TR");
const message = (e: unknown) => e instanceof Error ? e.message : "Veri kümesi açılamadı.";
type Detail = Awaited<ReturnType<WebClient["preparedDataset"]>>;

export function PreparedPage({ id }: { id: string }) {
  const { client, guard, workspaces } = useSession();
  const [dataset, setDataset] = useState<Detail | null>(null);
  const [number, setNumber] = useState(0);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    guard(client.preparedDataset(id)).then(data => {
      if (active) { setDataset(data); setNumber(data.version); setError(""); }
    }).catch(e => { if (active) setError(message(e)); });
    return () => { active = false; };
  }, [id, client, guard, revision]);
  return <main className="page-wrap">
    {error && <p role="alert">{error}</p>}
    {!dataset ? !error && <p>Yükleniyor…</p> : <>
      <Link to={`/workspaces/${dataset.workspace_id}`}>Çalışma alanına dön</Link>
      <h1>{dataset.name}</h1>
      {dataset.description && <p>{dataset.description}</p>}
      <p>Hazırlanmış veri kümesi · Sahibi {dataset.owner}</p>
      <p>{dataset.version ? `Güncel veri sürümü v${dataset.version} · Kalite: ${dataset.quality_status ? statusLabel[dataset.quality_status] : "Ölçülmedi"}` : "Henüz yayımlanmış veri sürümü yok."}</p>
      <p>Son deneme · {dataset.last_run ? `#${dataset.last_run.id} · ${statusLabel[dataset.last_run.status]}` : "Kayıt yok"}</p>
      {dataset.refreshed_at && <p>Son başarılı yenileme {date(dataset.refreshed_at)}</p>}
      <button onClick={() => setRevision(n => n + 1)}>Durumu yenile</button>
      {workspaces.some(w => w.id === dataset.workspace_id && w.role === "admin") && <SqlPermission id={id} />}
      {dataset.version > 0 && <RefreshPrepared key={id} id={id} revision={revision} onDone={() => setRevision(n => n + 1)} />}
      {!!dataset.models?.length && <section><h2>Bağlı anlam modelleri ve raporlar</h2><ul>{dataset.models.map(m =>
        <li key={m.id}><strong>{m.name}</strong> · Model v{m.version} · Veri v{m.binding.data_version}
          {m.binding.policy === "fixed" ? " (sabit)" : " (en yeni uyumlu)"}
          {m.binding.issue && <p className="warn-text">Veri v{m.binding.checked_version} uyumsuz. {m.binding.issue}</p>}
          <ul>{m.reports.map(r => <li key={r.id}><Link to={`/reports/${r.id}`}>{r.name}</Link></li>)}</ul>
        </li>)}</ul></section>}
      <QualityPanel key={id} id={id} version={dataset.version} revision={revision} />
      {number > 0 && <><label>Sürüm <select value={number} onChange={e => setNumber(Number(e.target.value))}>
        {dataset.versions.map(v => <option value={v.version} key={v.version}>v{v.version} · {date(v.published_at)}</option>)}
      </select></label>
      <VersionView key={number} id={id} number={number} current={number === dataset.version}
        onRemove={() => setRevision(n => n + 1)} /></>}
    </>}
  </main>;
}

function RefreshPrepared({ id, revision, onDone }: { id: string; revision: number; onDone(): void }) {
  const { client, guard } = useSession();
  const [options, setOptions] = useState<{ id: string; name: string }[]>([]);
  const [source, setSource] = useState("");
  const [operation, setOperation] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    guard(client.preparedRefreshSources(id)).then(rows => {
      if (active) { setOptions(rows); setSource(old => rows.some(r => r.id === old) ? old : ""); }
    }).catch(e => { if (active) setError(message(e)); });
    return () => { active = false; };
  }, [id, client, guard, revision]);
  async function refresh() {
    const token = crypto.randomUUID();
    setOperation(token); setError("");
    try { await guard(client.refreshPrepared(id, source, token)); }
    catch (e) { setError(message(e)); }
    finally { setOperation(""); onDone(); }
  }
  return <>{error && <p role="alert">{error}</p>}{options.length > 0 && <section>
    <label>Floemway kaynağı <select disabled={!!operation} value={source} onChange={e => setSource(e.target.value)}>
      <option value="">Kaynak seçin</option>{options.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}
    </select></label>
    <button disabled={!!operation || !source} onClick={() => void refresh()}>{operation ? "Yenileniyor…" : "Şimdi yenile"}</button>
    {operation && <button onClick={() => void guard(client.stopPreparedRefresh(id, operation)).catch(e => setError(message(e)))}>Yenilemeyi durdur</button>}
  </section>}</>;
}

function SqlPermission({ id }: { id: string }) {
  const { client, guard } = useSession();
  const [email, setEmail] = useState("");
  const [note, setNote] = useState("");
  async function apply(enabled: boolean) {
    try {
      await guard(client.exploreSqlPermission(id, email.trim(), enabled));
      setNote(enabled ? "SQL sorgulama yetkisi verildi." : "SQL sorgulama yetkisi kaldırıldı.");
    } catch (e) { setNote(message(e)); }
  }
  return <details><summary>Hazırlanmış veriyi sorgulama yetkisi</summary><p>Bu izin, seçilen kümenin ham tablolarını ve sürümlerini SQL ile okumaya açar.</p>
    <label>Uzmanın e-postası <input type="email" value={email} onChange={e => setEmail(e.target.value)} /></label>
    <button disabled={!email.trim()} onClick={() => void apply(true)}>Yetki ver</button>
    <button disabled={!email.trim()} onClick={() => void apply(false)}>Yetkiyi kaldır</button>{note && <p role="status">{note}</p>}</details>;
}

function VersionView({ id, number, current, onRemove }: { id: string; number: number; current: boolean; onRemove(): void }) {
  const { client, guard } = useSession();
  const [data, setData] = useState<PreparedVersion | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [index, setIndex] = useState(0);
  useEffect(() => {
    let active = true;
    guard(client.preparedVersion(id, number)).then(v => { if (active) setData(v); })
      .catch(e => { if (active) setError(message(e)); });
    return () => { active = false; };
  }, [id, number, client, guard]);

  async function change(action: "pin" | "remove") {
    if (!data || (action === "remove" && !window.confirm(`v${number} kalıcı olarak temizlensin mi?`))) return;
    setBusy(true); setError("");
    try {
      if (action === "remove") {
        await guard(client.deletePreparedVersion(id, number)); onRemove();
      } else {
        const { pins } = await guard(client.pinPrepared(id, number, !data.pins.includes("manual")));
        setData({ ...data, pins });
      }
    } catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }
  const table = data?.tables[index];
  return <section>
    {error && <p role="alert">{error}</p>}
    {data && table && <>
      <p>
        <button disabled={busy} onClick={() => void change("pin")}>{data.pins.includes("manual") ? "Sabitlemeyi kaldır" : "Sürümü sabitle"}</button>{" "}
        {!current && !data.pins.length && <button disabled={busy} onClick={() => void change("remove")}>Sürümü temizle</button>}
        {data.pins.length > 0 && " · Sabitlenmiş sürüm"}
      </p>
      <label>Tablo <select value={index} onChange={e => setIndex(Number(e.target.value))}>
        {data.tables.map((t, i) => <option key={t.name} value={i}>{t.name} · {t.rows.toLocaleString("tr-TR")} satır</option>)}
      </select></label>
      <h2>{table.name}</h2>
      <p>{table.rows.toLocaleString("tr-TR")} satır · {table.columns.length} sütun</p>
      <p>{table.source ? `Kaynak · ${table.source.kind} · Bağlantı ${table.source.connection_id} · ${table.source.selection === "query" ? "Özel sorgu" : [table.source.schema_name, table.source.table].filter(Boolean).join(".")}` : "Kaynak · Belgedeki anlık görüntü"}</p>
      <h3>Floem Query adımları</h3>
      {table.steps.length ? <ol>{table.steps.map((step, i) => <li key={i}><details>
        <summary>{table.step_labels[i]}</summary><pre>{JSON.stringify(step, null, 2)}</pre>
      </details></li>)}</ol> : <p>Uygulanmış dönüşüm yok.</p>}
      <table className="items"><thead><tr><th>Sütun</th><th>Veri tipi</th></tr></thead>
        <tbody>{table.columns.map(col => <tr key={col.name}><td>{col.name}</td><td>{col.type}</td></tr>)}</tbody>
      </table>
      <TablePreview key={index} id={id} number={number} index={index} />
    </>}
  </section>;
}

function TablePreview({ id, number, index }: { id: string; number: number; index: number }) {
  const { client, guard } = useSession();
  const [preview, setPreview] = useState<Awaited<ReturnType<WebClient["previewPrepared"]>> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function load() {
    setBusy(true); setError("");
    try { setPreview(await guard(client.previewPrepared(id, number, index))); }
    catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }
  return <section>
    <p><button disabled={busy} onClick={() => void load()}>{busy ? "Yükleniyor…" : "İlk 25 satırı önizle"}</button></p>
    {error && <p role="alert">{error}</p>}
    {preview && <div style={{ overflowX: "auto" }}><table className="items">
      <thead><tr>{preview.columns.map(c => <th key={c}>{c}</th>)}</tr></thead>
      <tbody>{preview.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{v === null ? "∅" : String(v)}</td>)}</tr>)}</tbody>
    </table>{!preview.rows.length && <p>Tabloda satır yok.</p>}</div>}
  </section>;
}
