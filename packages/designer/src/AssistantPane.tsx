import type { AiAnswer, AiApp, AiPlanInput, AiPlanResult, AiVisualOption, DesignerAssistant, ReportPage } from "@floem/client";
import { useEffect, useRef, useState } from "react";
import { AiStateBadge, describeError, useAiStatus, useElapsed } from "./aiShared";
import "./assistantPane.css";

type Mode = AiPlanInput["mode"];

const EXAMPLES = [
  "Bu yıl net satış ne kadar, geçen yıla göre nasıl?",
  "Aylık net satış trendi ve toplam net satış kartı olan bir sayfa oluştur, yıl dilimleyicisi olsun.",
  "Seçili grafiği çizgi grafiğe çevir.",
];
const ASK_EXAMPLES = [
  "Bu yıl net satış ne kadar, geçen yıla göre nasıl?",
  "Geçen ay en çok satış yapılan 5 müşteri hangileri?",
  "Son 6 ayda aylara göre net satış",
];
const APP_EXAMPLES = [
  "Satış ekibi için satış, müşteriler ve ürünler bölümleri olan bir uygulama oluştur.",
  "Yöneticiler için genel bakış uygulaması hazırla.",
];
const APP_EDIT_EXAMPLES = ["Tahsilat bölümü ekle.", "Ürünler bölümünü kaldır."];
const SUGGEST_TEXT = "Bu görsel için daha uygun tür ve alan öner.";
const MODES: [Mode, string][] = [["auto", "Otomatik"], ["ask", "Soru sor"], ["new", "Yeni sayfa"], ["edit", "Düzenle"],
  ["suggest", "Görsel öner"], ["app", "Uygulama"]];
const STATUS = { "yeni": "yeni", "aynı": "değişmez", "yeniden adlandırıldı": "yeniden adlandırılır" } as const;

/** Uygulamanın giriş sayfası (Floem.ai'nin kurduğu `uyg` önekli başlık) ve menü kartlarının açtığı bölüm sayfaları. */
export function appPages(pages: ReportPage[]): { landing: ReportPage; sections: ReportPage[] } | null {
  const landing = pages.find((p) => p.visuals.some((v) => v.id.startsWith("uygBaslik")));
  if (!landing) return null;
  const linked = new Set(landing.visuals.filter((v) => /^uygKart\d+Git$/.test(v.id)).map((v) => v.format.action?.type === "page" ? v.format.action.pageId : ""));
  return { landing, sections: pages.filter((p) => p.id !== landing.id && linked.has(p.id)).slice(0, 12) };
}

/** Uygulama taslağı: bölümler, ölçüleri, kırılımları ve bu öneride ne olacakları. */
function AppView({ app }: { app: AiApp }) {
  return <div className="ai-app">
    <strong>{app.name}</strong>
    {app.description && <small>{app.description}</small>}
    <ol>{app.sections.map((s) => <li key={s.page_id}>
      <div><b>{s.title}</b> <span className={`ai-badge ${s.status === "yeni" ? "new" : ""}`}>{STATUS[s.status]}</span></div>
      <small>{s.measures.join(", ")}{s.breakdowns.length ? ` · ${s.breakdowns.join(", ")} bazında` : ""}</small>
    </li>)}</ol>
    {!!app.removed.length && <p className="ai-warning">Kaldırılacak: {app.removed.map((r) => r.title).join(", ")} (sayfasıyla birlikte)</p>}
  </div>;
}
const ARROWS = { up: "▲", down: "▼", flat: "■" } as const;

