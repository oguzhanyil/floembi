import type { PreparedRun, PreparedRunDetail, PreparedVersion, QualityRule, QualityRuleSet, RunStatus } from "@floem/client";
import { useEffect, useId, useState } from "react";
import { useSession } from "./session";

export const statusLabel: Record<RunStatus | "no_rules", string> = {
  running: "Çalışıyor", succeeded: "Başarılı", warning: "Uyarılı", failed: "Başarısız", no_rules: "Tanımlı kural yok",
};
const kinds: Record<QualityRule["kind"], string> = {
  not_null: "Boş olamaz", unique: "Benzersiz olmalı", range: "Sayısal aralık",
  allowed: "İzin verilen değerler", min_rows: "Asgari satır sayısı",
};
const message = (error: unknown) => error instanceof Error ? error.message : "İstek tamamlanamadı.";
const date = (iso: string) => new Date(iso).toLocaleString("tr-TR");
const severity = (rule: QualityRule) => rule.severity === "critical" ? "Kritik" : "Uyarı";

function condition(rule: QualityRule) {
  if (rule.kind === "range") return `${rule.minimum ?? "−∞"} ile ${rule.maximum ?? "+∞"} arası`;
  if (rule.kind === "allowed") return rule.allowed?.join(", ");
  if (rule.kind === "min_rows") return `En az ${rule.min_rows} satır`;
  return kinds[rule.kind];
}

export function QualityPanel({ id, version, revision }: { id: string; version: number; revision: number }) {
  const { client, guard } = useSession();
  const [rules, setRules] = useState<QualityRuleSet>();
  const [tables, setTables] = useState<PreparedVersion["tables"]>([]);
  const [edit, setEdit] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    Promise.all([guard(client.qualityRules(id)), version ? guard(client.preparedVersion(id, version)) : null])
      .then(([data, schema]) => {
        if (active) { setRules(data); setTables(schema?.tables ?? []); setEdit(null); setError(""); }
      }).catch(e => { if (active) setError(message(e)); });
    return () => { active = false; };
  }, [client, guard, id, version, revision]);
  async function save(items: QualityRule[]) {
    if (!rules) return;
    setBusy(true); setError("");
    try { setRules(await guard(client.saveQualityRules(id, rules.version, items))); setEdit(null); }
    catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }
  return <>
    <section><h2>Kalite kuralları</h2>
      {error && <p role="alert">{error}</p>}
      {rules && <>
        <p>Kural sürümü v{rules.version} · {rules.rules.length} kural</p>
        <ul>{rules.rules.map((r, i) => <li key={i}><strong>{r.description}</strong> · {severity(r)} · {r.table}
          {r.column && `[${r.column}]`} · {condition(r)}{" "}
          <button disabled={busy} onClick={() => setEdit(i)}>Düzenle</button>{" "}
          <button disabled={busy} onClick={() => void save(rules.rules.filter((_, index) => index !== i))}>Kaldır</button>
        </li>)}</ul>
        {edit === null ? <button onClick={() => setEdit(rules.rules.length)}>Kural ekle</button> :
          <RuleForm key={`${rules.version}:${edit}`} initial={rules.rules[edit]} tables={tables} busy={busy}
            cancel={() => setEdit(null)} save={r => {
              const next = [...rules.rules]; next[edit] = r; void save(next);
            }} />}
      </>}
    </section>
    <RunHistory id={id} revision={revision} />
  </>;
}

