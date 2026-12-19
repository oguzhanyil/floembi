import type { AiPlanInput, AiPlanResult, AiVisualOption, DesignerAssistant, ReportPage } from "@floem/client";
import { useEffect, useRef, useState } from "react";
import { AiStateBadge, describeError, useAiStatus, useElapsed } from "./aiShared";
import "./assistantPane.css";

type Mode = AiPlanInput["mode"];

const EXAMPLES = [
  "Aylık net satış trendi ve toplam net satış kartı olan bir sayfa oluştur, yıl dilimleyicisi olsun.",
  "Seçili grafiği çizgi grafiğe çevir.",
  "Müşteri tablosuna brüt kâr marjı ekle.",
];
const SUGGEST_TEXT = "Bu görsel için daha uygun tür ve alan öner.";
const MODES: [Mode, string][] = [["auto", "Otomatik"], ["new", "Yeni sayfa"], ["edit", "Düzenle"], ["suggest", "Görsel öner"]];

/**
 * Floem.ai paneli: doğal dilden sayfa önerisi, açık sayfayı düzenleme ve seçili görsel için tür ve alan
 * seçenekleri. Öneri önce listelenir; Uygula tasarım geçmişine tek adım olarak girer ve Geri al (Ctrl+Z) ile
 * kaldırılır. Model sayı üretmez; görseller açık modelin alanlarını kullanır.
 */
