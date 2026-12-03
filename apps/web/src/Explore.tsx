import { FloemIcon } from "@floem/report/src/FloemIcon";
import { AssistantEntry } from "./AssistantEntry";
import { useEffect, useState } from "react";
import type { ExploreFields, FilterRef, ReportDraft, VisualQuery, VisualResult, WebClient } from "@floem/client";
import { CategoryChart, VISUAL_DEFS } from "@floem/report";
import { csv, message, ResultGrid } from "./ExploreResult";
import { Link, useSession } from "./session";
import { ExploreSql } from "./ExploreSql";

type Catalog = Awaited<ReturnType<WebClient["exploreCatalog"]>>;


export default function Explore({ wid, initial, report }: { wid: number; initial?: number; report?: number }) {
  const { client, guard } = useSession();
  const [catalog, setCatalog] = useState<Catalog>();
  const [model, setModel] = useState(0);
  const [source, setSource] = useState("");
  const [sql, setSql] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    guard(client.exploreCatalog(wid)).then(c => {
      if (!active) return;
      setCatalog(c); setModel(c.models.find(m => m.id === initial)?.id ?? c.models[0]?.id ?? 0);
      setSource(c.sql_sources[0]?.id ?? ""); setSql(!c.models.length && !!c.sql_sources.length);
    }).catch(e => active && setError(message(e)));
    return () => { active = false; };
  }, [wid, initial, guard, client]);
  return <main className="page-wrap explore"><h1><FloemIcon name="explore" size={24}/> Keşfet</h1>
    {error && <p role="alert">{error}</p>}
    {catalog && <>{!catalog.sql_sources.length && <details><summary>Uzman SQL erişimi</summary><p>Çalışma alanı yöneticisi, veri kümesinin özetindeki “Hazırlanmış veriyi sorgulama yetkisi” bölümünden hesabınıza erişim verebilir.</p></details>}{catalog.sql_sources.length > 0 && <div className="explore-actions">
      <button aria-pressed={!sql} onClick={() => setSql(false)}>Semantik keşif</button>
      <button aria-pressed={sql} onClick={() => setSql(true)}>Uzman SQL</button></div>}
      {sql ? <><label>Hazırlanmış veri kümesi<select value={source} onChange={e => setSource(e.target.value)}>
        {catalog.sql_sources.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <ExploreSql key={source} id={source} /></> : model ? <>
        <label>Anlam modeli<select value={model} onChange={e => setModel(Number(e.target.value))}>
          {catalog.models.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
        <Semantic wid={wid} key={model} model={model} report={model === initial ? report : undefined} drafts={catalog.drafts.filter(d => d.dataset_id === model)} /></> :
        <p>Bu çalışma alanında inceleyebileceğiniz bir anlam modeli yok.</p>}</>}
  </main>;
}

function Semantic({ wid, model, drafts, report }: { wid:number;model: number; drafts: Catalog["drafts"]; report?: number }) {
  const { client, guard } = useSession();
  const [fields, setFields] = useState<ExploreFields>();
  const [groups, setGroups] = useState<string[]>([]);
  const [values, setValues] = useState<string[]>([]);
  const [filterField, setFilterField] = useState("");
  const [filterText, setFilterText] = useState("");
  const [filters, setFilters] = useState<FilterRef[]>([]);
  const [kind, setKind] = useState<"table" | "column">("table");
  const [result, setResult] = useState<{ data: VisualResult; signature: string; revision: string }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    guard(client.exploreFields(model, report)).then(f => active && setFields(f)).catch(e => active && setError(message(e)));
    return () => { active = false; };
  }, [model, report, client, guard]);
  const columns = fields?.tables.flatMap(t => t.columns.map(c => ({ key: JSON.stringify({ table: t.name, column: c.name }),
    table: t.name, column: c.name, type: c.type, label: t.name + "[" + c.name + "]" }))) ?? [];
  const measures = fields?.tables.flatMap(t => t.measures.map(m => ({ key: JSON.stringify({ measure: m }), label: t.name + " · " + m }))) ?? [];
  const metricOptions = [...measures, ...columns.filter(c => ["int32", "int64", "decimal", "double"].includes(c.type)).map(c => ({
    key: JSON.stringify({ table: c.table, column: c.column, agg: "sum" }), label: "Toplam · " + c.label }))];
  const query: VisualQuery = { group: groups.map(s => JSON.parse(s)), values: values.map(s => JSON.parse(s)), filters, limit: 1000 };
  const signature = JSON.stringify(query);
  const shown = result?.signature === signature ? result : undefined;
  const column = columns.find(c => c.key === filterField);
  const numeric = column && ["int32", "int64", "double", "decimal"].includes(column.type);
  async function execute(action: "query" | "export") {
    setBusy(true); setError("");
    try {
      const data = await guard(client.exploreModel(model, query, action, report));
      setResult({ data, revision: data.revision, signature });
      if (action === "export") await csv(data, "semantik-kesif");
    } catch (e) { setResult(undefined); setError(message(e)); } finally { setBusy(false); }
  }
  return <>{error && <p role="alert">{error}</p>}{fields && <>
    <AssistantEntry context={{wid,modelId:model,reportId:report,group:query.group,values:query.values,filters}}/>
    <fieldset disabled={busy} className="explore-form"><legend>Alan seçimi</legend>
      <label>Kırılımlar<select multiple value={groups} onChange={e => setGroups([...e.target.selectedOptions].map(o => o.value))}>
        {columns.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}</select></label>
      <label>Ölçüler ve toplamlar<select multiple value={values} onChange={e => setValues([...e.target.selectedOptions].map(o => o.value))}>
        {metricOptions.map(m => <option key={m.key} value={m.key}>{m.label}</option>)}</select></label>
      <label>Filtre alanı<select value={filterField} onChange={e => { setFilterField(e.target.value); setFilterText(""); }}>
        <option value="">Alan seçin</option>{columns.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}</select></label>
      <label>Eşit olduğu değer{column?.type === "bool" ? <select value={filterText} onChange={e => setFilterText(e.target.value)}>
        <option value="">Seçin</option><option value="true">Doğru</option><option value="false">Yanlış</option></select> :
        <input type={numeric ? "number" : column?.type === "date" ? "date" : "text"} value={filterText} onChange={e => setFilterText(e.target.value)} />}</label>
      <button disabled={!column || !filterText || !!numeric && !Number.isFinite(Number(filterText))} onClick={() => {
        if (column) setFilters([...filters, { table: column.table, column: column.column, op: "eq",
          values: [numeric ? Number(filterText) : column.type === "bool" ? filterText === "true" : filterText] }]);
        setFilterText("");
      }}>Filtre ekle</button>
      {filters.map((f,i) => <button key={i} aria-label={f.column + " filtresini kaldır"} onClick={() => setFilters(filters.filter((_, n) => n !== i))}>
        {f.table}[{f.column}] = {String(f.values[0])} <FloemIcon name="close" size={16}/></button>)}
    </fieldset>
    <div className="explore-actions"><button className="primary" disabled={busy || !groups.length && !values.length} onClick={() => void execute("query")}>İncele</button>
      <label>Görünüm<select aria-label="Görünüm" value={kind} onChange={e => setKind(e.target.value === "column" ? "column" : "table")}>
        <option value="table">Tablo</option><option value="column" disabled={!groups.length || !values.length}>Sütun grafiği</option></select></label></div>
    {shown && <><p>Model v{shown.revision.split(":")[1]} · Veri v{shown.revision.split(":").at(-1)} · {shown.data.rows.length} satır{shown.data.truncated && " (sınırlandı)"}</p>
      {kind === "column" && groups.length && values.length ? <div className="explore-grid"><CategoryChart result={shown.data} def={VISUAL_DEFS.column} format={{}} hasLegend={false} /></div> : <ResultGrid result={shown.data} />}
      <button disabled={busy} onClick={() => void execute("export")}><FloemIcon name="download"/> CSV indir</button>
      {!!drafts.length && <Append model={model} query={query} kind={kind === "column" && groups.length && values.length ? "column" : "table"} drafts={drafts} />}</>}
  </>}</>;
}

