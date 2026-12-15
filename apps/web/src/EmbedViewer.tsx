import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ModelTable, PagedRunner, PublishedReport, ReportDefinition, VisualQuery, VisualResult } from "@floem/client";
import { PagedViewer, ReportViewer } from "@floem/report";

// Tasarımcı yalnız demo bağlantısında "Düzenle" seçilince yüklenir.
const EmbedDesigner = lazy(() => import("./EmbedDesigner"));

type Report = Pick<PublishedReport, "id" | "name" | "version" | "definition"> & { design?: boolean };
const base = "/api" + location.pathname;
const parentOrigin = new URLSearchParams(location.search).get("parent_origin");
const ticketKind = "floem.embed.ticket.v1";

async function call<T>(path: string, token?: string, body?: unknown): Promise<T> {
  const response = await fetch(base + path, {
    method: body === undefined ? "GET" : "POST", credentials: "omit", cache: "no-store", redirect: "error",
    headers: {"Content-Type": "application/json", ...(token ? {Authorization: "Bearer " + token} : {})},
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error?.message || "Rapor isteği reddedildi.");
  return result;
}

export default function EmbedViewer() {
  const [session, setSession] = useState("");
  // Yenilenen oturum görünümü yeniden yüklemeden sonraki isteklerde kullanılır.
  const current = useRef("");
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [paged, setPaged] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (window.parent === window || !parentOrigin || !/^https?:\/\//.test(parentOrigin)) {
      setError("Bu raporu izin verilen ana uygulamadan açın."); return;
    }
    let channel = "", used = true, active = true, timer = 0;
    // Oturum bitmeden ana uygulamadan yeni bilet istenir; yanıt gelmezse oturum süresinde kapanır.
    function ask() {
      channel = crypto.randomUUID(); used = false;
      window.parent.postMessage({type: "floem.embed.ready.v1", channel}, parentOrigin!);
    }
    function receive(event: MessageEvent) {
      const msg = event.data;
      if (used || event.source !== window.parent || event.origin !== parentOrigin ||
          msg?.type !== ticketKind || msg.channel !== channel || typeof msg.ticket !== "string" || !Number.isSafeInteger(msg.user_id)) return;
      used = true;
      void call<{session: string; expires_in: number}>("/exchange", undefined, {ticket: msg.ticket, origin: parentOrigin, user_id: msg.user_id})
        .then(r => {
          if (!active) return;
          current.current = r.session; setSession(s => s || r.session);
          timer = window.setTimeout(ask, Math.max(30, r.expires_in - 60) * 1000);
        }).catch(e => { if (active) setError(String(e.message)); });
    }
    window.addEventListener("message", receive);
    ask();
    return () => { active = false; window.clearTimeout(timer); window.removeEventListener("message", receive); };
  }, []);
  const reload = useCallback(async () => {
    if (!session) return;
    try { const latest = await call<Report>("/report", current.current); setError(""); setReport(latest); setRevision(v => v + 1); }
    catch (e) { setReport(undefined); setError((e as Error).message); }
  }, [session]);
  useEffect(() => { void reload(); }, [reload]);
  const query = useCallback(async (q: VisualQuery) => {
    try { return await call<VisualResult>("/query", current.current, {query: q, version: report?.version}); }
    catch (e) { setError((e as Error).message); throw e; }
  }, [report?.version]);
  const runner = useMemo<PagedRunner>(() => ({
    preview: async (id, values, latest) => {
      try { return await call("/paginated?version=" + report?.version, current.current, {report: id, values, latest}); }
      catch (e) { setError((e as Error).message); throw e; }
    },
    word: async () => { throw new Error("Gömülü görünümde dışa aktarma kapalı."); },
  }), [report?.version]);
  const [design, setDesign] = useState<ModelTable[]>();
  const [designError, setDesignError] = useState("");
  const startDesign = useCallback(async () => {
    try { setDesignError(""); setDesign((await call<{tables: ModelTable[]}>("/design", current.current)).tables); }
    catch (e) { setError((e as Error).message); }
  }, []);
  const designQuery = useCallback((q: VisualQuery, definition: ReportDefinition) =>
    call<VisualResult>("/design/query", current.current, {query: q, definition}), []);
  const designFailed = useCallback((e: unknown) => setDesignError(e instanceof Error ? e.message : String(e)), []);
  if (design && report) return <main className="report-page">
    <div className="report-bar"><strong>{report.name}</strong>
      <span>Deneme modu · Değişiklikler kaydedilmez</span>
      <button onClick={() => setDesign(undefined)}>Düzenlemeyi kapat</button>
    </div>
    <section className="report-editor">
      {designError && <div className="draft-alert" role="alert"><p>{designError}</p></div>}
      <Suspense fallback={<p role="status">Tasarımcı yükleniyor…</p>}>
        <EmbedDesigner report={report.definition} tables={design} dataRev={String(revision)} run={designQuery} onError={designFailed} />
      </Suspense>
    </section>
  </main>;
  return <main className="report-page">
    <div className="report-bar"><strong>{report?.name || "Gömülü rapor"}</strong>
      {report && <span>Yayımlanmış sürüm {report.version}</span>}
      {session && <button onClick={() => void reload()}>Yenile</button>}
      {!!report?.definition.paginated?.reports.length && <button onClick={() => setPaged(x => !x)}>{paged ? "Rapor tuvali" : "Sayfalı rapor"}</button>}
      {report?.design && <button onClick={() => void startDesign()}>Düzenle</button>}
    </div>
    {error ? <p role="alert">{error}</p> : report ? <div className="report-body">
      {paged && report.definition.paginated ? <PagedViewer library={report.definition.paginated} runner={runner} allowExport={false} dataRev={revision} /> :
        <ReportViewer embedded report={report.definition} run={query} dataRev={String(revision)} />}
    </div> : <p role="status">Gömme oturumu bekleniyor…</p>}
  </main>;
}