export function AssistantPane({ id, assistant, page, pageIds, ids, selectedId, onApply, onUndo, onClose }: {
  id?: string; assistant: DesignerAssistant; page: ReportPage; pageIds: string[]; ids: string[]; selectedId: string | null;
  onApply: (result: AiPlanResult) => void; onUndo: () => void; onClose: () => void;
}) {
  const [status, setStatus] = useAiStatus(assistant);
  const [text, setText] = useState("");
  const [mode, setMode] = useState<Mode>("auto");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<{ value: AiPlanResult; page: string } | null>(null);
  const [applied, setApplied] = useState<string | null>(null);
  const elapsed = useElapsed(busy);
  const controller = useRef<AbortController | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { input.current?.focus(); return () => controller.current?.abort(); }, []);

  const suggest = mode === "suggest";
  const request = text.trim() || (suggest ? SUGGEST_TEXT : "");

  async function ask() {
    if (!request || busy || (suggest && !selectedId)) return;
    const c = new AbortController();
    controller.current = c;
    setBusy(true); setError(""); setResult(null); setApplied(null);
    try {
      const value = await assistant.plan({ text: request, mode, page, page_ids: pageIds, ids, selected: selectedId }, c.signal);
      if (!c.signal.aborted) setResult({ value, page: JSON.stringify(page) });
    } catch (e) {
      if (!c.signal.aborted) setError(describeError(e));
    } finally {
      if (controller.current === c) { controller.current = null; setBusy(false); }
      void assistant.status().then(setStatus).catch(() => {});
    }
  }

  function apply(option?: AiVisualOption) {
    const value = result?.value;
    if (!value) return;
    const next: AiPlanResult = option
      ? { ...value, kind: "edit", page: option.page, insert: "update", message: option.reason ? `${option.label}: ${option.reason}` : option.label }
      : value;
    if (!next.page) return;
    if (next.insert !== "append" && JSON.stringify(page) !== result.page) {
      setError("Sayfa öneriden sonra değişti. Güncel sayfa için isteği yeniden çalıştırın.");
      return;
    }
    onApply(next);
    setApplied(next.message);
    setResult(null);
  }

  const unavailable = status?.state === "unconfigured";
  const r = result?.value;
  return <aside id={id} className="ai-pane" aria-label="Floem.ai">
    <header>
      <strong>Floem.ai</strong>
      <AiStateBadge status={status} />
      <button type="button" className="ai-close" aria-label="Floem.ai panelini kapat" onClick={onClose}>✕</button>
    </header>
    {unavailable ? <p className="ai-note">{status?.message}</p> : <>
      {status?.state === "failed" && <p className="ai-alert" role="alert">{status.message}</p>}
      <form onSubmit={(e) => { e.preventDefault(); void ask(); }}>
        <div className="ai-modes" role="radiogroup" aria-label="Öneri türü">
          {MODES.map(([key, label]) =>
            <button key={key} type="button" role="radio" aria-checked={mode === key} disabled={busy}
              onClick={() => setMode(key)}>{label}</button>)}
        </div>
        <textarea ref={input} value={text} maxLength={1200} rows={suggest ? 2 : 4} disabled={busy} aria-label="Floem.ai isteği"
          placeholder={suggest ? "İsteğe bağlı. Örneğin: Bunu ülkelere göre karşılaştır."
            : "Örneğin: Müşteri türüne göre net satış grafiği ve yıl dilimleyicisi olan bir sayfa oluştur."}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void ask(); } }} />
        {!text && !r && !busy && !suggest && <div className="ai-examples">{EXAMPLES.map((x) =>
          <button key={x} type="button" onClick={() => { setText(x); input.current?.focus(); }}>{x}</button>)}</div>}
        {suggest && !selectedId && <p className="ai-note">Öneri için tuvalde veri gösteren bir görsel seçin.</p>}
        <div className="ai-actions">
          {busy ? <>
            <span role="status">Öneri hazırlanıyor… {elapsed} sn</span>
            <button type="button" onClick={() => { controller.current?.abort(); controller.current = null; setBusy(false); }}>İptal</button>
          </> : <button type="submit" className="primary" disabled={!request || (suggest && !selectedId)}>
            {suggest ? "Seçenekleri getir" : "Öneri hazırla"}</button>}
          {selectedId && !busy && <small>Seçili görsel: {selectedId}</small>}
        </div>
      </form>
      {error && <p className="ai-alert" role="alert">{error}</p>}
      {r && <section className="ai-result" aria-live="polite">
        <p className={r.kind === "question" ? "ai-question" : undefined}>{r.message}</p>
        {r.warnings.map((w) => <p key={w} className="ai-warning">{w}</p>)}
        {!!r.changes?.length && <ol>{r.changes.map((c, i) => <li key={i}>{c}</li>)}</ol>}
        {r.kind === "suggest" && <ol className="ai-options">{(r.options ?? []).map((o, i) => <li key={i}>
          <div><strong>{o.label}</strong>{o.reason && <span> · {o.reason}</span>}</div>
          <small>{o.changes.join(" · ")}</small>
          <div className="ai-actions"><button type="button" className={i === 0 ? "primary" : undefined}
            aria-label={`${o.label} seçeneğini uygula`} onClick={() => apply(o)}>Uygula</button></div>
        </li>)}</ol>}
        {(r.kind === "page" || r.kind === "edit") && r.page && <div className="ai-actions">
          <button type="button" className="primary" onClick={() => apply()}>{r.insert === "append" ? "Sayfayı ekle" : "Uygula"}</button>
          <button type="button" onClick={() => setResult(null)}>Vazgeç</button>
        </div>}
        {r.kind === "suggest" && <div className="ai-actions"><button type="button" onClick={() => setResult(null)}>Vazgeç</button></div>}
        <small>{r.model}{r.timing ? ` · ${r.timing.seconds} sn` : ""}</small>
      </section>}
      {applied && <section className="ai-result" role="status">
        <p>Uygulandı. {applied}</p>
        <div className="ai-actions"><button type="button" onClick={() => { onUndo(); setApplied(null); }}>Geri al</button>
          <small>veya Ctrl+Z</small></div>
      </section>}
      <p className="ai-note">Öneriler bu bilgisayardaki/sunucudaki yerel modelle hazırlanır; satır verisi modele gönderilmez. Uygulamadan önce görselleri kontrol edin.</p>
    </>}
  </aside>;
}