function Append({ model, query, kind, drafts }: { model: number; query: VisualQuery; kind: "table" | "column"; drafts: Catalog["drafts"] }) {
  const { client, guard } = useSession();
  const [id, setId] = useState(drafts[0].id);
  const [draft, setDraft] = useState<ReportDraft>();
  const [page, setPage] = useState("");
  const [title, setTitle] = useState("Keşif sonucu");
  const [error, setError] = useState("");
  const [added, setAdded] = useState(false);
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    setDraft(undefined); setAdded(false); setError("");
    guard(client.reportDraft(id)).then(d => { if (active) { setDraft(d); setPage(d.definition.pages[0].id); } })
      .catch(e => active && setError(message(e)));
    return () => { active = false; };
  }, [id, client, guard, reload]);
  async function append() {
    if (!draft || draft.id !== id) return;
    setBusy(true); setError("");
    try {
      const r = await guard(client.appendExploreVisual(id, draft.revision, model, page, kind, title.trim(), query));
      setDraft({ ...draft, revision: r.revision }); setAdded(true);
    } catch(e) { setError(message(e)); } finally { setBusy(false); }
  }
  return <fieldset className="explore-form" disabled={busy}><legend>Rapor taslağına ekle</legend>
    <label>Rapor taslağı<select value={id} onChange={e => setId(e.target.value)}>{drafts.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
    <label>Sayfa<select value={page} onChange={e => setPage(e.target.value)}>{draft?.definition.pages.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
    <label>Görsel başlığı<input value={title} maxLength={160} onChange={e => setTitle(e.target.value)} /></label>
    <button disabled={!draft || !page || !title.trim()} onClick={() => void append()}>Görseli taslağa ekle</button>
    {added && <Link to={`/report-drafts/${id}`}>Taslağı aç</Link>}
    {error && <><p role="alert">{error}</p><button onClick={() => setReload(n => n + 1)}>Taslağın son sürümünü oku</button></>}
  </fieldset>;
}
