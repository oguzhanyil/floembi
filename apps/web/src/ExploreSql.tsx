import { useEffect, useRef, useState } from "react";
import type { ExploreRun, ExploreSaved, ExploreSqlVersion, VisualResult } from "@floem/client";
import { FloemApiError } from "@floem/client";
import { CodeEditor, messageDiagnostics } from "@floem/designer/src/code";
import { useSession } from "./session";
import { csv, message, ResultGrid } from "./ExploreResult";

const statuses: Record<string, string> = { succeeded: "Tamamlandı", running: "Çalışıyor", failed: "Hata",
  cancelling: "İptal ediliyor", cancelled: "İptal edildi", timed_out: "Süre doldu" };

export function ExploreSql({ id }: { id: string }) {
  const { client, guard } = useSession();
  const [version, setVersion] = useState<number>();
  const [loaded, setDetail] = useState<ExploreSqlVersion>();
  const detail = version == null || loaded?.version === version ? loaded : undefined;
  const [versions, setVersions] = useState<number[]>([]);
  const [sql, setSql] = useState("");
  const [name, setName] = useState("");
  const [saved, setSaved] = useState<ExploreSaved[]>([]);
  const [history, setHistory] = useState<ExploreRun[]>([]);
  const [result, setResult] = useState<{ data: VisualResult; version: number }>();
  const [error, setError] = useState("");
  const [job, setJob] = useState("");
  const current = useRef("");
  useEffect(() => {
    let active = true;
    setDetail(undefined); setResult(undefined); setError("");
    guard(client.exploreSqlVersion(id, version)).then(d => {
      if (!active) return;
      setDetail(d); setVersions(d.versions);
      if (d.tables.length) setSql(s => s || 'SELECT * FROM "' + d.tables[0].name.replaceAll('"', '""') + '"');
    }).catch(e => active && setError(message(e)));
    return () => { active = false; };
  }, [id, version, client, guard]);
  useEffect(() => {
    let active = true;
    Promise.all([guard(client.savedExploreSql(id)), guard(client.exploreSqlHistory(id))]).then(([s,h]) => {
      if (active) { setSaved(s); setHistory(h); }
    }).catch(e => active && setError(message(e)));
    return () => { active = false; };
  }, [client, guard, id]);
  function failed(e:unknown) {
    if (e instanceof FloemApiError && [401,403,404].includes(e.status)) {
      setDetail(undefined); setVersions([]); setHistory([]); setSaved([]); setResult(undefined);
    }
    setError(message(e));
  }
  async function execute(action: "query" | "preview" | "export") {
    if (!detail || current.current) return;
    // Müşteri ağında HTTP ile açılan portalda randomUUID bulunmayabilir.
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
    const request = Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
    current.current = request; setJob(request); setError(""); setResult(undefined);
    try {
      const r = await guard(client.exploreSql(id, detail.version, sql, request, action));
      const data: VisualResult = { columns: r.columns.map(name => ({ name, type: "string", kind: "group" })), rows: r.rows,
        truncated: r.truncated, total: null };
      setResult({data, version: r.version});
      if (action === "export") await csv(data, "hazirlanmis-veri-v" + r.version);
    } catch(e) { failed(e); }
    finally {
      current.current = ""; setJob("");
      guard(client.exploreSqlHistory(id)).then(setHistory).catch(e => setError(message(e)));
    }
  }
  async function stop(request: string) {
    try {
      await guard(client.stopExploreSql(id, request));
      setHistory(await guard(client.exploreSqlHistory(id)));
    } catch (e) { failed(e); }
  }
  async function store() {
    if (!detail) return;
    setError("");
    try {
      await guard(client.saveExploreSql(id, detail.version, name.trim(), sql)); setSaved(await guard(client.savedExploreSql(id))); setName("");
    } catch(e) { failed(e); }
  }
  return <section>{error && <p role="alert">{error}</p>}
    <fieldset className="explore-form" disabled={!!job}><legend>Hazırlanmış sürüm üzerinde SQL</legend>
      <label>Veri sürümü<select value={version ?? detail?.version ?? ""} onChange={e => setVersion(Number(e.target.value))}>
        {versions.map(v => <option key={v} value={v}>v{v}</option>)}</select></label>
      {detail && <details><summary>Tablolar ve sütunlar</summary>{detail.tables.map(t => <p key={t.name}><strong>{t.name}</strong> · {t.columns.join(", ")}</p>)}</details>}
      {!!saved.length && <label>Kayıtlı sorgular<select value="" onChange={e => {
        const s = saved.find(x => x.id === e.target.value);
        if (s) { setVersion(s.version); setSql(s.sql); setResult(undefined); }
      }}><option value="">Sorgu seçin</option>{saved.map(s => <option key={s.id} value={s.id}>{s.name} · v{s.version}</option>)}</select></label>}
      <div className="explore-code">Salt okunur SQL
        {detail && <CodeEditor dialect="expert" label="Salt okunur SQL" scope={id+":"+detail.version} schema={detail.tables} value={sql}
          readOnly={!!job} diagnostics={messageDiagnostics(error)} onChange={v => {setSql(v);setResult(undefined);setError("");}}
          onPreview={() => void execute("preview")} />}
      </div>
      <button disabled={!detail || !sql.trim()} onClick={() => void execute("preview")}>İlk 50 satırı önizle</button>
      <button className="primary" disabled={!detail || !sql.trim()} onClick={() => void execute("query")}>Sorguyu çalıştır</button>
      <button disabled={!detail || !sql.trim()} onClick={() => void execute("export")}>SQL sonucunu CSV indir</button>
      <label>Sorgu adı<input maxLength={120} value={name} onChange={e => setName(e.target.value)} /></label>
      <button disabled={!detail || !name.trim() || !sql.trim()} onClick={() => void store()}>Sorguyu kaydet</button>
    </fieldset>
    {job && <button onClick={() => void stop(job)}>Sorguyu iptal et</button>}
    {result && <><p>Veri v{result.version} · {result.data.rows.length} satır{result.data.truncated && " (sınırlandı)"}</p><ResultGrid result={result.data} /></>}
    {!!history.length && <section><h2>Sorgu geçmişim</h2>
      <button onClick={() => void guard(client.exploreSqlHistory(id)).then(setHistory).catch(e => setError(message(e)))}>Geçmişi yenile</button>
      <table className="items"><thead><tr><th>Başlangıç</th><th>Veri sürümü</th><th>Durum</th><th>Satır</th></tr></thead>
      <tbody>{history.map(r => <tr key={r.id}><td>{new Date(r.started_at).toLocaleString("tr-TR")}</td><td>v{r.version}</td>
        <td>{statuses[r.status] ?? r.status} {r.message}
          {r.status === "running" && r.id !== job && <button onClick={() => void stop(r.id)}>İptal et</button>}</td><td>{r.rows}</td></tr>)}</tbody></table></section>}
  </section>;
}
