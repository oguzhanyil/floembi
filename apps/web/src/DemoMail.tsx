import {
  FloemApiError, type DemoInvite, type DemoMail as DemoMailView, type DemoMailResult, type DemoMailText,
} from "@floem/client";
import { useEffect, useMemo, useState } from "react";
import { navigate, useSession } from "./session";

/**
 * Demo bağlantısının tanıtım e-postası (çalışma alanı yöneticisi): konu ve metin bağlantıya kaydedilir, önizlenir
 * ve adres listesine gönderilir. Her alıcıya kendi adresiyle dolu gelen bir demo bağlantısı gider; gönderilenler
 * listesi alıcının demoya girip girmediğini gösterir.
 */

const dateFmt = new Intl.DateTimeFormat("tr-TR", { dateStyle: "medium", timeStyle: "short" });
const numberFmt = new Intl.NumberFormat("tr-TR");
const when = (iso: string) => dateFmt.format(new Date(iso));
const MAX = 50;

export function errText(e: unknown) {
  if (e instanceof FloemApiError) return e.detail ? `${e.message} (${e.detail})` : e.message;
  return "İşlem tamamlanamadı. Bağlantıyı kontrol edip tekrar deneyin.";
}

/** Yapıştırılan metinden adresler: "Ad Soyad <ad@firma.com>; ikinci@firma.com" → küçük harfli, tekrarsız. */
export function recipients(text: string): string[] {
  const found = text.match(/[^\s<>,;:"'()[\]]+@[^\s<>,;:"'()[\]]+/g) ?? [];
  return [...new Set(found.map(e => e.replace(/\.+$/, "").toLowerCase()))];
}

const STATUS: Record<DemoMailResult["status"], string> = {
  sent: "Gönderildi",
  outbox: "Giden kutusuna yazıldı, alıcıya gitmedi",
  failed: "Gönderilemedi",
  invalid: "Geçersiz adres",
  duplicate: "Daha önce gönderilmiş, atlandı",
};
/** Gönderilenler tablosunda kısa etiket; e-posta sütununa yer kalsın. */
const SHORT: Record<DemoInvite["status"], string> = { sent: "Gönderildi", outbox: "Giden kutusunda", failed: "Gönderilemedi" };
const TONE: Partial<Record<DemoMailResult["status"], string>> = { sent: "ok", outbox: "warn", failed: "bad", invalid: "bad" };

export function DemoMail({ rid, slug, onClose }: { rid: number; slug: string; onClose: () => void }) {
  const { client, guard, isAdmin } = useSession();
  const [view, setView] = useState<DemoMailView | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [to, setTo] = useState("");
  const [resend, setResend] = useState(false);
  const [preview, setPreview] = useState<{ html: string; of: string } | null>(null);
  const [results, setResults] = useState<DemoMailResult[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  function adopt(v: DemoMailView) {
    setView(v);
    setSubject(v.subject);
    setBody(v.body);
  }

  useEffect(() => {
    let live = true;
    setView(null);
    setResults(null);
    setPreview(null);
    setError("");
    setNotice("");
    guard(client.demoMail(rid, slug)).then(v => { if (live) adopt(v); }).catch(e => { if (live) setError(errText(e)); });
    return () => { live = false; };
  }, [client, guard, rid, slug]);

  const list = useMemo(() => recipients(to), [to]);
  const text: DemoMailText = { subject, body };
  const key = subject + "\u0000" + body;
  const dirty = !!view && (subject !== view.subject || body !== view.body);
  const empty = !subject.trim() || !body.trim();
  const reached = useMemo(() => new Set(view?.invites.filter(i => i.visited).map(i => i.email)).size, [view]);
  const people = useMemo(() => new Set(view?.invites.map(i => i.email)).size, [view]);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await work();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  const save = () => run(async () => {
    adopt(await guard(client.saveDemoMail(rid, slug, text)));
    setNotice("Tanıtım e-postası kaydedildi.");
  });

  const showPreview = () => run(async () => {
    const shown = await guard(client.previewDemoMail(rid, slug, text));
    setPreview({ html: shown.html, of: key });
  });

  function loadDefaults() {
    if (!view) return;
    if (!window.confirm("Metin varsayılan tanıtım metniyle değiştirilsin mi? Kaydet'e basana kadar kayıtlı metin değişmez.")) return;
    setSubject(view.defaults.subject);
    setBody(view.defaults.body);
  }

  const send = () => run(async () => {
    if (!view || !list.length) return;
    const question = view.mail_mode === "outbox"
      ? `E-posta sunucusu ayarlı değil: ${list.length} e-posta alıcılara gitmeyecek, yalnız giden kutusuna yazılacak. Devam edilsin mi?`
      : `${list.length} adrese tanıtım e-postası gönderilsin mi?`;
    if (!window.confirm(question)) return;
    const sent = await guard(client.sendDemoMail(rid, slug, text, list, resend));
    setResults(sent.results);
    // Gönderilemeyen ve geçersiz adresler düzeltilip yeniden gönderilsin diye kutuda kalır.
    setTo(sent.results.filter(r => r.status === "failed" || r.status === "invalid").map(r => r.email).join("\n"));
    setResend(false);
    adopt(await guard(client.demoMail(rid, slug)));
  });

  const mailSettings = (
    <a href="/admin/mail" onClick={e => { e.preventDefault(); navigate("/admin/mail"); }}>E-posta sunucusunu ayarla</a>
  );

  return (
    <div className="demo-leads demo-mail" role="region" aria-label={`${slug} tanıtım e-postası`}>
      <div className="demo-leads-head">
        <strong>{slug} · Tanıtım e-postası</strong>
        <button type="button" className="link" onClick={onClose}>Kapat</button>
      </div>
      {!view && !error && <p className="muted">Yükleniyor…</p>}
      {view && (
        <>
          {view.mail_mode === "outbox" ? (
            <p className="hint warn">
              E-posta sunucusu ayarlı değil: e-postalar alıcıya gitmez, yalnız ✉ Gelen e-postalar sayfasına yazılır.{" "}
              {isAdmin ? mailSettings : "Sistem yöneticisinden e-posta sunucusunu ayarlamasını isteyin."}
            </p>
          ) : (
            <p className="hint">
              Gönderen: {view.sender ?? "e-posta sunucusundaki adres"} · Yanıtlar size gelir: {view.reply_to}
            </p>
          )}
          <label>
            Konu
            <input value={subject} maxLength={200} onChange={e => setSubject(e.target.value.replace(/[\r\n]/g, " "))} />
          </label>
          <label>
            Tanıtım metni
            <textarea rows={12} value={body} maxLength={8000} onChange={e => setBody(e.target.value)} />
          </label>
          <p className="hint">
            Boş satır yeni paragraf açar; "- " ile başlayan satırlar madde olur. Metnin altına "Demoyu aç" düğmesi ve
            alıcıya özel bağlantı eklenir. {view.saved && view.updated_at ? `Son kayıt ${when(view.updated_at)}.` : "Henüz kaydedilmedi."}
          </p>
          <div className="demo-mail-actions">
            <button type="button" disabled={busy || empty || (!dirty && view.saved)} onClick={() => void save()}>Kaydet</button>
            <button type="button" className="link" disabled={busy || empty} onClick={() => void showPreview()}>
              {preview && preview.of !== key ? "Önizlemeyi yenile" : "Önizle"}
            </button>
            {preview && <button type="button" className="link" onClick={() => setPreview(null)}>Önizlemeyi gizle</button>}
            <button type="button" className="link" disabled={busy} onClick={loadDefaults}>Varsayılan metne dön</button>
          </div>
          {preview && (
            <>
              {preview.of !== key && <p className="hint warn">Metin önizlemeden sonra değişti.</p>}
              {/* Betiksiz, tamamen yalıtılmış çerçeve; bağlantılar burada açılmaz. */}
              <iframe title="Tanıtım e-postası önizlemesi" className="mail-frame demo-preview" sandbox="" srcDoc={preview.html} />
            </>
          )}

          <label>
            Alıcılar
            <textarea rows={3} value={to} placeholder={"ad@firma.com, ikinci@firma.com\nAd Soyad <ucuncu@firma.com>"}
              onChange={e => setTo(e.target.value)} />
          </label>
          <p className="hint">
            {list.length ? `${numberFmt.format(list.length)} adres bulundu. ` : ""}
            Virgül, noktalı virgül ya da satırla ayırın; Outlook'tan kopyalanan "Ad &lt;adres&gt;" biçimi de olur. En fazla {MAX} adres.
            Gönderilen metin bu bağlantının şablonu olarak kaydedilir.
          </p>
          {list.length > MAX && <p className="hint warn">Bir gönderimde en fazla {MAX} adres olabilir; listeyi bölün.</p>}
          <label className="demo-check">
            <input type="checkbox" checked={resend} onChange={e => setResend(e.target.checked)} />
            Daha önce gönderilen adreslere yeniden gönder
          </label>
          <div className="demo-mail-actions">
            <button type="button" className="primary" disabled={busy || empty || !list.length || list.length > MAX}
              onClick={() => void send()}>
              {busy ? "Gönderiliyor…" : list.length ? `Gönder (${numberFmt.format(list.length)} alıcı)` : "Gönder"}
            </button>
          </div>
          {results && (
            <ul className="demo-mail-results" aria-label="Gönderim sonucu">
              {results.map(r => (
                <li key={r.email} className={TONE[r.status]}>
                  <span className="demo-email">{r.email}</span> · {STATUS[r.status]}{r.error ? `: ${r.error}` : ""}
                </li>
              ))}
            </ul>
          )}

          {!!view.invites.length && (
            <>
              <strong className="demo-mail-sub">
                Gönderilenler · {numberFmt.format(people)} kişi, {numberFmt.format(reached)} kişi demoya girdi
              </strong>
              <div className="demo-leads-scroll">
                <table className="items compact">
                  <thead>
                    <tr><th>E-posta</th><th>Durum</th><th>Gönderim</th><th>Demo</th></tr>
                  </thead>
                  <tbody>
                    {view.invites.map((i, n) => (
                      <tr key={n} className="static">
                        <td className="demo-email">{i.email}</td>
                        <td className={TONE[i.status]}>
                          {SHORT[i.status]}
                          {i.error && <div className="muted small">{i.error}</div>}
                        </td>
                        <td>
                          {when(i.created_at)}
                          <div className="muted small">{i.by}</div>
                        </td>
                        <td>{i.visited ? <span className="demo-state">Girdi</span> : <span className="muted">Henüz girmedi</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}
      {notice && <p className="ok-text">{notice}</p>}
      {error && <p role="alert" className="error-box">{error}</p>}
    </div>
  );
}
