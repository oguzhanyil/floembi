import { ModalBackdrop } from "@floem/designer/src/ModalBackdrop";
import type { GatewayInfo, PreparedDataset, PreparedPublishResult, PublishAppView, PublishResult, PublishSession, WorkspaceInfo } from "@floem/client";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { toUiError, useClient, type UiError } from "../api";
import { useDocument } from "../document";
import { ErrorBox } from "./ErrorBox";
import { GatewaySettings } from "./GatewaySettings";
import { SemanticPublishForm } from "./SemanticPublishForm";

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
  const [target, setTarget] = useState<{ wid: number; name: string; version: number; id?: number }>();
  const [targetCheck, setTargetCheck] = useState(0);
  const [busy, setBusy] = useState<null | "login" | "publish" | "save" | "workspace">(null);
  const [error, setError] = useState<UiError | null>(null);
  const [result, setResult] = useState<PublishResult | null>(null);
  const [savingSettings, setSavingSettings] = useState(false);
  const [kind, setKind] = useState("report");
  const dataOnly = kind === "prepared";
  const [linkedResult, setLinkedResult] = useState<{ url: string; name: string; version: number } | null>(null);
  const [preparedResult, setPreparedResult] = useState<PreparedPublishResult | null>(null);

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
    if (settings || kind !== "report" || picked === null || !session?.logged_in) return;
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
  }, [client, picked, session?.logged_in, settings, kind]);

  const reportName = doc?.name ?? "";
  useEffect(() => {
    if (picked === null || !session?.logged_in || settings || kind !== "report") return;
    let active = true;
    setTarget(undefined);
    client.reportTargets(picked).then(items => {
      const item = items.find(r => r.name === reportName);
      if (active) setTarget({ wid: picked, name: reportName, version: item?.version ?? 0, id: item?.id });
    }).catch(e => { if (active) setError(toUiError(e)); });
    return () => { active = false; };
  }, [client, picked, reportName, settings, kind, session, targetCheck]);
  const targetReady = target && target.wid === picked && target.name === reportName;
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
      if (!targetReady) return;
      setResult(await client.publish(picked, gatewayId, target.version));
    } catch (err) {
      showPublishError(err);
    } finally {
      setBusy(null);
    }
  }

  return (
    <ModalBackdrop className="modal-backdrop" onKeyDown={(e) => e.key === "Escape" && !busy && !savingSettings && onClose()}>
      <div className={`modal publish-dialog${settings ? " gateway-dialog" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <header className="modal-head">
          <h2>{title}</h2>
          <button className="link" onClick={onClose} aria-label="Kapat" disabled={!!busy || savingSettings}>
            ✕
          </button>
        </header>
        <div className="modal-body form">
          {!settings && !result && !preparedResult && !linkedResult && <label>Yayın türü
            <select disabled={!!busy} value={kind} onChange={e => {
              setKind(e.target.value); setError(null);
            }}>
              <option value="report">Rapor ve anlam modeli</option>
              <option value="prepared">Yalnız veri kümesini yayımla</option>
              <option value="linked">Hazırlanmış veriye bağlı rapor yayımla</option>
            </select>
          </label>}
          {linkedResult ? <div className="publish-done" role="status">
            <p>{linkedResult.name} yayımlandı · Rapor sürümü {linkedResult.version}</p>
            <a className="button primary" href={linkedResult.url} target="_blank" rel="noreferrer">Raporu aç</a>
          </div> : preparedResult ? <div className="publish-done" role="status">
            <p><strong>{preparedResult.name}</strong> yayımlandı · Sürüm {preparedResult.version}</p>
            {preparedResult.quality_status === "warning" && <p role="status">Kalite uyarısı var. Ayrıntıları veri kümesinin çalışma geçmişinde görebilirsiniz.</p>}
            <a className="button primary" href={preparedResult.url} target="_blank" rel="noreferrer">Veri kümesini aç</a>
          </div> : result && !settings ? (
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
              {picked !== null && <AppPublishForm workspaceId={picked} reportId={result.report_id} reportName={result.name} />}
            </div>
          ) : needsSave && !settings && kind === "report" ? (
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
              {picked !== null && dataOnly && <PreparedForm key={picked} workspace={picked} initialName={doc?.name ?? ""}
                busy={!!busy} onBusy={value => setBusy(value ? "publish" : null)}
                onResult={setPreparedResult} onError={showPublishError} />}
              {picked !== null && kind === "linked" && <SemanticPublishForm key={picked} wid={picked}
                name={doc?.name ?? ""} revision={doc?.revision ?? 0} busy={!!busy}
                onBusy={value => { if (value) setError(null); setBusy(value ? "publish" : null); }}
                onError={showPublishError} onDone={setLinkedResult} />}
              {picked !== null && kind === "report" && <div className="form">
                {targetReady && target.version > 0 && <p>Bu yayın <a href={`${session.server_url}/reports/${target.id}`} target="_blank" rel="noreferrer">raporun v{target.version} sürümünü</a> değiştirecek.</p>}
                <button type="button" onClick={() => { setTarget(undefined); setTargetCheck(n => n + 1); }}>Hedef sürümü yeniden oku</button>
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
          {!settings && kind === "report" && !result && session?.logged_in && workspaces && !needsSave && (
            <button className="primary" onClick={publish} disabled={!targetReady || !!busy}>
              {busy === "publish" ? "Yayımlanıyor…" : "Yayımla"}
            </button>
          )}
          <button onClick={onClose} disabled={!!busy || savingSettings}>
            {settings || result || preparedResult || linkedResult ? "Kapat" : "İptal"}
          </button>
        </footer>
      </div>
    </ModalBackdrop>
  );
}

function PreparedForm({ workspace, initialName, busy, onBusy, onResult, onError }: {
  workspace: number; initialName: string; busy: boolean; onBusy(value: boolean): void;
  onResult(value: PreparedPublishResult): void; onError(e: unknown): void;
}) {
  const client = useClient();
  const [items, setItems] = useState<PreparedDataset[] | null>(null);
  const [id, setId] = useState("");
  const [name, setName] = useState(initialName);
  const [description, setDescription] = useState("");
  useEffect(() => {
    let active = true;
    client.preparedTargets(workspace).then(list => { if (active) setItems(list); })
      .catch(e => { if (active) onError(e); });
    return () => { active = false; };
  }, [client, workspace, onError]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    onBusy(true);
    try {
      onResult(await client.publishPrepared(workspace, { dataset_id: id || null, name: name.trim(), description }));
    } catch (e) { onError(e); }
    finally { onBusy(false); }
  }
  return <form className="form" onSubmit={submit}>
    <label>Veri kümesi
      <select disabled={busy || !items} value={id} onChange={e => {
        const target = items?.find(item => item.id === e.target.value);
        setId(e.target.value); setName(target?.name ?? initialName); setDescription(target?.description ?? "");
      }}>
        <option value="">Yeni veri kümesi oluştur</option>
        {items?.map(item => <option value={item.id} key={item.id}>{item.name} · {item.owner} · v{item.version} · {item.id.slice(0, 8)}</option>)}
      </select>
    </label>
    <label>Ad<input required maxLength={200} value={name} disabled={busy} onChange={e => setName(e.target.value)} /></label>
    <label>Açıklama<textarea maxLength={2000} value={description} disabled={busy} onChange={e => setDescription(e.target.value)} /></label>
    <button className="primary" disabled={busy || !items || !name.trim()}>
      {busy ? "Yayımlanıyor…" : id ? "Yeni sürümü yayımla" : "Veri kümesini yayımla"}
    </button>
  </form>;
}

/** Yayımlanan raporu çalışma alanının uygulamasına ekler (Power BI "Uygulamayı güncelle"). Raporda Floem.ai uygulaması
 *  varsa ad ve açıklama giriş sayfasından önerilir; uygulamadaki diğer raporlar korunur. */
function AppPublishForm({ workspaceId, reportId, reportName }: { workspaceId: number; reportId: number; reportName: string }) {
  const client = useClient();
  const [view, setView] = useState<PublishAppView | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<UiError | null>(null);

  useEffect(() => {
    let active = true;
    client.publishApp(workspaceId).then((v) => {
      if (!active) return;
      setView(v);
      setName(v.app?.name ?? v.suggested?.name ?? reportName);
      setDescription(v.app?.description ?? v.suggested?.description ?? "");
    }).catch((e) => { if (active) setError(toUiError(e)); });
    return () => { active = false; };
  }, [client, workspaceId, reportName]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError(null);
    try {
      setView(await client.savePublishApp(workspaceId, { report_id: reportId, name: name.trim(), description: description.trim() || null }));
      setDone(true);
    } catch (e) {
      setError(toUiError(e));
    } finally {
      setBusy(false);
    }
  }

  const included = !!view?.items.some((i) => i.report_id === reportId);
  return <section className="publish-app" aria-label="Uygulama">
    <h3>Uygulama</h3>
    {error && <ErrorBox error={error} />}
    {!view ? !error && <p className="muted">Uygulama bilgisi alınıyor…</p> : done && view.app ? <>
      <p className="ok-text" role="status">✓ {view.app.name} uygulaması yayımlandı · Sürüm {view.app.version} · {view.items.length} rapor</p>
      {view.url && <a className="button" href={view.url} target="_blank" rel="noreferrer">Uygulamayı aç</a>}
    </> : <form className="form" onSubmit={submit}>
      <p className="hint">{view.app
        ? included ? `Rapor “${view.app.name}” uygulamasında. Güncellerseniz izleyiciler bu sürümü görür.`
          : `Rapor “${view.app.name}” uygulamasına eklenir; uygulamadaki ${view.items.length} rapor korunur.`
        : "Bu çalışma alanında henüz uygulama yok; bu raporla oluşturulur."}
        {view.suggested && !view.app ? " Ad ve açıklama raporun Floem.ai giriş sayfasından alındı." : ""}</p>
      <label>Uygulama adı<input required maxLength={120} value={name} disabled={busy} onChange={(e) => setName(e.target.value)} /></label>
      <label>Açıklama<textarea maxLength={500} value={description} disabled={busy} onChange={(e) => setDescription(e.target.value)} /></label>
      <div><button className="primary" disabled={busy || !name.trim()}>
        {busy ? "Yayımlanıyor…" : view.app ? included ? "Uygulamayı güncelle" : "Uygulamaya ekle" : "Uygulama oluştur"}</button></div>
    </form>}
  </section>;
}