/** Soru yanıtı: KPI kutuları (değer, önceki dönem, değişim) ve kırılım tablosu. Metinler sunucuda biçimlenir. */
function AnswerView({ answer }: { answer: AiAnswer }) {
  const t = answer.table;
  return <>
    {!!answer.kpis.length && <div className="ai-kpis">{answer.kpis.map((k) => <div key={k.label} className="ai-kpi">
      <span>{k.label}</span>
      <strong>{k.value}</strong>
      {k.change && <small className={`ai-change ${k.direction ?? ""}`}>
        {k.direction ? `${ARROWS[k.direction]} ` : ""}{k.change}{k.previous ? ` · ${k.previous_label}: ${k.previous}` : ""}</small>}
    </div>)}</div>}
    {t && <div className="ai-table" role="region" aria-label="Yanıt tablosu" tabIndex={0}><table>
      <thead><tr>{t.columns.map((c, i) => <th key={i} className={i >= t.group_count ? "num" : undefined}>{c}</th>)}</tr></thead>
      <tbody>{t.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={j >= t.group_count ? "num" : undefined}>{c}</td>)}</tr>)}</tbody>
      <tfoot><tr>{t.total.map((c, j) => <td key={j} className={j >= t.group_count ? "num" : undefined}>{c}</td>)}</tr></tfoot>
    </table></div>}
    {t?.truncated && <p className="ai-note">Tabloda ilk {t.rows.length} satır gösteriliyor.</p>}
    {answer.notes.map((n) => <p key={n} className="ai-note">{n}</p>)}
  </>;
}

/**
 * Floem.ai paneli: modelden soru yanıtı, doğal dilden sayfa önerisi, açık sayfayı düzenleme ve seçili görsel için
 * tür ve alan seçenekleri. Öneri önce listelenir; Uygula tasarım geçmişine tek adım olarak girer ve Geri al (Ctrl+Z)
 * ile kaldırılır. Model sayı üretmez: soru yanıtındaki sayılar semantik motordan gelir, görseller açık modelin
 * alanlarını kullanır.
 */
