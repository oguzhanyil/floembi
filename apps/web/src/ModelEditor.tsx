import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { FloemApiError, type ModelDraft, type ModelImpact, type ModelRole, type ModelTable, type Relationship, type VisualResult, type WebModelOp } from "@floem/client";
import { modelSchema, type SchemaTable } from "@floem/designer/src/code";
import { ExpressionEditor } from "@floem/designer/src/code/ExpressionEditor";
import { MeasureAssistant, type MeasureAssistantSource, type SuggestedMeasure } from "@floem/designer/src/MeasureAssistant";
import { useAiAvailable } from "./aiAvailable";
import { Confirm, Feedback, userMessage } from "./Studio";
import { navigate, Link, useSession } from "./session";
import { ResultGrid } from "./ExploreResult";

type Save = (ops: WebModelOp[]) => void;
const errorText = (e: unknown) => e instanceof FloemApiError && e.status < 500 ? [e.message, e.detail].filter(Boolean).join("\n")
  : userMessage(e);
const options = (names: string[]) => names.map(n => <option key={n} value={n}>{n}</option>);
const value = (form: FormData, key: string) => String(form.get(key) ?? "").trim();

import { AssistantEntry } from "./AssistantEntry";
export default function ModelEditor({ id }: { id: string }) {
  const { client, guard } = useSession();
  const [draft, setDraft] = useState<ModelDraft>();
  const [comparison, setComparison] = useState<ModelDraft>();
  const [impact, setImpact] = useState<ModelImpact>();
  const [preview, setPreview] = useState<VisualResult>();
  const [tab, setTab] = useState("Alanlar");
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [discard,setDiscard]=useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    guard(client.modelDraft(id)).then(r => active && setDraft(r)).catch(e => active && setError(errorText(e)));
    return () => { active = false; };
  }, [client, guard, id]);
  async function run(fn: () => Promise<void>) {
    setError(""); setStatus(""); setBusy(true);
    try { await fn(); }
    catch(e) {
      setError(errorText(e));
      if (draft && e instanceof FloemApiError && e.code === "model_conflict") {
        try { setComparison(await guard(client.modelDraft(id, draft.revision))); }
        catch (err) { setError(errorText(err)); }
      }
    } finally { setBusy(false); }
  }
  if (!draft) return <main className="page-wrap"><p role="status">{error || "Model yükleniyor…"}</p></main>;
  const d = draft;
  const model = d.model;
  const table = model.tablolar.find(t => t.ad === selected) ?? model.tablolar[0];
  const editor = {id,revision:d.revision,schema:modelSchema(model.tablolar),busy};
  const refs = model.tablolar.flatMap(t => t.sutunlar.map(c => t.ad + "[" + c.ad + "]"));
  const measures = model.tablolar.flatMap(t => t.olculer.map(m => m.ad));
  async function refresh() {
    setDraft(await guard(client.modelDraft(id))); setComparison(undefined); setImpact(undefined); setPreview(undefined);
  }
  const save: Save = ops => void run(async () => {
    await guard(client.saveModelOps(id, d.revision, ops)); await refresh(); setStatus("Taslak kaydedildi.");
  });
  function sample(ops: WebModelOp[], measure?: string, group?: string, role?: string, upn?: string) {
    setPreview(undefined);
    void run(async () => {
      const r = await guard(client.modelPreview(id, d.revision, ops, measure, group, role, upn));
      setPreview(r.result); setStatus("Önizleme · Veri v" + r.data_version);
    });
  }
  const compare = comparison ?? (d.published_version !== d.base_version ? d : undefined);
  return <main className="page-wrap model-editor">
    <Link to={`/workspaces/${d.workspace_id}`}>Çalışma alanına dön</Link>
    <button disabled={busy} onClick={()=>setDiscard(true)}>Taslağı sil</button>
    {discard && <Confirm title="Model taslağını sil" disabled={busy} onClose={()=>setDiscard(false)} onConfirm={()=>void run(async()=>{await guard(client.discardDraft("model",id,d.revision));navigate(`/workspaces/${d.workspace_id}`);}).finally(()=>setDiscard(false))}><p>“{d.name}” taslağının düzenleme geçmişi ve yayımlanmamış değişiklikleri silinecek. Kaynak veri ve mevcut yayınlar korunur.</p></Confirm>}
    <h1>{d.name}</h1><p>Taslak r{d.revision} · {d.published_version ? "Yayında v" + d.published_version : "Henüz yayımlanmadı"} · Hazırlanmış veri v{d.data_version}</p>
    <AssistantEntry context={{wid:d.workspace_id,modelId:d.model_id??undefined,modelDraft:{id:d.id,revision:d.revision}}}/>
    {error && <Feedback error>{error.split("\n")[0]}</Feedback>}
    {error.includes("\n") && <details><summary>Doğrulama ayrıntısı</summary><pre>{error.slice(error.indexOf("\n")+1)}</pre></details>}
    {busy ? <Feedback>İşlem sürüyor…</Feedback> : status && <p role="status">{status}</p>}
    {compare && <section><h2>Sürüm farkı</h2><pre>{compare.diff || compare.published_diff || "Tanım aynı."}</pre>
      <button disabled={busy} onClick={() => void run(refresh)}>Sunucudaki taslağı yeniden yükle</button>
      {compare.published_version !== compare.base_version && <button disabled={busy} onClick={() => void run(async () => {
        await guard(client.reloadModelDraft(id, compare.revision, compare.published_version)); await refresh();
      })}>Taslağı güncel yayından başlat</button>}</section>}
    <nav className="explore-actions" aria-label="Model bölümleri">
      {["Alanlar", "İlişkiler", "FDX ölçüleri", ...(d.can_secure ? ["RLS rolleri"] : []), "Yayın"].map(t =>
        <button key={t} disabled={busy} aria-pressed={t === tab} onClick={() => {setTab(t); setPreview(undefined); setError(""); setStatus("");}}>{t}</button>)}
    </nav>
    <fieldset disabled={busy} className="model-workbench"><legend>{tab}</legend>
      {(tab === "Alanlar" || tab === "FDX ölçüleri") && <label>Tablo<select aria-label="Tablo" value={table?.ad ?? ""} onChange={e => {
        setSelected(e.target.value); setPreview(undefined);
      }}>{options(model.tablolar.map(t => t.ad))}</select></label>}
      {table && tab === "Alanlar" && <Fields key={table.ad + d.revision} table={table} save={save} />}
      {tab === "İlişkiler" && <Relations key={d.revision} fields={refs} relations={model.iliskiler} save={save} />}
      {table && tab === "FDX ölçüleri" && <Measures key={table.ad + d.revision} table={table} editor={editor} save={save} preview={sample} />}
      {tab === "RLS rolleri" && d.can_secure && <Roles key={d.revision} roles={model.roller ?? []} editor={editor}
        tables={model.tablolar.map(t => t.ad)} fields={refs} measures={measures} save={save} sample={sample} />}
      {tab === "Yayın" && <>
        <button onClick={() => void run(async () => setImpact(await guard(client.modelImpact(id, d.revision))))}>Etki analizini çalıştır</button>
        {impact && <section><h2>Yayın etkisi</h2>
          <p>Veri v{impact.data_version} · {impact.reports.length} rapor · {impact.app_items.length} App öğesi</p>
          <ul>{[...impact.reports, ...impact.app_items].map((r,i) => <li key={i}>{r.name}</li>)}</ul>
          {!!impact.pinned_reports.length && <p>Sabit sürümde kalacak raporlar · {impact.pinned_reports.map(n => "#" + n).join(", ")}</p>}
          {impact.issue && <p>{impact.issue}</p>}
          {!!impact.changed_roles.length && <p>RLS değişikliği · {impact.changed_roles.join(", ")}<br/>
            Erişimi etkilenebilecek izleyici sayısı · {impact.potential_viewers}<br/>
            Değişen rollere atanmış kullanıcılar · {impact.assigned_users.join(", ") || "Atama yok"}</p>}
          {!!impact.issues.length && <ul role="alert">{impact.issues.map(s => <li key={s}>{s}</li>)}</ul>}
          <button className="primary" disabled={!!impact.issues.length || !!impact.changed_roles.length && !d.can_secure} onClick={() => void run(async () => {
            const published = await guard(client.publishModelDraft(id, d.revision, impact.review));
            await refresh(); setStatus("Model v" + published.version + " yayımlandı.");
          })}>Modeli yayımla</button></section>}
      </>}
    </fieldset>
    {preview && <section><h2>Önizleme sonucu</h2><ResultGrid result={preview} /></section>}
  </main>;
}

