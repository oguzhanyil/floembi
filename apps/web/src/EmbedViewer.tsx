import { useCallback, useEffect, useMemo, useState } from "react";
import type { PagedRunner, PublishedReport, VisualQuery, VisualResult } from "@floem/client";
import { PagedViewer, ReportViewer } from "@floem/report";

type Report = Pick<PublishedReport, "id" | "name" | "version" | "definition">;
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
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [paged, setPaged] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (window.parent === window || !parentOrigin || !/^https?:\/\//.test(parentOrigin)) {
      setError("Bu raporu izin verilen ana uygulamadan açın."); return;
    }
    const channel = crypto.randomUUID();
    let used = false, active = true;
    function receive(event: MessageEvent) {
      const msg = event.data;
      if (used || event.source !== window.parent || event.origin !== parentOrigin ||
          msg?.type !== ticketKind || msg.channel !== channel || typeof msg.ticket !== "string" || !Number.isSafeInteger(msg.user_id)) return;
      used = true;
      void call<{session: string}>("/exchange", undefined, {ticket: msg.ticket, origin: parentOrigin, user_id: msg.user_id})
        .then(r => { if (active) setSession(r.session); }).catch(e => { if (active) setError(String(e.message)); });
    }
    window.addEventListener("message", receive);
    window.parent.postMessage({type: "floem.embed.ready.v1", channel}, parentOrigin);
    return () => { active = false; window.removeEventListener("message", receive); };
  }, []);
  const reload = useCallback(async () => {
    if (!session) return;
    try { const current = await call<Report>("/report", session); setError(""); setReport(current); setRevision(v => v + 1); }
    catch (e) { setReport(undefined); setError((e as Error).message); }
  }, [session]);
  useEffect(() => { void reload(); }, [reload]);
  const query = useCallback(async (q: VisualQuery) => {
    try { return await call<VisualResult>("/query", session, {query: q, version: report?.version}); }
    catch (e) { setError((e as Error).message); throw e; }
  }, [session, report?.version]);
  const runner = useMemo<PagedRunner>(() => ({
    preview: async (id, values, latest) => {
      try { return await call("/paginated?version=" + report?.version, session, {report: id, values, latest}); }
      catch (e) { setError((e as Error).message); throw e; }
    },
    word: async () => { throw new Error("Gömülü görünümde dışa aktarma kapalı."); },
  }), [session, report?.version]);
  return <main className="report-page">
    <div className="report-bar"><strong>{report?.name || "Gömülü rapor"}</strong>
      {report && <span>Yayımlanmış sürüm {report.version}</span>}
      {session && <button onClick={() => void reload()}>Yenile</button>}
      {!!report?.definition.paginated?.reports.length && <button onClick={() => setPaged(x => !x)}>{paged ? "Rapor tuvali" : "Sayfalı rapor"}</button>}
    </div>
    {error ? <p role="alert">{error}</p> : report ? <div className="report-body">
      {paged && report.definition.paginated ? <PagedViewer library={report.definition.paginated} runner={runner} allowExport={false} dataRev={revision} /> :
        <ReportViewer embedded report={report.definition} run={query} dataRev={String(revision)} />}
    </div> : <p role="status">Gömme oturumu bekleniyor…</p>}
  </main>;
}
