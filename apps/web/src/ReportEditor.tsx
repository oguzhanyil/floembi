import { FloemApiError, type DesignerAssistant, type ReportDefinition, type ReportDraft, type VisualQuery } from "@floem/client";
import { ReportDesigner } from "@floem/designer";
import { ReportViewer } from "@floem/report";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { navigate, useLive, useSession } from "./session";

import { Confirm, userMessage } from "./Studio";

function describe(error: unknown) {
  return userMessage(error);
}

function comparable(value: unknown) {
  return JSON.stringify(value, (_, item) => item && typeof item === "object" && !Array.isArray(item)
    ? Object.fromEntries(Object.keys(item).sort().map(k => [k, item[k]])) : item);
}

function Comparison({ local, remote, title }: { local: ReportDefinition; remote: ReportDefinition; title: string }) {
  const entries = (report: ReportDefinition) => {
    const items = new Map<string, unknown>();
    for (const p of report.pages) {
      const { visuals, ...page } = p;
      items.set(p.id + " / sayfa", page);
      for (const v of visuals) items.set(p.id + " / " + v.id, v);
      items.set(p.id + " / katman sırası", visuals.map(v => v.id));
    }
    const { pages, ...settings } = report;
    items.set("Sayfa sırası", pages.map(p => p.id));
    items.set("Rapor ayarları", settings);
    return items;
  };
  const a = entries(local), b = entries(remote);
  const changed = [...new Set([...a.keys(), ...b.keys()])].filter(key => comparable(a.get(key)) !== comparable(b.get(key)));
  return <details open><summary>{title} · {changed.length} fark</summary>{changed.map(key =>
    <details key={key}><summary>{key}</summary><strong>Bu oturum</strong><pre>{JSON.stringify(a.get(key) ?? null, null, 2)}</pre>
      <strong>Sunucu</strong><pre>{JSON.stringify(b.get(key) ?? null, null, 2)}</pre></details>)}</details>;
}

import type { ReportSelection } from "@floem/client";
import { AssistantEntry } from "./AssistantEntry";
import { useAiAvailable } from "./aiAvailable";