function Fields({ table: t, save }: { table: ModelTable; save: Save }) {
  const [name, setName] = useState(t.sutunlar[0]?.ad ?? "");
  const c = t.sutunlar.find(x => x.ad === name);
  return <>
    <form className="draft-create" onSubmit={e => {
      e.preventDefault(); const f = new FormData(e.currentTarget);
      const ops: WebModelOp[] = [{op:"update_table", table:t.ad, gizli:f.has("hidden")}];
      if (value(f,"name") !== t.ad) ops.push({op:"rename_table",table:t.ad,new_name:value(f,"name")});
      save(ops);
    }}><label>Tablo adı<input name="name" defaultValue={t.ad} required /></label>
      <label><input type="checkbox" name="hidden" defaultChecked={t.gizli} />Tabloyu gizle</label><button>Tabloyu kaydet</button></form>
    <label>Sütun<select aria-label="Sütun" value={name} onChange={e => setName(e.target.value)}>{options(t.sutunlar.map(x => x.ad))}</select></label>
    {c && <form key={c.ad} className="draft-create" onSubmit={e => {
      e.preventDefault(); const f = new FormData(e.currentTarget);
      const ops: WebModelOp[] = [{op:"update_column", table:t.ad, column:c.ad, bicim:value(f,"format"), gizli:f.has("hidden")}];
      if (value(f,"name") !== c.ad) ops.push({op:"rename_column",table:t.ad,column:c.ad,new_name:value(f,"name")});
      save(ops);
    }}><label>Sütun adı<input required name="name" defaultValue={c.ad}/></label>
      <label>Sütun biçimi<input name="format" defaultValue={c.bicim ?? ""}/></label>
      <label><input type="checkbox" name="hidden" defaultChecked={c.gizli}/>Sütunu gizle</label>
      <button>Sütunu kaydet</button><button type="button" onClick={() => save([{op:"remove_column",table:t.ad,column:c.ad}])}>Sütunu modelden kaldır</button></form>}
    <form className="draft-create" onSubmit={e => {
      e.preventDefault(); save([{op:"mark_date_table",table:t.ad,column:value(new FormData(e.currentTarget),"date") || null}]);
    }}><label>Tarih tablosu anahtarı<select aria-label="Tarih tablosu anahtarı" name="date" defaultValue={t.tarih_tablosu?.anahtar_sutun ?? ""}><option value="">Seçilmedi</option>
      {options(t.sutunlar.filter(c => ["date","datetime"].includes(c.tip)).map(c => c.ad))}</select></label><button>Tarih ayarını kaydet</button></form>
  </>;
}

