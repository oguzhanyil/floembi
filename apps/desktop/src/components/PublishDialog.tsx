import type { GatewayInfo, PublishResult, PublishSession, WorkspaceInfo } from "@floem/client";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { toUiError, useClient, type UiError } from "../api";
import { useDocument } from "../document";
import { ErrorBox } from "./ErrorBox";
import { GatewaySettings } from "./GatewaySettings";

const CAN_PUBLISH = new Set(["admin", "member", "contributor"]);

/** Power BI Desktop'taki "Yayımla": floembi.app'te oturum aç, çalışma alanı seç, yükle. */
export function PublishDialog({ mode, onClose }: {
  mode: "publish" | "settings"; onClose: () => void;
}) {
  const [manageFromPublish, setManageFromPublish] = useState(false);
  const settings = mode === "settings" || manageFromPublish;
  const title = settings ? "Floemway ayarları" : "floembi.app'te yayımla";
  const client = useClient();
  const { doc, save } = useDocument();
  const [session, setSession] = useState<PublishSession | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceInfo[] | null>(null);
  const [server, setServer] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [picked, setPicked] = useState<number | null>(null);
  const [workspaceName, setWorkspaceName] = useState("");
  const [gateways, setGateways] = useState<GatewayInfo[]>([]);
  const [gatewayId, setGatewayId] = useState<number | null>(null);
  const [busy, setBusy] = useState<null | "login" | "publish" | "save" | "workspace">(null);
  const [error, setError] = useState<UiError | null>(null);
  const [result, setResult] = useState<PublishResult | null>(null);
  const [savingSettings, setSavingSettings] = useState(false);

  useEffect(() => {
    client
      .publishSession()
      .then(async (s) => {
        setSession(s);
        setServer(s.server_url);
        setEmail(s.email);
        if (s.logged_in) setWorkspaces(await client.publishWorkspaces());
      })
      .catch((e) => setError(toUiError(e)));
  }, [client]);

  useEffect(() => {
    if (workspaces && picked === null) {
      const preferred = settings ? workspaces.find(w => ["admin", "member"].includes(w.role)) ?? workspaces[0]
        : workspaces.find(w => CAN_PUBLISH.has(w.role));
      setPicked(preferred?.id ?? null);
    }
  }, [workspaces, picked, settings]);

  useEffect(() => {
    if (settings || picked === null || !session?.logged_in) return;
    let active = true;
    setGateways([]);
    setGatewayId(null);
    client.publishGateways(picked).then((items) => {
      if (!active) return;
      const registered = items.filter((g) => g.registered);
      setGateways(registered);
      setGatewayId(registered.length === 1 ? registered[0].id : null);
    }).catch((e) => { if (active) setError(toUiError(e)); });
    return () => { active = false; };
  }, [client, picked, session?.logged_in, settings]);

  const needsSave = !doc?.path || doc.dirty;

  async function login(e: FormEvent) {
    e.preventDefault();
    setBusy("login");
    setError(null);
    try {
      const r = await client.publishLogin(server, email, password);
      setSession(r);
      setWorkspaces(r.workspaces);
      setPassword("");
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusy(null);
    }
  }

  async function logout() {
    setSession(await client.publishLogout());
    setWorkspaces(null);
    setPicked(null);
    setWorkspaceName("");
  }

  async function doSave() {
    setBusy("save");
    try {
      await save();
    } finally {
      setBusy(null);
    }
  }

  const showPublishError = useCallback((err: unknown) => {
    const ui = toUiError(err);
    setError(ui);
    if (ui.code === "publish_unauthorized") {
      setSession((s) => (s ? { ...s, logged_in: false, user: null } : s));
      setWorkspaces(null);
      setPicked(null);
    }
  }, []);

  async function createWorkspace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = workspaceName.trim();
    if (!name) return;
    setBusy("workspace");
    setError(null);
    try {
      const workspace = await client.publishCreateWorkspace(name);
      setWorkspaces((current) => [...(current ?? []), workspace]);
      setPicked(workspace.id);
      setWorkspaceName("");
    } catch (err) {
      showPublishError(err);
    } finally {
      setBusy(null);
    }
  }

  async function publish() {
    if (picked === null) return;
    setBusy("publish");
    setError(null);
    try {
      setResult(await client.publish(picked, gatewayId));
    } catch (err) {
      showPublishError(err);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="modal-backdrop" onKeyDown={(e) => e.key === "Escape" && !busy && !savingSettings && onClose()}>
      <div className={`modal publish-dialog${settings ? " gateway-dialog" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <header className="modal-head">
          <h2>{title}</h2>
          <button className="link" onClick={onClose} aria-label="Kapat" disabled={!!busy || savingSettings}>
            ✕
          </button>
        </header>
        <div className="modal-body form">
          {result && !settings ? (
            <div className="publish-done">
              <p className="ok-big">✓ Başarılı</p>
              <p>
                <strong>{result.name}</strong> floembi.app'te yayımlandı
                {result.replaced ? ` (mevcut rapor değiştirildi, sürüm ${result.version})` : ""}.
              </p>
              <a className="button primary" href={result.url} target="_blank" rel="noreferrer">
                Raporu floembi.app'te aç
              </a>
              <p className="hint">{result.url}</p>
              {result.gateway_sync.status !== "not_needed" && (
                <p className={result.gateway_sync.status === "ready" ? "ok-text" : "warn-text"} role="status">
                  {result.gateway_sync.message} ({result.gateway_sync.synced}/{result.gateway_sync.total})
                </p>
              )}
            </div>
          ) : needsSave && !settings ? (
            <>
              <p>Yayımlamadan önce raporu kaydetmeniz gerekiyor (yayımlanan, diske kaydedilmiş dosyadır).</p>
              <div>
                <button className="primary" onClick={doSave} disabled={!!busy}>
                  {busy === "save" ? "Kaydediliyor…" : "Kaydet"}
                </button>
              </div>
            </>
          ) : !session ? (
            <p className="muted">Yükleniyor…</p>
          ) : !session.logged_in || !workspaces ? (
            <form className="form" onSubmit={login}>
              <label>
                Sunucu
                <input type="text" value={server} onChange={(e) => setServer(e.target.value)} required />
              </label>
              <label>
                E-posta
                <input type="text" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
              </label>
              <label>
                Şifre
                <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
              </label>
              <div>
                <button className="primary" disabled={!!busy}>
                  {busy === "login" ? "Oturum açılıyor…" : "Oturum aç"}
                </button>
              </div>
            </form>
          ) : (
            <>
              <p className="muted">
                {session.user?.name} ({session.user?.email}) ·{" "}
                <button className="link inline-link" onClick={logout} disabled={!!busy || savingSettings}>
                  Farklı hesap
                </button>
              </p>
              {settings ? <>
                <label>Çalışma alanı
                  <select value={picked ?? ""} disabled={savingSettings || !workspaces.length}
                    onChange={e => { setError(null); setPicked(Number(e.target.value)); }}>
                    {!workspaces.length && <option value="">Çalışma alanı yok</option>}
                    {workspaces.map(w => <option key={w.id} value={w.id}>{w.name} · {w.role_label}</option>)}
                  </select>
                </label>
                {picked !== null && <GatewaySettings key={picked} workspaceId={picked}
                  canManage={workspaces.some(w => w.id === picked && ["admin", "member"].includes(w.role))}
                  onUnauthorized={showPublishError} onSaving={setSavingSettings} />}
              </> : <>
              <p>
                <strong>{doc?.name}</strong> için bir hedef seçin:
              </p>
              {workspaces.length === 0 && <p className="hint warn">Üye olduğunuz bir çalışma alanı yok.</p>}
              <div className="ws-list">
                {workspaces.map((w) => {
                  const allowed = CAN_PUBLISH.has(w.role);
                  return (
                    <label key={w.id} className={`ws-item ${allowed ? "" : "disabled"}`}>
                      <input type="radio" name="ws" checked={picked === w.id} disabled={!allowed || !!busy} onChange={() => setPicked(w.id)} />
                      <span>
                        <strong>{w.name}</strong>
                        <span className="muted"> · {w.role_label}{allowed ? "" : " (yayımlama yetkisi yok)"}</span>
                      </span>
                    </label>
                  );
                })}
              </div>
              {session.user?.is_admin && (
                <form className="form" onSubmit={createWorkspace}>
                  <label>
                    Yeni çalışma alanı adı
                    <input value={workspaceName} onChange={(e) => setWorkspaceName(e.target.value)} maxLength={120} required disabled={!!busy} />
                  </label>
                  <div>
                    <button disabled={!!busy || !workspaceName.trim()}>
                      {busy === "workspace" ? "Oluşturuluyor…" : "Çalışma alanı oluştur"}
                    </button>
                  </div>
                </form>
              )}
              {picked !== null && <div className="form">
                <h3>Floemway</h3>
                <button type="button" className="link inline-link" onClick={() => { setError(null); setManageFromPublish(true); }}>Floemway ayarları</button>
                {gateways.length === 0 ? <p className="hint">Kayıtlı Floemway yok. Rapor yayımlanır; kaynak bağlantıları Floemway kaydından sonra bekler.</p> :
                  gateways.length === 1 ? <p className="hint">Bağlantılar {gateways[0].name} ile otomatik eşlenecek.</p> :
                    <label>Bağlantıları kullanacak Floemway
                      <select value={gatewayId ?? ""} onChange={(e) => setGatewayId(Number(e.target.value) || null)}>
                        <option value="">Seçin</option>
                        {gateways.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
                      </select>
                    </label>}
              </div>}
              </>}
            </>
          )}
          {error && <ErrorBox error={error} onClose={() => setError(null)} />}
        </div>
        <footer className="modal-foot">
          {manageFromPublish && <button disabled={!!busy || savingSettings} onClick={() => {
            if (!workspaces?.some(w => w.id === picked && CAN_PUBLISH.has(w.role))) setPicked(null);
            setError(null);
            setManageFromPublish(false);
          }}>Yayına dön</button>}
          {!settings && !result && session?.logged_in && workspaces && !needsSave && (
            <button className="primary" onClick={publish} disabled={picked === null || !!busy}>
              {busy === "publish" ? "Yayımlanıyor…" : "Yayımla"}
            </button>
          )}
          <button onClick={onClose} disabled={!!busy || savingSettings}>
            {settings || result ? "Kapat" : "İptal"}
          </button>
        </footer>
      </div>
    </div>
  );
}
