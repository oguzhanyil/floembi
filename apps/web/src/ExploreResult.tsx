import type { VisualResult } from "@floem/client";
import { AgDataGrid, downloadTableBlob, tableExportBlob } from "@floem/report";

export const message = (e: unknown) => e instanceof Error ? e.message : "İşlem tamamlanamadı.";
export async function csv(result: VisualResult, name: string) {
  downloadTableBlob(await tableExportBlob(result, "csv"), "csv", name);
}
export function ResultGrid({ result }: { result: VisualResult }) {
  return <div className="explore-grid"><AgDataGrid result={result} format={{ exportData: false, gridExport: false }} /></div>;
}