function Relations({fields, relations, save}: {fields:string[]; relations:Relationship[]; save:Save}) {
  const [index,setIndex] = useState(-1);
  const rel = relations[index];
  return <><label>Model ilişkisi<select aria-label="Model ilişkisi" value={index} onChange={e => setIndex(Number(e.target.value))}><option value={-1}>Yeni ilişki</option>
    {relations.map((r,i) => <option key={i} value={i}>{r.kimden} → {r.kime}</option>)}</select></label>
    <form key={index} className="draft-create" onSubmit={e => {
      e.preventDefault(); const f = new FormData(e.currentTarget);
      const flags = {aktif:f.has("active"), kardinalite: value(f,"card") === "1:1" ? "1:1" as const : "*:1" as const};
      save([rel ? {op:"update_relationship",kimden:rel.kimden,kime:rel.kime,yeni_kimden:value(f,"from"),yeni_kime:value(f,"to"),...flags} :
        {op:"add_relationship",kimden:value(f,"from"),kime:value(f,"to"),...flags}]);
    }}><label>Kaynak sütun<select aria-label="Kaynak sütun" name="from" defaultValue={rel?.kimden}>{options(fields)}</select></label>
      <label>Hedef sütun<select aria-label="Hedef sütun" name="to" defaultValue={rel?.kime}>{options(fields)}</select></label>
      <label>Kardinalite<select aria-label="Kardinalite" name="card" defaultValue={rel?.kardinalite ?? "*:1"}><option>*:1</option><option>1:1</option></select></label>
      <label><input type="checkbox" name="active" defaultChecked={rel?.aktif ?? true}/>Etkin ilişki</label>
      <button>İlişkiyi kaydet</button>{rel && <button type="button" onClick={() => save([{op:"delete_relationship",kimden:rel.kimden,kime:rel.kime}])}>İlişkiyi kaldır</button>}</form></>;
}