export default function ReportEditor({ id }: { id: string }) {
  const [selection,setSelection]=useState<ReportSelection>();
  const { client, guard } = useSession();
  const [draft, setDraft] = useState<ReportDraft>();
  const [remote, setRemote] = useState<ReportDraft>();
  const [preview, setPreview] = useState(false);
  const [error, setError] = useState("");
  const [discard,setDiscard]=useState(false);
  const [saving,setSaving]=useState(false);
  const [busy, setBusy] = useState(false);
  const [epoch, setEpoch] = useState(0);
  const read = useRef<(() => ReportDefinition) | null>(null);
  const pending = useRef<() => boolean>(() => false);
  const revision = useRef(0);
  const local = useRef<ReportDefinition | null>(null);
  const flush = useRef<() => Promise<void>>(async () => {});
  const install = useCallback((d: ReportDraft) => {
    revision.current = d.revision; local.current = d.definition;
    setDraft(d); setRemote(undefined); setPreview(false); setError(""); setEpoch(e => e + 1);
  }, []);
  useEffect(() => {
    let active = true;
    guard(client.reportDraft(id)).then(d => { if (active) install(d); }).catch(e => { if (active) setError(describe(e)); });
    return () => { active = false; };
  }, [client, guard, id, install]);
  const compare = useCallback(async () => {
    if (read.current) local.current = read.current();
    const latest = await guard(client.reportDraft(id));
    setRemote(latest);
    setDraft(d => d && { ...d, tables: latest.tables, dataset: latest.dataset, issues: latest.issues,
      published_version: latest.published_version });
  }, [client, guard, id]);
  const onError = useCallback((e: unknown) => {
    setError(describe(e));
    if (e instanceof FloemApiError && (e.status === 409 || e.code === "report_fields"))
      void compare().catch(err => setError(describe(err)));
  }, [compare]);
  useLive(e => {
    if ((e.type === "report" && e.report_id === draft?.report_id) || (e.type === "dataset" && e.dataset_id === draft?.dataset.id)) {
      void guard(client.reportDraft(id)).then(latest => setDraft(d => d && { ...d, tables: latest.tables,
        dataset: latest.dataset, issues: latest.issues, published_version: latest.published_version })).catch(onError);
    }
  });
  const save = useCallback(async (definition: ReportDefinition) => {
    local.current = definition;
    setSaving(true);
    const next = await guard(client.saveDraft(id, revision.current, definition)).finally(()=>setSaving(false));
    revision.current = next.revision; setError(""); setRemote(undefined);
    setDraft(d => d && { ...d, revision: next.revision, issues: next.issues, definition });
  }, [client, guard, id]);
  const registerFlush = useCallback((fn: () => Promise<void>, current: () => ReportDefinition, dirty: () => boolean) => {
    flush.current = fn; read.current = current; pending.current = dirty;
    return () => { flush.current = async () => {}; read.current = null; pending.current = () => false; };
  }, []);
  useEffect(() => {
    function leave(e: BeforeUnloadEvent) {
      if (pending.current()) { e.preventDefault(); e.returnValue = ""; }
    }
    function follow(e: MouseEvent) {
      if (!pending.current() || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      const link = e.target instanceof Element ? e.target.closest("a") : null;
      if (!link || link.origin !== location.origin || link.target || link.hasAttribute("download")) return;
      e.preventDefault(); e.stopPropagation();
      void flush.current().then(() => navigate(link.pathname + link.search + link.hash)).catch(onError);
    }
    window.addEventListener("beforeunload", leave);
    document.addEventListener("click", follow, true);
    return () => { window.removeEventListener("beforeunload", leave); document.removeEventListener("click", follow, true); };
  }, [onError]);
  const run = useCallback((q: VisualQuery) => guard(client.draftQuery(id, q)), [client, guard, id]);
  const aiAvailable = useAiAvailable(client);
  const assistant = useMemo<DesignerAssistant | undefined>(() => aiAvailable ? {
    status: () => guard(client.aiStatus()),
    warm: () => guard(client.aiWarm()),
    plan: (input, signal) => guard(client.draftAiPlan(id, input, signal)),
  } : undefined, [aiAvailable, client, guard, id]);
  async function action(fn: () => Promise<void>, saveFirst = true) {
    setBusy(true);
    try { if (saveFirst) await flush.current(); await fn(); }
    catch (e) { onError(e); }
    finally { setBusy(false); }
  }
  if (!draft) return <div className="page-wrap" role="status">{error || "Rapor taslağı yükleniyor…"}</div>;
  const dataRev = [draft.dataset.id, draft.dataset.version, draft.dataset.data_version].join(":");
  return <section className="report-editor">
    {discard && <Confirm title="Rapor taslağını sil" disabled={busy} onClose={()=>setDiscard(false)} onConfirm={()=>void action(async()=>{await guard(client.discardDraft("report",id,revision.current));navigate(`/workspaces/${draft.workspace_id}`);},true).finally(()=>setDiscard(false))}><p>“{draft.name}” taslağı ve yayımlanmamış düzenlemeler silinecek. {draft.report_id?"Yayımlanmış rapor izleyicilere açık kalır.":"Bu taslağın yayımlanmış bir raporu yok."}</p></Confirm>}
    <header className="report-bar"><strong>{draft.name}</strong><span> Taslak {draft.revision} · {draft.dataset.name} v{draft.dataset.version}</span>
      {!remote && !busy && <AssistantEntry context={{wid:draft.workspace_id,modelId:draft.dataset.id,reportId:draft.report_id??undefined,draftId:id,...selection}}
        beforeOpen={()=>flush.current()} onDraftChange={async()=>{install(await guard(client.reportDraft(id)));}}/>}
      <span className="spacer" /><button disabled={busy} onClick={() => void action(async () => navigate(`/workspaces/${draft.workspace_id}`))}>Çalışma alanına dön</button>
      <span role="status">{saving?"Kaydediliyor…":pending.current()?"Değişiklik var":"Kaydedildi"}</span>
      <button disabled={busy||saving} onClick={()=>setDiscard(true)}>Taslağı sil</button>
      <button disabled={busy} onClick={() => void action(async () => setPreview(x => !x))}>{preview ? "Düzenlemeye dön" : "Taslağı önizle"}</button>
      <button disabled={busy} onClick={() => void action(async () => { setError(""); })}>Taslağı kaydet</button>
      <button className="primary" disabled={busy || !!draft.issues.length || draft.base_version !== draft.published_version}
        onClick={() => void action(async () => { const published = await guard(client.publishDraft(id, revision.current)); navigate(`/reports/${published.report_id}`); })}>Yayımla</button>
    </header>
    {(error || draft.issues.length > 0 || remote || draft.base_version !== draft.published_version) && <div className="draft-alert" role="alert">
      {error && <p>{error}</p>}{draft.issues.map(s => <p key={s}>Eksik alan · {s}</p>)}
      <p>Temel yayın v{draft.base_version} · Güncel yayın v{draft.published_version}</p>
      <button onClick={() => void action(compare, false)}>Sürümleri karşılaştır</button>
      {remote && local.current && <><Comparison local={local.current} remote={remote.definition} title="Sunucu taslağı" />
        {remote.published && <Comparison local={local.current} remote={remote.published} title="Güncel yayın" />}
        <button disabled={busy} onClick={() => void action(async () => install(await guard(client.reportDraft(id))), false)}>Sunucu taslağını yeniden yükle</button>
        <button disabled={busy} onClick={() => void action(async () => {
          if (!local.current) return;
          await guard(client.reconcileDraft(id, remote.revision, remote.published_version, local.current));
          install(await guard(client.reportDraft(id)));
        }, false)}>Bu oturumun tasarımını karşılaştırılan sürüme uygula</button>
        {remote.published && <button disabled={busy} onClick={() => void action(async () => {
          await guard(client.resetDraft(id, remote.revision, remote.published_version)); install(await guard(client.reportDraft(id)));
        }, false)}>Taslağı güncel yayınla değiştir</button>}</>}
    </div>}
    <div className="draft-canvas" inert={busy || !!remote}>{preview ? <ReportViewer report={draft.definition} dataRev={dataRev} run={run} onSelectionChange={setSelection}/> :
      <ReportDesigner key={epoch} host={{ report: draft.definition, tables: draft.tables, dataRev, run, save, onError, registerFlush, onSelectionChange:setSelection, assistant }} />}</div>
  </section>;
}
