import type { DataViewRequest, DataViewRows } from "@floem/client";
import { useEffect, useState } from "react";
import { toUiError, useClient, type UiError } from "../api";
import { useDocument } from "../document";
import { ErrorBox } from "./ErrorBox";

const PAGE_SIZE = 100;
const numberFormat = new Intl.NumberFormat("tr-TR");

interface DataViewProps {
  onRefreshTable(table: string): void;
  onTransformTable(table: string): void;
  onNewMeasure(table: string): void;
}

export function DataView({ onRefreshTable, onTransformTable, onNewMeasure }: DataViewProps) {
  const client = useClient();
  const { doc } = useDocument();
  const tables = doc?.model.tablolar ?? [];
  const [selection, setSelection] = useState("");
  const selected = tables.find((t) => t.ad === selection) ?? tables[0];
  const table = selected?.ad ?? "";
  const [offset, setOffset] = useState(0);
  const [sort, setSort] = useState<DataViewRequest["sort"]>(null);
  const [data, setData] = useState<DataViewRows | null>(null);
  const [error, setError] = useState<UiError | null>(null);
  const revision = doc?.revision;

  useEffect(() => {
    if (!table) return;
    let active = true;
    setData(null);
    setError(null);
    client.tableRows(table, { offset, limit: PAGE_SIZE, sort }).then((result) => {
      if (!active) return;
      if (offset && offset >= result.total) {
        setOffset(0);
      } else {
        setData(result);
      }
    }).catch((e) => {
      if (active) setError(toUiError(e));
    });
    return () => { active = false; };
  }, [client, table, offset, sort, revision]);

  return (
    <section className="data-view" aria-label="Tablo görünümü">
      <div className="data-view-toolbar">
        <label>
          Tablo{" "}
          <select value={table} onChange={(e) => {
            setSelection(e.target.value);
            setOffset(0);
            setSort(null);
          }}>
            {tables.map((t) => <option key={t.ad}>{t.ad}</option>)}
          </select>
        </label>
        <button type="button" onClick={() => onRefreshTable(table)} disabled={!selected?.sorgu}>Tabloyu yenile</button>
        <button type="button" onClick={() => onTransformTable(table)}>Veriyi dönüştür</button>
        <button type="button" onClick={() => onNewMeasure(table)}>Yeni ölçü</button>
      </div>
      {error && <ErrorBox error={error} />}
      {!data && !error && <p className="muted pad">Tablo yükleniyor…</p>}
      {data && (
        <>
          <div className="grid-wrap">
            <table className="grid">
              <thead>
                <tr>
                  <th className="rownum">#</th>
                  {data.columns.map((column) => (
                    <th key={column.name} aria-sort={sort?.column === column.name ? (sort.desc ? "descending" : "ascending") : "none"}>
                      <button type="button" className="link" title={column.warning ?? undefined} onClick={() => {
                        setSort({ column: column.name, desc: sort?.column === column.name && !sort.desc });
                        setOffset(0);
                      }}>
                        {column.name}
                      </button>
                      <span className="coltype">{column.type}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row, index) => (
                  <tr className="dv-row" key={data.offset + index}>
                    <td className="rownum">{numberFormat.format(data.offset + index + 1)}</td>
                    {row.map((value, i) => <td key={i}>{value == null ? "" : String(value)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <footer className="data-view-toolbar">
            <span className="dv-status" role="status">{numberFormat.format(data.total)} satır</span>
            <button type="button" disabled={data.offset === 0} onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}>Önceki</button>
            <button type="button" disabled={data.offset + PAGE_SIZE >= data.total} onClick={() => setOffset((value) => value + PAGE_SIZE)}>Sonraki</button>
          </footer>
        </>
      )}
    </section>
  );
}
