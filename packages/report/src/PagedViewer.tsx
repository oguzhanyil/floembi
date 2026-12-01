import { useEffect, useRef, useState } from "react";
import {
  FloemApiError,
  latestReports,
  type PagedLibrary,
  type PagedRunner,
  type PrintOutput,
  type Scalar,
} from "@floem/client";
import { tableExportBlob } from "./tableExport";
import "./pagedViewer.css";
import fontLicense from "./fonts/LICENSE.txt?raw";

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name.replace(/[\\/:*?"<>|]/g, "_");
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

export async function pagedPdf(result: PrintOutput) {
  const { default: pdf } = await import("./pdfEngine");
  const width = (result.width * 72) / 25.4,
    height = (result.height * 72) / 25.4;
  return pdf
    .createPdf({
      info: { title: result.name, creator: "Floem BI", subject: "Roboto v2.138 · Apache-2.0\n" + fontLicense },
      pageSize: { width, height },
      pageMargins: [0, 0, 0, 0],
      defaultStyle: { font: "Floem" },
      content: result.pages.map((svg, i) => ({
        svg,
        width,
        height,
        absolutePosition: { x: 0, y: 0 },
        pageBreak: i ? "before" : undefined,
      })),
    })
    .getBlob();
}

function problem(e: unknown) {
  return e instanceof FloemApiError && e.detail
    ? e.message + " · " + e.detail
    : e instanceof Error
      ? e.message
      : String(e);
}

export function PagedViewer({
  library,
  runner,
  initial,
  dataRev,
  showReportSelector = true,
  allowExport = true,
}: {
  library: PagedLibrary;
  runner: PagedRunner;
  initial?: string;
  dataRev?: number | string;
  showReportSelector?: boolean;
  allowExport?: boolean;
}) {
  const reports = latestReports(library);
  const [id, setId] = useState(initial ?? reports[0]?.id ?? "");
  const report = reports.find((r) => r.id === id) ?? reports[0];
  const defaults = (id: string) =>
    Object.fromEntries(
      (reports.find((r) => r.id === id)?.params ?? []).map((p) => [p.label, p.key ? "" : p.default ?? ""]),
    );
  const [values, setValues] = useState<Record<string, Scalar>>(() => defaults(id));
  const [applied, setApplied] = useState<Record<string, Scalar>>(() => defaults(id));
  const [page, setPage] = useState(0);
  const [result, setResult] = useState<PrintOutput>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checkingLatest, setCheckingLatest] = useState(false);
  const requestNumber = useRef(0);
  const liveRequest = useRef<{ runner: PagedRunner; report: string; applied: typeof applied } | null>(null);
  const lastSelection = useRef<{ report: string; applied: typeof applied; key: string | null } | null>(null);
  const keyParam = report?.params.find(p => p.key);
  useEffect(() => () => { ++requestNumber.current; }, []);
  useEffect(() => {
    const live = liveRequest.current;
    // A dataset notification can arrive before its live preview response.
    if (live && live.report === report?.id && live.runner === runner && live.applied === applied) return;
    liveRequest.current = null;
    setCheckingLatest(false);
    const request = ++requestNumber.current;
    setResult(undefined);
    setError("");
    setPage(0);
    if (report) {
      const last = lastSelection.current;
      const params = keyParam && last?.report === report.id && last.applied === applied
        ? { ...applied, [keyParam.label]: last.key } : applied;
      runner
        .preview(report.id, params)
        .then((r) => {
          if (requestNumber.current === request) {
            setResult(r);
            if (keyParam && r.navigation) {
              const selected = r.navigation.current ?? "";
              setValues(v => ({ ...v, [keyParam.label]: selected }));
            }
          }
        })
        .catch((e) => {
          if (requestNumber.current === request) setError(problem(e));
        });
    }
    return () => {
      if (requestNumber.current === request) ++requestNumber.current;
    };
  }, [runner, report, applied, dataRev]);

  async function goToLatest() {
    if (!report || !keyParam || liveRequest.current) return;
    const params = { ...applied };
    delete params[keyParam.label];
    const request = ++requestNumber.current;
    liveRequest.current = { runner, report: report.id, applied };
    setCheckingLatest(true);
    setError("");
    try {
      const next = await runner.preview(report.id, params, true);
      if (request !== requestNumber.current) return;
      const key = next.navigation?.current ?? null;
      lastSelection.current = { report: report.id, applied, key };
      setResult(next);
      setValues({ ...applied, [keyParam.label]: key ?? "" });
      setPage(0);
    } catch (e) {
      if (request === requestNumber.current) setError(problem(e));
    } finally {
      if (request === requestNumber.current) {
        liveRequest.current = null;
        setCheckingLatest(false);
      }
    }
  }
  async function save(ext: string) {
    if (!result || !report) return;
    setBusy(true);
    setError("");
    try {
      let blob: Blob;
      if (ext === "pdf") blob = await pagedPdf(result);
      else if (ext === "html") {
        const { pagedHtml } = await import("./pagedHtml");
        blob = pagedHtml(result);
      } else if (ext === "docx") {
        const response = await runner.word(report.id, keyParam && result.navigation
          ? { ...applied, [keyParam.label]: result.navigation.current } : applied);
        blob = new Blob([Uint8Array.from(atob(response.word), (c) => c.charCodeAt(0))], {
          type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        });
      } else {
        const [first, ...rows] = result.sheet;
        blob = await tableExportBlob(
          {
            title: result.name,
            columns: first.map((v) => ({ name: String(v ?? ""), kind: "group", type: "string" })),
            rows,
            truncated: false,
          },
          ext === "xlsx" ? "xlsx" : "csv",
        );
      }
      download(blob, result.name + "." + ext);
    } catch (e) {
      setError(problem(e));
    } finally {
      setBusy(false);
    }
  }
  async function print() {
    if (!result) return;
    setBusy(true);
    setError("");
    try {
      const { pagedHtml } = await import("./pagedHtml");
      const frame = document.createElement("iframe");
      frame.style.cssText = "position:fixed;width:1px;height:1px;border:0;bottom:0;right:0";
      frame.title = "Yazdırma belgesi";
      frame.onload = async () => {
        const win = frame.contentWindow;
        if (win) {
          await win.document.fonts.ready;
          win.addEventListener("afterprint", () => frame.remove(), { once: true });
          win.focus();
          win.print();
        }
      };
      frame.srcdoc = await pagedHtml(result).text();
      document.body.appendChild(frame);
    } catch (e) {
      setError(problem(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="paged-view" aria-label="Sayfalı rapor önizlemesi">
      <div className="paged-controls">
        {showReportSelector && <label>
          Rapor
          <select
            value={report?.id}
            onChange={(e) => {
              const next = defaults(e.target.value);
              setId(e.target.value);
              setValues(next);
              setApplied(next);
            }}
          >
            {reports.map((r) => (
              <option key={r.id} value={r.id}>
                {r.category ? r.category + " / " : ""}
                {r.name}
              </option>
            ))}
          </select>
        </label>}
        {report?.params.map((p, i) => (
          <label key={p.label}>
            {p.label}
            <input
              aria-label={p.label}
              type={p.kind === "date" ? "date" : p.kind === "number" ? "number" : "text"}
              list={p.kind === "choice" ? "paged-options-" + i : undefined}
              value={String(values[p.label] ?? "")}
              disabled={checkingLatest}
              onChange={(e) => setValues({ ...values, [p.label]: e.target.value })}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  setApplied({ ...values });
                }
              }}
            />
            {p.kind === "choice" && (
              <datalist id={"paged-options-" + i}>
                {result?.options[p.label]?.map((v) => (
                  <option key={v} value={v} />
                ))}
              </datalist>
            )}
          </label>
        ))}
        {Boolean(report?.params.length) && <button disabled={checkingLatest} onClick={() => setApplied({ ...values })}>Uygula</button>}
        {keyParam && <div className="record-arrows" role="group" aria-label="Belge gezinmesi">
          {([["first", "İlk belge", "|←"], ["previous", "Önceki belge", "←"],
             ["next", "Sonraki belge", "→"], ["last", "Son belge", "→|"]] as const).map(([action, label, icon]) => {
            const target = result?.navigation?.[action];
            return <button key={action} title={label} aria-label={label}
              disabled={busy || checkingLatest || (action !== "last" && (target == null || target === result?.navigation?.current))}
              onClick={() => { if (action === "last") { void goToLatest(); } else if (target != null) {
                const next = { ...applied, [keyParam.label]: target };
                setValues(next); setApplied(next);
              } }}>{icon}</button>;
          })}
          {checkingLatest && <span role="status">Son belge kontrol ediliyor…</span>}
          {result?.navigation?.total != null && <span className="record-position" role="status">
            Kayıt {result.count && result.navigation.position != null ? result.navigation.position.toLocaleString("tr-TR") : result.navigation.total ? "—" : "0"} / {result.navigation.total.toLocaleString("tr-TR")}
          </span>}
          {!checkingLatest && result?.latestFromSnapshot && <small role="status">Kayıtlı veriden</small>}
        </div>}
        {result && (
          <>
            <button aria-label="Önceki sayfa" disabled={!page} onClick={() => setPage(page - 1)}>
              ‹
            </button>
            <span>
              Sayfa {page + 1} / {result.pages.length}{!keyParam && ` · ${result.count.toLocaleString("tr-TR")} kayıt`}
            </span>
            <button
              aria-label="Sonraki sayfa"
              disabled={page + 1 >= result.pages.length}
              onClick={() => setPage(page + 1)}
            >
              ›
            </button>
            {allowExport && <button disabled={busy || checkingLatest} onClick={() => void print()}>
              Yazdır
            </button>}
            {allowExport && ["pdf", "xlsx", "docx", "csv", "html"].map((ext, i) => (
              <button
                key={ext}
                disabled={busy || checkingLatest || (!result.sheet.length && (ext === "csv" || ext === "xlsx"))}
                onClick={() => void save(ext)}
              >
                {["PDF", "Excel", "Word", "CSV", "HTML"][i]}
              </button>
            ))}
          </>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {result ? (
        <div
          className="paged-paper"
          style={{ maxWidth: result.width + "mm" }}
          role="img"
          aria-label={`Sayfa ${page + 1}`}
          dangerouslySetInnerHTML={{ __html: result.pages[page] }}
        />
      ) : (
        !error && <p role="status">Sayfalar hazırlanıyor…</p>
      )}
    </section>
  );
}