function RuleForm({ initial, tables, busy, cancel, save }: { initial?: QualityRule; tables: PreparedVersion["tables"];
  busy: boolean; cancel(): void; save(r: QualityRule): void }) {
  const [kind, setKind] = useState<QualityRule["kind"]>(initial?.kind ?? "not_null");
  const [level, setLevel] = useState<QualityRule["severity"]>(initial?.severity ?? "critical");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [table, setTable] = useState(initial?.table ?? tables[0]?.name ?? "");
  const [column, setColumn] = useState(initial?.column ?? "");
  const [low, setLow] = useState(initial?.minimum ?? "");
  const [high, setHigh] = useState(initial?.maximum ?? "");
  const [allowed, setAllowed] = useState(initial?.allowed?.join("\n") ?? "");
  const [count, setCount] = useState(String(initial?.min_rows ?? 1));
  const list = useId();
  return <form className="quality-rule-form" onSubmit={e => {
    e.preventDefault();
    const rule: QualityRule = { kind, severity: level, description, table };
    if (kind !== "min_rows") rule.column = column;
    if (kind === "range") { if (low) rule.minimum = low; if (high) rule.maximum = high; }
    if (kind === "allowed") rule.allowed = allowed.split("\n");
    if (kind === "min_rows") rule.min_rows = Number(count);
    save(rule);
  }}><fieldset disabled={busy}><legend>{initial ? "Kuralı düzenle" : "Yeni kural"}</legend>
    <label>Kural türü <select value={kind} onChange={e => setKind(e.target.value as QualityRule["kind"])}>
      {Object.entries(kinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select></label>
    <label>Seviye <select value={level} onChange={e => setLevel(e.target.value as QualityRule["severity"])}>
      <option value="critical">Kritik</option><option value="warning">Uyarı</option>
    </select></label>
    <label>Açıklama <input required maxLength={200} value={description} onChange={e => setDescription(e.target.value)}/></label>
    <label>Hedef tablo <input required maxLength={200} list={list+"-tables"} value={table}
      onChange={e => {setTable(e.target.value); setColumn("");}}/></label>
    <datalist id={list+"-tables"}>{tables.map(t => <option key={t.name} value={t.name}/>)}</datalist>
    {kind !== "min_rows" && <label>Hedef sütun <input required maxLength={200} list={list+"-cols"} value={column}
      onChange={e => setColumn(e.target.value)}/></label>}
    <datalist id={list+"-cols"}>{tables.find(t => t.name === table)?.columns.map(c => <option key={c.name} value={c.name}/>)}</datalist>
    {kind === "range" && <><label>Alt sınır <input type="number" step="any" required={!high} value={low} onChange={e => setLow(e.target.value)}/></label>
      <label>Üst sınır <input type="number" step="any" required={!low} value={high} onChange={e => setHigh(e.target.value)}/></label></>}
    {kind === "allowed" && <label>İzin verilen değerler (her satıra bir değer) <textarea required value={allowed}
      onChange={e => setAllowed(e.target.value)}/></label>}
    {kind === "min_rows" && <label>En az satır <input type="number" step="1" min="0" required value={count}
      onChange={e => setCount(e.target.value)}/></label>}
    <div className="quality-rule-actions"><button type="submit">Kuralı kaydet</button>
      <button type="button" onClick={cancel}>Vazgeç</button></div>
  </fieldset></form>;
}

function RunHistory({ id, revision }: { id: string; revision: number }) {
  const { client, guard } = useSession();
  const [page, setPage] = useState<{items: PreparedRun[]; next_before: number | null}>();
  const [cursors, setCursors] = useState<number[]>([]);
  const [selected, setSelected] = useState<number>();
  const [detail, setDetail] = useState<PreparedRunDetail>();
  const [error, setError] = useState("");
  const before = cursors[cursors.length - 1];
  useEffect(() => {
    let active = true;
    setSelected(undefined); setPage(undefined); setError("");
    guard(client.preparedRuns(id, before)).then(data => { if (active) setPage(data); })
      .catch(e => { if (active) setError(message(e)); });
    return () => { active = false; };
  }, [id, client, guard, before, revision]);
  useEffect(() => {
    let active = true;
    setDetail(undefined);
    if (selected !== undefined) guard(client.preparedRun(id, selected)).then(r => { if (active) setDetail(r); })
      .catch(e => { if (active) setError(message(e)); });
    return () => { active = false; };
  }, [id, selected, client, guard]);
  return <section><h2>Çalışma geçmişi</h2>
    {error && <p role="alert">{error}</p>}
    {page && (page.items.length ? <table className="items"><thead><tr><th>Çalışma</th><th>Başlangıç</th>
      <th>Durum</th><th>Kural sürümü</th><th>Oluşan veri sürümü</th></tr></thead>
      <tbody>{page.items.map(r => <tr key={r.id}><td><button onClick={() => setSelected(r.id)}>Çalışma #{r.id}</button></td>
        <td>{date(r.started_at)}</td><td>{statusLabel[r.status]}</td><td>v{r.rule_version}</td><td>{r.data_version ?? "—"}</td></tr>)}</tbody></table> :
      <p>Kayıtlı deneme yok.</p>)}
    {cursors.length > 0 && <button onClick={() => setCursors(c => c.slice(0, -1))}>Daha yeni çalışmalar</button>}
    {page?.next_before && <button onClick={() => setCursors(c => [...c, page.next_before!])}>Daha eski çalışmalar</button>}
    {detail && detail.id === selected && <article><h3>Çalışma #{detail.id} · {statusLabel[detail.status]}</h3>
      <p>{detail.trigger === "publish" ? "İlk yayın" : "Yenileme"} · {detail.user} · Başlangıç {date(detail.started_at)}
        {detail.finished_at && ` · Bitiş ${date(detail.finished_at)}`}</p>
      {detail.error && <p role="status">{detail.error}</p>}
      <ul>{detail.tables.map(t => <li key={t.table}>{t.table} · {t.rows === null ? "Satır sayısı doğrulanamadı" : `${t.rows.toLocaleString("tr-TR")} satır`} · {t.source ?? "Anlık görüntü"}
        {t.connection_id && ` · Bağlantı ${t.connection_id}`}{t.selection === "query" ? " (özel sorgu)" : ""}{t.steps.length > 0 && ` · ${t.steps.join(" → ")}`}
        {t.python_runs?.map((run,i)=><p key={i}>Python {run.runtime.python} · PyArrow {run.runtime.pyarrow} · Kod <code title={run.sha256}>{run.sha256.slice(0,12)}</code>
          {" · "}{run.duration_ms} ms · Girdi {run.input_rows} satır · Çıktı {run.output_rows} satır{run.error && " · "+run.error}</p>)}</li>)}</ul>
      <p>Kural sürümü v{detail.rule_version} · {detail.results.length} denetim sonucu</p>
      {!detail.tables.length && <p>Doğrulanmış tablo bilgisi henüz yok.</p>}
      {detail.results.map((r, i) => <details key={i}><summary>{r.rule.description} · {severity(r.rule)} · {r.passed ? "Geçti" : "Başarısız"}</summary>
        <p>{r.rule.table}{r.rule.column && `[${r.rule.column}]`} · {condition(r.rule)}</p>
        {r.message && <p>{r.message}</p>}
        {r.violations !== null && <p>{r.rule.kind === "min_rows" ? "Eksik satır" : "İhlal eden satır"} · {r.violations.toLocaleString("tr-TR")}</p>}
        {r.samples.length > 0 && <ul>{r.samples.map(s => <li key={s.row}>Satır {s.row}{s.value !== null && ` · ${s.value}`}</li>)}</ul>}
      </details>)}
    </article>}
  </section>;
}
