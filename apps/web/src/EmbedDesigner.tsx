import type { ModelTable, ReportDefinition, VisualQuery, VisualResult } from "@floem/client";
import { ReportDesigner } from "@floem/designer";
import { useCallback, useRef, useState } from "react";

/** Demo bağlantısında tasarımcı denemesi: değişiklik yalnız bu sayfanın belleğinde tutulur, sunucuya yazılmaz. */
export default function EmbedDesigner({ report, tables, dataRev, run, onError }: {
  report: ReportDefinition; tables: ModelTable[]; dataRev: string;
  run: (q: VisualQuery, definition: ReportDefinition) => Promise<VisualResult>; onError: (e: unknown) => void;
}) {
  const [definition, setDefinition] = useState(report);
  const latest = useRef(report);
  const save = useCallback(async (next: ReportDefinition) => { latest.current = next; setDefinition(next); }, []);
  const query = useCallback((q: VisualQuery) => run(q, latest.current), [run]);
  return <div className="draft-canvas">
    <ReportDesigner host={{ report: definition, tables, dataRev, run: query, save, onError }} />
  </div>;
}
