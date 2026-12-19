import type { AiMeasureInput, AiMeasureResult, AiStatus } from "@floem/client";
import { useEffect, useRef, useState } from "react";
import { AiStateBadge, describeError, useAiStatus, useElapsed } from "./aiShared";
import "./assistantPane.css";

export interface MeasureAssistantSource {
  status(): Promise<AiStatus>;
  warm(): Promise<AiStatus>;
  measure(input: AiMeasureInput, signal?: AbortSignal): Promise<AiMeasureResult>;
}

export type SuggestedMeasure = NonNullable<AiMeasureResult["measure"]>;

const EXAMPLES = [
  "Geçen yılın aynı dönemindeki değeri veren ölçü",
  "Yılbaşından bugüne kümülatif toplam",
  "Her kategorinin toplam içindeki payı",
];

/**
 * “Ölçü yaz”: istekten FDX ölçüsü. Öneri düzenleyiciye yazılır ama kaydedilmez; kullanıcı ifadeyi ve
 * derleyici sonucunu görüp kendisi kaydeder. Model satır verisi görmez.
 */
export function MeasureAssistant({ source, context, onSuggest, onClose }: {
  source: MeasureAssistantSource;
  /** İstek anındaki bağlam: tablo, düzenlenen ölçü ve editördeki ifade */
  context: () => Omit<AiMeasureInput, "text">;
  /** Öneriyi düzenleyiciye yazar; dönen işlev önceki hâli geri yükler */
  onSuggest: (m: SuggestedMeasure) => (() => void) | void;
  onClose: () => void;
}) {
  const [status, setStatus] = useAiStatus(source);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<AiMeasureResult | null>(null);
  const [undo, setUndo] = useState<(() => void) | null>(null);
  const elapsed = useElapsed(busy);
  const controller = useRef<AbortController | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { input.current?.focus(); return () => controller.current?.abort(); }, []);

  async function ask() {
    const request = text.trim();
    if (request.length < 2 || busy) return;
    const c = new AbortController();
    controller.current = c;
    setBusy(true); setError(""); setResult(null); setUndo(null);
    try {
      const value = await source.measure({ ...context(), text: request }, c.signal);
      if (c.signal.aborted) return;
      setResult(value);
      if (value.kind === "measure" && value.measure) {
        const back = onSuggest(value.measure);
        if (back) setUndo(() => back);
      }
    } catch (e) {
      if (!c.signal.aborted) setError(describeError(e));
    } finally {
      if (controller.current === c) { controller.current = null; setBusy(false); }
      void source.status().then(setStatus).catch(() => {});
    }
  }

  const r = result;
  return <section className="ai-measure" aria-label="Floem.ai ile ölçü yaz">
    <header>
      <strong><span aria-hidden="true">✦ </span>Floem.ai ile ölçü yaz</strong>
      <AiStateBadge status={status} />
      <button type="button" className="ai-close" aria-label="Floem.ai ölçü yazmayı kapat" onClick={onClose}>✕</button>
    </header>
    {status?.state === "unconfigured" ? <p className="ai-note">{status.message}</p> : <>
      {status?.state === "failed" && <p className="ai-alert" role="alert">{status.message}</p>}
      <div className="ai-measure-ask">
        <textarea ref={input} value={text} maxLength={1200} rows={2} disabled={busy} aria-label="Ölçü isteği"
          placeholder="Örneğin: Geçen yılın aynı dönemindeki net satışı veren ölçü"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.stopPropagation(); void ask(); }
            if (e.key === "Escape") { e.stopPropagation(); onClose(); }
          }} />
        <div className="ai-actions">
          {busy ? <>
            <span role="status">Ölçü yazılıyor… {elapsed} sn</span>
            <button type="button" onClick={() => { controller.current?.abort(); controller.current = null; setBusy(false); }}>İptal</button>
          </> : <button type="button" className="primary" disabled={text.trim().length < 2} onClick={() => void ask()}>Ölçüyü yaz</button>}
        </div>
      </div>
      {!text && !r && !busy && <div className="ai-examples ai-examples-row">{EXAMPLES.map((x) =>
        <button key={x} type="button" onClick={() => { setText(x); input.current?.focus(); }}>{x}</button>)}</div>}
      {error && <p className="ai-alert" role="alert">{error}</p>}
      {r && <div className="ai-result" aria-live="polite">
        <p className={r.kind === "question" ? "ai-question" : undefined}>{r.message}</p>
        {r.kind === "measure" && <p>{r.valid ? "İfade düzenleyiciye yazıldı ve derleyiciden geçti. Kontrol edip kaydedin."
          : "İfade düzenleyiciye yazıldı ama derlenmedi: " + (r.errors?.[0]?.message ?? "")}</p>}
        {r.measure?.description && <p className="ai-note">{r.measure.description}</p>}
        {r.warnings.map((w) => <p key={w} className="ai-warning">{w}</p>)}
        <div className="ai-actions">
          {undo && <button type="button" onClick={() => { undo(); setUndo(null); }}>Önceki ifadeye dön</button>}
          <small>{r.model}{r.timing ? ` · ${r.timing.seconds} sn` : ""}{r.attempts === 2 ? " · bir düzeltme turu" : ""}</small>
        </div>
      </div>}
    </>}
  </section>;
}