type Sample = (ops:WebModelOp[], measure?:string, group?:string, role?:string, upn?:string) => void;
interface DraftEditorContext { id:string; revision:number; schema:SchemaTable[]; busy:boolean }
function DraftExpression({editor,label,name,initial="",table,onEdit}:{editor:DraftEditorContext; label:string; name:string; initial?:string; table?:string; onEdit?(text:string):void}) {
  const {client,guard} = useSession();
  const [text,setText] = useState(initial);
  const box = useRef<HTMLDivElement>(null);
  return <div ref={box} className="draft-expression"><span>{label}</span>
    <input type="hidden" name={name} value={text}/>
    <ExpressionEditor dialect={table ? "rls" : "fdx"} label={label} table={table} schema={editor.schema}
      scope={JSON.stringify([editor.id,editor.revision,table])} height={90} value={text} onChange={v => {setText(v); onEdit?.(v);}} readOnly={editor.busy}
      validate={expr => guard(client.validateModelExpression(editor.id,editor.revision,expr,table))}
      onPreview={() => {
        const form = box.current?.closest("form");
        const button = form?.querySelector<HTMLButtonElement>('button[value="preview"]');
        if (button && !editor.busy) form?.requestSubmit(button);
      }}/>
  </div>;
}
/** Formu dolduran değerler: kayıtlı ölçü veya Floem.ai önerisi (kaydedilmemiş). */
interface MeasureDraft { name:string; expression:string; format:string; n:number }
function Measures({table:t, save, preview,editor}: {table:ModelTable; save:Save; preview:Sample; editor:DraftEditorContext}) {
  const {client} = useSession();
  const aiAvailable = useAiAvailable(client);
  const [selected,setSelected] = useState("");
  const [ai,setAi] = useState(false);
  const [draft,setDraft] = useState<MeasureDraft|null>(null);
  const current = useRef<string|undefined>(undefined);
  const m = t.olculer.find(x => x.ad === selected);
  const source = useMemo<MeasureAssistantSource>(() => ({
    status: () => client.aiStatus(), warm: () => client.aiWarm(),
    measure: (input, signal) => client.modelAiMeasure(editor.id, {...input, revision: editor.revision}, signal),
  }), [client, editor.id, editor.revision]);
  function read(): MeasureDraft {
    const form = document.getElementById("measure-form-"+t.ad) as HTMLFormElement|null;
    const f = form ? new FormData(form) : undefined;
    return {name: f ? value(f,"name") : m?.ad ?? "", expression: current.current ?? draft?.expression ?? m?.ifade ?? "",
      format: f ? value(f,"format") : m?.bicim ?? "", n: draft?.n ?? 0};
  }
  /** Floem.ai önerisini forma yazar (taslağa kaydetmez); dönen işlev formu önceki hâline getirir. */
  function suggest(s: SuggestedMeasure) {
    const before = read();
    current.current = s.expression;
    setDraft({name:s.name, expression:s.expression, format:s.format ?? before.format, n:before.n+1});
    return () => { current.current = before.expression; setDraft(d => ({...before, n:(d?.n ?? 0)+1})); };
  }
  function submit(e:FormEvent<HTMLFormElement>) {
    e.preventDefault(); const f = new FormData(e.currentTarget);
    const name = value(f,"name"), expression = value(f,"fdx"), bicim = value(f,"format");
    const ops:WebModelOp[] = [m ? {op:"update_measure",name:m.ad,new_name:name,expression,bicim} : {op:"add_measure",table:t.ad,name,expression,bicim}];
    if (((e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement)?.value === "preview") preview(ops,name);
    else save(ops);
  }
  return <><label>Ölçü<select aria-label="Ölçü" value={selected} onChange={e => {setSelected(e.target.value); setDraft(null); current.current = undefined;}}><option value="">Yeni ölçü</option>
    {options(t.olculer.map(m => m.ad))}</select></label>
    {aiAvailable && <button type="button" className="ai-measure-toggle" aria-pressed={ai} onClick={() => setAi(v => !v)}>✦ Floem.ai ile ölçü yaz</button>}
    {ai && aiAvailable && <MeasureAssistant source={source} onSuggest={suggest} onClose={() => setAi(false)}
      context={() => ({table:t.ad, name:m?.ad ?? null, expression:m ? current.current ?? m.ifade : null})}/>}
    <form id={"measure-form-"+t.ad} key={selected+"·"+(draft?.n ?? 0)} className="draft-create" onSubmit={submit}><label>Ölçü adı<input required name="name" defaultValue={draft?.name ?? m?.ad}/></label>
      <DraftExpression editor={editor} label="FDX ifadesi" name="fdx" initial={draft?.expression ?? m?.ifade} onEdit={v => {current.current = v;}}/>
      <label>Ölçü biçimi<input name="format" defaultValue={draft?.format ?? m?.bicim}/></label>
      <button value="preview">Ölçüyü doğrula ve önizle</button><button>Ölçüyü taslağa kaydet</button>
      {m && <button type="button" onClick={() => save([{op:"delete_measure", name:m.ad}])}>Ölçüyü kaldır</button>}</form></>;
}

function RoleRules({tables,role,editor}:{tables:string[]; role?:ModelRole; editor:DraftEditorContext}) {
  const [rules,setRules] = useState<Record<string,string>>(() => Object.fromEntries((role?.tablo_izinleri ?? []).map(r => [r.tablo,r.filtre])));
  const [active,setActive] = useState(role?.tablo_izinleri?.[0]?.tablo ?? tables[0]);
  return <><label>Filtre tablosu<select aria-label="Filtre tablosu" value={active} onChange={e => setActive(e.target.value)}>{options(tables)}</select></label>
    {tables.map((t,i) => t === active
      ? <DraftExpression key={t} editor={editor} table={t} label={t+" · Satır filtresi"} name={"rule"+i} initial={rules[t]}
          onEdit={v => setRules(current => ({...current,[t]:v}))} />
      : <input key={t} type="hidden" name={"rule"+i} value={rules[t] ?? ""} />)}
  </>;
}

function Roles({roles, tables, fields, measures, save, sample, editor}: {
  editor:DraftEditorContext;
  roles:ModelRole[]; tables:string[]; fields:string[]; measures:string[]; save:Save; sample:Sample;
}) {
  const [selected,setSelected] = useState("");
  const role = roles.find(x => x.ad === selected);
  return <><label>Düzenlenen rol<select aria-label="Düzenlenen rol" value={selected} onChange={e => setSelected(e.target.value)}>
    <option value="">Yeni rol</option>{options(roles.map(r => r.ad))}</select></label>
    <form key={selected} className="model-role" onSubmit={e => {
      e.preventDefault(); const f = new FormData(e.currentTarget);
      const name = value(f,"name");
      const op:WebModelOp = {op:"set_role",name:role?.ad ?? name,new_name:name,filters:tables.flatMap((table,i) =>
        value(f,"rule"+i) ? [{table,filtre:value(f,"rule"+i)}] : [])};
      if (((e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement)?.value === "preview") {
        sample([op],value(f,"measure") || undefined,value(f,"group") || undefined,name,value(f,"upn") || undefined);
      } else save([op]);
    }}>
      <label>Rol adı<input name="name" required defaultValue={role?.ad}/></label>
      <RoleRules tables={tables} role={role} editor={editor}/>
      <button>Rolü taslağa kaydet</button>
      {role && <button type="button" onClick={() => save([{op:"delete_role", name:role.ad}])}>Rolü kaldır</button>}
      <fieldset className="explore-form"><legend>Farklı görüntüle</legend>
        <label>Kullanıcı (UPN)<input name="upn" type="email"/></label>
        <label>Önizleme alanı<select aria-label="Önizleme alanı" name="group">{options(fields)}</select></label>
        <label>Önizleme ölçüsü<select aria-label="Önizleme ölçüsü" name="measure"><option value="">Ölçü kullanma</option>{options(measures)}</select></label>
        <button value="preview">Rol ile önizle</button></fieldset>
    </form></>;
}
