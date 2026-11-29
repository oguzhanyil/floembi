import type { QueryResult } from "@floem/client";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useEffect, useRef, useState } from "react";

const nf = new Intl.NumberFormat("tr-TR");

function cell(v: unknown) {
  if (v === null || v === undefined) return <span className="null">null</span>;
  if (typeof v === "number") return <span className="num">{nf.format(v)}</span>;
  if (typeof v === "boolean") return v ? "true" : "false";
  return String(v);
}

const ROW_HEIGHT = 26;

export function ResultGrid({ result }: { result: QueryResult }) {
  const viewport = useRef<HTMLDivElement>(null);
  const virtual = result.rows.length > 200;
  const rows = useVirtualizer({
    count: result.rows.length,
    getScrollElement: () => viewport.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 8,
    enabled: virtual,
  });
  const visible = rows.getVirtualItems();
  const start = virtual ? (visible[0]?.index ?? 0) : 0;
  const end = virtual ? (visible.at(-1)?.index ?? -1) + 1 : result.rows.length;
  const [copyStatus, setCopyStatus] = useState("");
  useEffect(() => {
    viewport.current?.scrollTo(0, 0);
    setCopyStatus("");
  }, [result]);

  async function copyPreview() {
    const field = (value: unknown) => {
      const text = value == null ? "" : String(value);
      return /[\t\r\n"]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text;
    };
    try {
      const headers = result.columns.map(c => c.name);
      await navigator.clipboard.writeText([headers, ...result.rows].map(row => row.map(field).join("\t")).join("\r\n"));
      setCopyStatus("Önizleme panoya kopyalandı.");
    } catch {
      setCopyStatus("Panoya kopyalanamadı.");
    }
  }

  const spacer = (height: number) => height > 0 && <tr aria-hidden="true">
    <td colSpan={result.columns.length + 1} style={{ height, border: 0, padding: 0 }} />
  </tr>;

  return (
    <>
    {virtual && <div className="result-copy">
      <button type="button" onClick={copyPreview}>Önizlemenin tamamını kopyala</button>
      <span role="status">{copyStatus}</span>
    </div>}
    <div className="grid-wrap" ref={viewport}>
      <table className="grid" aria-rowcount={result.rows.length + 1}>
        <thead>
          <tr>
            <th className="rownum">#</th>
            {result.columns.map((c, i) => (
              <th key={i} title={c.type}>
                {c.name}
                <span className="coltype">{c.type}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {spacer(start * ROW_HEIGHT)}
          {result.rows.slice(start, end).map((row, r) => (
            <tr key={start + r} aria-rowindex={start + r + 2} style={virtual ? { height: ROW_HEIGHT } : undefined}>
              <td className="rownum">{start + r + 1}</td>
              {row.map((v, c) => (
                <td key={c}>{cell(v)}</td>
              ))}
            </tr>
          ))}
          {spacer((result.rows.length - end) * ROW_HEIGHT)}
        </tbody>
      </table>
    </div>
    </>
  );
}

export function resultSummary(r: QueryResult) {
  const rows = `${nf.format(r.row_count)} satır`;
  const time = `${nf.format(r.elapsed_ms)} ms`;
  return r.truncated ? `${rows} (sınıra ulaşıldı, tamamı gösterilmiyor) · ${time}` : `${rows} · ${time}`;
}
