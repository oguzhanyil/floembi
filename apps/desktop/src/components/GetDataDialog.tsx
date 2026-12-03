import { FloemIcon } from "@floem/report/src/FloemIcon";
import { ModalBackdrop } from "@floem/designer/src/ModalBackdrop";
import type { AuthKind, ConnectionInput, ConnectionKind, ConnectionSettings, ConnectorType, ConnectResult } from "@floem/client";
import { useEffect, useState, type FormEvent } from "react";
import { toUiError, useClient, useConnectorCatalog, type UiError } from "../api";
import { ErrorBox } from "./ErrorBox";

export type GetDataMode = "tables" | "sql";

const authLabels: Record<AuthKind, string> = {
  sql: "Veritabanı (SQL kullanıcısı)", windows: "Windows (mevcut oturum)", none: "Yok", bearer: "Bearer belirteci",
  api_key: "HTTP başlığında API anahtarı",
};

function newForm(source: ConnectorType): ConnectionInput & { settings: ConnectionSettings } {
  const settings: ConnectionSettings = {};
  for (const field of source.fields) {
    if (field.default !== null) settings[field.key] = field.default;
  }
  return { kind: source.kind, auth: source.auth_methods[0], settings, remember_password: true };
}

export function GetDataDialog({ onClose, onConnected, sourceKind, initialMode }: {
  onClose: () => void;
  onConnected: (c: ConnectResult, mode: GetDataMode) => void;
  sourceKind?: ConnectionKind;
  initialMode?: GetDataMode;
}) {
  const client = useClient();
  const catalog = useConnectorCatalog();
  const { types } = catalog;
  const sources = types?.filter(s => s.capabilities.import_snapshot && (!sourceKind || sourceKind === s.kind)) ?? [];
  const first = sources[0];
  const [form, setForm] = useState<ReturnType<typeof newForm> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<UiError | null>(null);
  const [mode, setMode] = useState<GetDataMode>(initialMode ?? "tables");

  useEffect(() => {
    setError(null);
    setForm(first ? newForm(first) : null);
  }, [first]);

  const source = sources.find(s => s.kind === form?.kind);
  const usesSecret = form?.auth === "sql" || form?.auth === "bearer" || form?.auth === "api_key";
  const fields = source?.fields.filter(f => {
    if (source.kind !== "rest") return true;
    if (f.key === "api_key_header") return form?.auth === "api_key";
    if (f.key === "next_path") return form?.settings.pagination === "next";
    if (["page_param", "first_page"].includes(f.key)) return form?.settings.pagination === "page";
    if (["cursor_param", "cursor_path"].includes(f.key)) return form?.settings.pagination === "cursor";
    return true;
  }) ?? [];
  const canSubmit = form && source && source.fields.every(f => !f.required || String(form.settings[f.key] ?? "").trim())
    && (form.auth !== "sql" || form.user?.trim()) && (!usesSecret || form.password);
  const title = source?.label ?? "Veri kaynağı";
  const shownError = error ?? catalog.error ?? (types && !first ? { message: "İçe almayı destekleyen kaynak türü bulunamadı." } : null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!form || !source || !canSubmit || busy) return;
    setBusy(true);
    setError(null);
    try {
      const settings = Object.fromEntries(fields.filter(f => f.key in form.settings).map(f => [f.key, form.settings[f.key]]));
      const connected = await client.connect({ ...form, settings });
      onConnected(connected, source.capabilities.sql_import ? mode : "tables");
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusy(false);
    }
  }

  async function pickFile() {
    if (!source) return;
    try {
      const path = await window.floem.pickSourceFile(source.kind);
      if (path) setForm(f => f && f.kind === source.kind ? { ...f, settings: { ...f.settings, path } } : f);
    } catch (err) { setError(toUiError(err)); }
  }

  return <ModalBackdrop role="dialog" aria-modal="true" aria-label={title} className="modal-backdrop" onMouseDown={e => e.target === e.currentTarget && !busy && onClose()}>
    <form className="modal" onSubmit={submit} aria-label={title}>
      <header className="modal-head">
        <h2>Veri al · {title}</h2>
        <button type="button" className="link" onClick={onClose} disabled={busy} aria-label="Kapat">✕</button>
      </header>
      <div className="modal-body form">
        {!form && !shownError && <p role="status">Veri kaynakları yükleniyor…</p>}
        {form && source && <>
          <div className="source-types" role="group" aria-label="Veri kaynağı türü">
            {sources.map(s => <button key={s.kind} type="button" disabled={busy}
              className={s.kind === form.kind ? "active" : ""} aria-pressed={s.kind === form.kind}
              onClick={() => { setError(null); setForm(newForm(s)); }}><FloemIcon name={({sqlserver:"sql-server",hana:"hana",sqlite:"sqlite",rest:"api",csv:"csv",parquet:"parquet",excel:"xlsx"} as Record<string,string>)[s.kind]??"connection"}/> {s.label}</button>)}
          </div>
          {fields.map((f, i) => f.type === "boolean"
            ? <label className="inline" key={f.key}><input type="checkbox" disabled={busy}
                checked={form.settings[f.key] === true}
                onChange={e => setForm({ ...form, settings: { ...form.settings, [f.key]: e.target.checked } })} />
                {f.label}</label>
            : f.choices ? <label key={f.key}>{f.label}
                <select disabled={busy} value={String(form.settings[f.key])}
                  onChange={e => setForm({ ...form, settings: { ...form.settings, [f.key]: e.target.value } })}>
                  {f.choices.map(v => <option key={v} value={v}>{({
                    "\t": "Sekme", ",": "Virgül (,)", ";": "Noktalı virgül (;)",
                    next: "Sonraki sayfa bağlantısı", page: "Sayfa numarası", cursor: "Cursor belirteci",
                  } as Record<string, string>)[v] ?? v}</option>)}
                </select></label>
            : <label key={f.key}>{f.label}{!f.required && <span className="muted"> (isteğe bağlı)</span>}
                <input autoFocus={i === 0} disabled={busy} required={f.required}
                  value={String(form.settings[f.key] ?? "")} placeholder={f.placeholder ?? undefined}
                  onChange={e => setForm({ ...form, settings: { ...form.settings, [f.key]: e.target.value } })} />
                {f.key === "path" && source.family === "file" && <button type="button" disabled={busy} onClick={pickFile}>Dosya seç…</button>}
              </label>)}
          {form.auth !== "none" || source.auth_methods.length > 1 ? <fieldset disabled={busy}>
            <legend>Kimlik doğrulama</legend>
            {source.auth_methods.map(auth => <label className="inline" key={auth}>
              <input type="radio" name="auth" checked={form.auth === auth}
                onChange={() => setForm({ ...form, auth, user: "", password: "" })} />{authLabels[auth]}
            </label>)}
          </fieldset> : null}
          {form.auth === "sql" && <label>Kullanıcı adı
            <input value={form.user ?? ""} disabled={busy} onChange={e => setForm({ ...form, user: e.target.value })} autoComplete="username" />
          </label>}
          {usesSecret && <>
            <label>{form.auth === "bearer" ? "Erişim belirteci" : form.auth === "api_key" ? "API anahtarı" : "Şifre"}
              <input type="password" value={form.password ?? ""} disabled={busy}
                onChange={e => setForm({ ...form, password: e.target.value })}
                autoComplete={form.auth === "sql" ? "current-password" : "off"} />
            </label>
            <label className="inline"><input type="checkbox" checked={form.remember_password} disabled={busy}
              onChange={e => setForm({ ...form, remember_password: e.target.checked })} />
              Gizli bilgiyi bu bilgisayarda hatırla (Windows Kimlik Bilgisi Yöneticisi)</label>
          </>}
          {initialMode && source.capabilities.sql_import && <fieldset disabled={busy}>
            <legend>Veri alma yöntemi</legend>
            <label className="inline"><input type="radio" name="importMode" checked={mode === "tables"}
              onChange={() => setMode("tables")} /> Tablo veya görünüm seç</label>
            <label className="inline"><input type="radio" name="importMode" checked={mode === "sql"}
              onChange={() => setMode("sql")} /> SQL sorgusu yaz</label>
          </fieldset>}
          <p className="hint">Veriler kaynaktan okunur ve anlık görüntü olarak rapora kaydedilir.</p>
        </>}
        {shownError && <ErrorBox error={shownError} />}
        {catalog.error && <button type="button" onClick={catalog.retry}>Tekrar dene</button>}
      </div>
      <footer className="modal-foot">
        <button type="button" onClick={onClose} disabled={busy}>İptal</button>
        <button type="submit" className="primary" disabled={!canSubmit || busy}>{busy ? "Bağlanıyor…" : "Bağlan"}</button>
      </footer>
    </form>
  </ModalBackdrop>;
}
