import type { ModelOp } from "@floem/client";
import { useMemo, useState } from "react";
import { toUiError, useClient, type UiError } from "../api";
import { useDocument } from "../document";
import { modelSchema } from "@floem/designer/src/code";
import { ExpressionEditor } from "@floem/designer/src/code/ExpressionEditor";
import { MeasureAssistant, type MeasureAssistantSource, type SuggestedMeasure } from "@floem/designer/src/MeasureAssistant";
import { ErrorBox } from "./ErrorBox";

export type MeasureEdit = { mode: "new"; table: string } | { mode: "edit"; name: string };

const FORMATS: { value: string; label: string }[] = [
  { value: "", label: "Genel" },
  { value: "#,0", label: "Tam sayı" },
  { value: "#,0.00", label: "Ondalık" },
  { value: "₺#,0.00", label: "Para (₺)" },
  { value: "0%", label: "Yüzde" },
  { value: "0.0%", label: "Yüzde (1 basamak)" },
];

/** "Ad = ifade" metnini ayırır; ifadenin metindeki başlangıç konumunu da verir. */
function split(text: string): { name: string; expr: string; offset: number } | null {
  const i = text.indexOf("=");
  if (i < 0) return null;
  const rest = text.slice(i + 1);
  const lead = rest.length - rest.trimStart().length;
  return { name: text.slice(0, i).trim(), expr: rest.trim(), offset: i + 1 + lead };
}

/** Power BI formül çubuğu: ölçü oluşturma ve düzenleme. */
export function FormulaBar({ edit, onClose }: { edit: MeasureEdit; onClose: () => void }) {
  const client = useClient();
  const { doc, setDoc } = useDocument();
  const [error, setError] = useState<UiError | null>(null);
  const [saving, setSaving] = useState(false);

  const existing = useMemo(() => {
    if (edit.mode !== "edit" || !doc) return null;
    for (const t of doc.model.tablolar) {
      const m = t.olculer.find((x) => x.ad === edit.name);
      if (m) return { table: t.ad, m };
    }
    return null;
  }, [doc, edit]);

  const [table, setTable] = useState(edit.mode === "new" ? edit.table : existing?.table ?? "");
  const [format, setFormat] = useState(existing?.m.bicim ?? "");

  const taken = useMemo(
    () => new Set((doc?.model.tablolar ?? []).flatMap((t) => t.olculer.map((m) => m.ad.toLowerCase()))),
    [doc],
  );
  const initial = useMemo(() => {
    if (existing) return `${existing.m.ad} = ${existing.m.ifade}`;
    let i = 1;
    while (taken.has(`ölçü ${i}`)) i++;
    return `Ölçü ${i} = `;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const [text,setText] = useState(initial);
  const [aiOpen, setAiOpen] = useState(false);
  const parts = split(text);
  const ai = useMemo<MeasureAssistantSource>(() => ({
    status: () => client.aiStatus(), warm: () => client.aiWarm(), measure: (input, signal) => client.aiMeasure(input, signal),
  }), [client]);

  /** Floem.ai önerisini formül çubuğuna yazar (kaydetmez); dönen işlev önceki metni geri yükler. */
  function suggest(m: SuggestedMeasure) {
    const before = { text, format, table };
    setText(`${m.name} = ${m.expression}`);
    if (m.format !== null && m.format !== undefined) setFormat(m.format);
    if (!existing && m.table) setTable(m.table);
    return () => { setText(before.text); setFormat(before.format); setTable(before.table); };
  }

  async function commit() {
    if (saving) return;
    if (!parts || !parts.name || !parts.expr) {
      setError({ message: "Ölçüyü 'Ad = ifade' biçiminde yazın (ör. Toplam Satış = SUM(INV1[LineTotal]))" });
      return;
    }
    const op: ModelOp = existing
      ? {
          op: "update_measure", name: existing.m.ad, expression: parts.expr, bicim: format || null,
          ...(parts.name !== existing.m.ad ? { new_name: parts.name } : {}),
          ...(table && table !== existing.table ? { table } : {}),
        }
      : { op: "add_measure", table, name: parts.name, expression: parts.expr, bicim: format || null };
    setSaving(true);
    setError(null);
    try {
      setDoc(await client.applyOps([op]));
      onClose();
    } catch (e) {
      setError(toUiError(e));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!existing || !window.confirm(`[${existing.m.ad}] ölçüsü silinsin mi?`)) return;
    try {
      setDoc(await client.applyOps([{ op: "delete_measure", name: existing.m.ad }]));
      onClose();
    } catch (e) {
      setError(toUiError(e));
    }
  }

  const tables = doc?.model.tablolar ?? [];
  return (
    <div className="formula-bar">
      <div className="fb-row">
        <span className="fb-fx" title="Ölçü">fx</span>
        <button className="fb-ai" type="button" aria-pressed={aiOpen} aria-label="Floem.ai ile ölçü yaz" title="Floem.ai ile ölçü yaz"
          onClick={() => setAiOpen((v) => !v)}>✦</button>
        <div className="fb-editor"><ExpressionEditor label="FDX ölçü ifadesi" dialect="fdx" scope={JSON.stringify([doc?.id,doc?.revision,table])}
          compact autoFocus height={32} value={text} onChange={setText}
          expression={parts?.expr ?? ""} offset={parts?.offset} schema={modelSchema(tables)}
          validate={(expr,preview) => client.validateDax(expr,undefined,preview)} onSave={() => void commit()} onCancel={onClose} /></div>
        <button className="fb-ok" onClick={() => void commit()} disabled={saving || !parts?.expr || !parts.name} title="Kaydet (Enter)">
          ✓
        </button>
        <button className="fb-cancel" onClick={onClose} title="Vazgeç (Esc)">
          ✕
        </button>
      </div>
      <div className="fb-meta">
        <label>
          Ana tablo
          <select value={table} onChange={(e) => setTable(e.target.value)}>
            {tables.map((t) => (
              <option key={t.ad} value={t.ad}>
                {t.ad}
              </option>
            ))}
          </select>
        </label>
        <label>
          Biçim
          <select value={FORMATS.some((f) => f.value === format) ? format : "__custom"} onChange={(e) => e.target.value !== "__custom" && setFormat(e.target.value)}>
            {FORMATS.map((f) => (
              <option key={f.value} value={f.value}>
                {f.label}
              </option>
            ))}
            {!FORMATS.some((f) => f.value === format) && <option value="__custom">{format}</option>}
          </select>
        </label>
        <span className="fb-hint">Enter: kaydet · Shift+Enter: yeni satır · Ctrl+Enter: önizle · Ctrl+Boşluk: öneriler</span>
        <span className="spacer" />
        {existing && (
          <button className="link danger-link" onClick={() => void remove()}>
            Ölçüyü sil
          </button>
        )}
      </div>
      {aiOpen && <div className="fb-ai-row"><MeasureAssistant source={ai} onSuggest={suggest} onClose={() => setAiOpen(false)}
        context={() => ({ table, name: existing?.m.ad ?? null, expression: existing ? parts?.expr ?? null : null })} /></div>}
      {error && <ErrorBox error={error} onClose={() => setError(null)} />}
    </div>
  );
}
