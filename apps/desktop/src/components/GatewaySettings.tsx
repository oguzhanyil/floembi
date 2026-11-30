import type { GatewayEnrollment, GatewayInfo, GatewaySource, GatewaySourceStatus } from "@floem/client";
import { useEffect, useState, type FormEvent } from "react";
import { toUiError, useClient, type UiError } from "../api";
import { ErrorBox } from "./ErrorBox";

type Settings = { gateways: GatewayInfo[]; sources: GatewaySource[]; status: GatewaySourceStatus[] };
type Editor = { kind: "gateway"; gateway?: GatewayInfo } | { kind: "source"; source?: GatewaySource };

export function GatewaySettings({ workspaceId, canManage, onUnauthorized, onSaving }: {
  workspaceId: number; canManage: boolean; onUnauthorized: (error: unknown) => void; onSaving: (busy: boolean) => void;
}) {
  const client = useClient();
  const [data, setData] = useState<Settings | null>(null);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<UiError | null>(null);
  const [message, setMessage] = useState("");
  const [editor, setEditor] = useState<Editor | null>(null);
  const [enrollment, setEnrollment] = useState<GatewayEnrollment | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([client.publishGateways(workspaceId), canManage ? client.gatewaySources(workspaceId) : [],
      client.sourceStatus(workspaceId)]).then(([gateways, sources, status]) => {
      if (active) setData({ gateways, sources, status });
    }).catch(e => {
      if (!active) return;
      setData(null);
      if (toUiError(e).code === "publish_unauthorized") onUnauthorized(e);
      else setError(toUiError(e));
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [client, workspaceId, canManage, revision, onUnauthorized]);

  function edit(next: Editor | null) {
    setEditor(next);
    setMessage("");
    setError(null);
    setEnrollment(null);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editor || !data || saving || !canManage) return;
    const form = new FormData(event.currentTarget);
    const value = (key: string) => String(form.get(key) ?? "").trim();
    setError(null);
    setSaving(true);
    onSaving(true);
    try {
      if (editor.kind === "gateway") {
        if (editor.gateway) await client.renameGateway(workspaceId, editor.gateway.id, value("name"));
        else setEnrollment(await client.createGateway(workspaceId, value("name")));
      } else {
        const gateway_id = Number(value("gateway"));
        const server = value("server"), database = value("database"), username = value("username");
        const password = String(form.get("password") ?? "");
        if (data.sources.some(s => s.id !== editor.source?.id && s.server === server && s.database === database && s.username === username)) {
          setError({ message: "Bu SQL bağlantısı zaten var. Kayıtlı bağlantıyı seçip düzenleyin." });
          return;
        }
        await client.saveGatewaySource(workspaceId, editor.source?.id ?? null, { gateway_id, server, database, username, password: password || undefined });
      }
      setMessage(editor.kind === "gateway" ? "Floemway kaydı kaydedildi." : "SQL bağlantısı kaydedildi.");
      setEditor(null);
      setRevision(n => n + 1);
    } catch (e) {
      if (toUiError(e).code === "publish_unauthorized") onUnauthorized(e);
      else setError(toUiError(e));
    } finally {
      setSaving(false);
      onSaving(false);
    }
  }

  const registered = data?.gateways.filter(g => g.registered) ?? [];
  const source = editor?.kind === "source" ? editor.source : undefined;
  return <section className="gateway-settings" aria-label="Çalışma alanı Floemway ayarları">
    <div className="gateway-heading"><h3>Floemway bağlantıları</h3>
      <button type="button" disabled={loading || saving || !!editor} onClick={() => setRevision(n => n + 1)}>Yenile</button>
    </div>
    {loading && <p role="status">Ayarlar yükleniyor…</p>}
    {error && <ErrorBox error={error} onClose={() => setError(null)} />}
    {message && <p className="ok-text" role="status">{message}</p>}
    {enrollment && <label>{enrollment.name} · Floemway no {enrollment.id} · Tek kullanımlık kayıt kodu ({Math.floor(enrollment.expires_in / 60)} dakika)
      <input readOnly aria-label="Tek kullanımlık kayıt kodu" value={enrollment.registration_token} onFocus={e => e.currentTarget.select()} />
      <small>Bu kodu müşteri sunucusundaki Floemway kaydında kullan.</small>
    </label>}
    {data && <>
      {!data.gateways.length && <p className="hint">Bu çalışma alanında henüz Floemway yok.</p>}
      {data.gateways.map(g => <div className="gateway-item" key={g.id}><div><strong>{g.name}</strong>
        <small>{g.online ? "Çevrimiçi" : g.registered ? "Çevrimdışı" : "Kayıt bekliyor"} · {g.last_seen ? "Son bağlantı " + new Date(g.last_seen).toLocaleString("tr-TR") : "Henüz bağlanmadı"}</small></div>
        {canManage && !editor && <button type="button" aria-label={g.name + " adını düzenle"} onClick={() => edit({ kind: "gateway", gateway: g })}>Adı düzenle</button>}
      </div>)}
      {canManage && !editor && <button type="button" onClick={() => edit({ kind: "gateway" })}>Floemway ekle</button>}
      {canManage && <>
        <h3>SQL kaynakları</h3>
        {!data.sources.length && <p className="hint">{registered.length ? "Henüz SQL bağlantısı yok." : "SQL kaynağı eklemek için Floemway kaydını müşteri sunucusunda tamamlayın."}</p>}
        {data.sources.map(s => <div className="gateway-item" key={s.id}><div><strong>{s.server} / {s.database}</strong>
          <small>{s.username} · {s.gateway_name}</small></div>
          {!editor && <button type="button" aria-label={s.server + " / " + s.database + " bağlantısını düzenle"} onClick={() => edit({ kind: "source", source: s })}>Düzenle</button>}
        </div>)}
        {!editor && <button type="button" disabled={!registered.length} onClick={() => edit({ kind: "source" })}>SQL bağlantısı ekle</button>}
      </>}
      {editor && <form className="form gateway-editor" onSubmit={save}>
        <fieldset disabled={saving}>
        <legend>{editor.kind === "gateway" ? "Floemway kaydı" : "SQL bağlantısı"}</legend>
        {editor.kind === "gateway" ? <label>Floemway adı<input name="name" autoFocus defaultValue={editor.gateway?.name} required maxLength={120} pattern={".*\\S.*"} /></label> : <>
          <label>Floemway<select name="gateway" defaultValue={source?.gateway_id ?? registered[0]?.id} required>
            {registered.map(g => <option value={g.id} key={g.id}>{g.name}</option>)}</select></label>
          <label>SQL sunucusu<input autoFocus name="server" defaultValue={source?.server} required maxLength={255} /></label>
          <label>Veritabanı<input name="database" defaultValue={source?.database} required maxLength={255} /></label>
          <label>SQL kullanıcısı<input name="username" defaultValue={source?.username} required maxLength={254} /></label>
          <label>SQL parolası<input name="password" type="password" autoComplete="new-password" required={!source} maxLength={500} /></label>
          {source && <small>Parolayı boş bırakırsan kayıtlı parola korunur. Floemway, sunucu veya kullanıcı değişirse parolayı tekrar gir. Sunucu veya veritabanı değiştiğinde yayımlanmış modelin kaynağını da kontrol et.</small>}
        </>}
        <div className="gateway-actions"><button className="primary" type="submit">{saving ? "Kaydediliyor…" : "Kaydet"}</button>
          <button type="button" onClick={() => edit(null)}>Vazgeç</button></div>
        </fieldset>
      </form>}
      <h3>Yayımlanmış model bağlantıları</h3>
      {!data.status.length && <p className="hint">Yayımlanmış model kaynağı yok.</p>}
      {data.status.map(s => <div className="gateway-item" key={s.dataset_id + "/" + s.source_key}><div><strong>{s.dataset_name}</strong>
          <small>{s.server} / {s.database} · {s.gateway_supported === false ? "Floemway yenilemesi desteklenmiyor" :
            s.ready ? "Eşlendi · " + s.gateway_name : "Eşleme bekliyor"}</small></div></div>)}
      {!canManage && <p className="hint">Düzenleme yetkisi çalışma alanı yöneticileri ve üyelerindedir.</p>}
    </>}
  </section>;
}