export function AssistantPane({ id, assistant, page, pages, pageIds, ids, selectedId, onApply, onUndo, onClose }: {
  id?: string; assistant: DesignerAssistant; page: ReportPage; pages?: ReportPage[]; pageIds: string[]; ids: string[]; selectedId: string | null;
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
  const asking = mode === "ask";
  const building = mode === "app";
  const app = appPages(pages ?? []);
  const request = text.trim() || (suggest ? SUGGEST_TEXT : "");
  // Öneriden sonra değişirse uygulanmayan sayfalar: açık sayfa ve uygulamanın sayfaları.
  const snapshot = () => JSON.stringify([page, app?.landing ?? null, app?.sections ?? []]);

  async function ask() {
    if (!request || busy || (suggest && !selectedId)) return;
    const c = new AbortController();
    controller.current = c;
    setBusy(true); setError(""); setResult(null); setApplied(null);
    try {
      const value = await assistant.plan({ text: request, mode, page, page_ids: pageIds, ids, selected: selectedId,
        ...(app && (building || mode === "auto") ? { app_page: app.landing, pages: app.sections } : {}) }, c.signal);
      if (!c.signal.aborted) setResult({ value, page: value.kind === "app" ? snapshot() : JSON.stringify(page) });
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
      : value.kind === "answer" ? { ...value, message: (value.changes ?? []).join(" · ") } : value;
    if (!next.page) return;
    if (next.insert !== "append" && (next.insert === "app" ? snapshot() : JSON.stringify(page)) !== result.page) {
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
            : asking ? "Örneğin: Bu yıl net satış geçen yıla göre nasıl?"
            : building ? (app ? "Örneğin: Tahsilat bölümü ekle." : "Örneğin: Satış ekibi için satış ve müşteriler bölümleri olan bir uygulama oluştur.")
            : "Örneğin: Bu ay net satış ne kadar? · Müşteri türüne göre net satış grafiği olan bir sayfa oluştur."}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void ask(); } }} />
        {!text && !r && !busy && !suggest && <div className="ai-examples">{(asking ? ASK_EXAMPLES : building ? (app ? APP_EDIT_EXAMPLES : APP_EXAMPLES) : EXAMPLES).map((x) =>
          <button key={x} type="button" onClick={() => { setText(x); input.current?.focus(); }}>{x}</button>)}</div>}
        {suggest && !selectedId && <p className="ai-note">Öneri için tuvalde veri gösteren bir görsel seçin.</p>}
        <div className="ai-actions">
          {busy ? <>
            <span role="status">{asking ? "Yanıt hazırlanıyor…" : building ? "Uygulama taslağı hazırlanıyor…" : "Öneri hazırlanıyor…"} {elapsed} sn</span>
            <button type="button" onClick={() => { controller.current?.abort(); controller.current = null; setBusy(false); }}>İptal</button>
          </> : <button type="submit" className="primary" disabled={!request || (suggest && !selectedId)}>
            {suggest ? "Seçenekleri getir" : asking ? "Sor" : building ? (app ? "Uygulamayı düzenle" : "Uygulama hazırla") : "Öneri hazırla"}</button>}
          {selectedId && !busy && <small>Seçili görsel: {selectedId}</small>}
        </div>
      </form>
      {error && <p className="ai-alert" role="alert">{error}</p>}
      {r && <section className="ai-result" aria-live="polite">
        <p className={r.kind === "question" ? "ai-question" : r.kind === "answer" ? "ai-answer" : undefined}>{r.message}</p>
        {r.kind === "answer" && r.answer && <AnswerView answer={r.answer} />}
        {r.kind === "app" && r.app && <AppView app={r.app} />}
        {r.warnings.map((w) => <p key={w} className="ai-warning">{w}</p>)}
        {r.kind !== "answer" && !!r.changes?.length && <ol>{r.changes.map((c, i) => <li key={i}>{c}</li>)}</ol>}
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
        {r.kind === "app" && r.page && <div className="ai-actions">
          <button type="button" className="primary" onClick={() => apply()}>{r.app && r.app.sections.some((s) => s.status !== "yeni") ? "Uygulamayı güncelle" : "Uygulamayı ekle"}</button>
          <button type="button" onClick={() => setResult(null)}>Vazgeç</button>
        </div>}
        {r.kind === "suggest" && <div className="ai-actions"><button type="button" onClick={() => setResult(null)}>Vazgeç</button></div>}
        {r.kind === "answer" && <div className="ai-actions">
          {r.page && <button type="button" onClick={() => apply()} title={r.changes?.join("\n")}>
            {(r.changes?.length ?? 0) > 1 ? `${r.changes!.length} görsel olarak sayfaya ekle` : "Görsel olarak sayfaya ekle"}</button>}
          <button type="button" onClick={() => setResult(null)}>Kapat</button>
        </div>}
        <small>{r.model}{r.timing ? ` · ${r.timing.seconds} sn` : ""}</small>
      </section>}
      {applied && <section className="ai-result" role="status">
        <p>Uygulandı. {applied}</p>
        <div className="ai-actions"><button type="button" onClick={() => { onUndo(); setApplied(null); }}>Geri al</button>
          <small>veya Ctrl+Z</small></div>
      </section>}
      <p className="ai-note">{asking
        ? "Soru yerel modelle sorgu planına çevrilir; sayıları Floem hesaplar ve model sayı yazmaz. Satır verisi modele gönderilmez."
        : building ? "Model uygulamanın bölümlerini ve ölçülerini seçer; giriş sayfasını, menü kartlarını ve bölüm sayfalarını Floem kurar. "
          + "Bir bölümün görsellerini o sayfada Düzenle kipiyle değiştirin. Yayımla penceresinin Uygulama bölümünden ya da web'deki Uygulamalar ekranından yayımlayın."
        : "Öneriler bu bilgisayardaki/sunucudaki yerel modelle hazırlanır; satır verisi modele gönderilmez. Uygulamadan önce görselleri kontrol edin."}</p>
    </>}
  </aside>;
}
