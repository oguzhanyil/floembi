import { FloemIcon } from "@floem/report/src/FloemIcon";
import type { ReportSelection } from "@floem/client";
import { AssistantEntry } from "./AssistantEntry";
import { CatalogRemoval, removalVerb, type RemovalTarget } from "./CatalogRemoval";
import { FloemDownloadButton } from "./FloemDownload";
import brandLogo from "../../../branding/floemdata-horizontal-dark.png";

import { StudioNavigation, type StudioNavItem } from "@floem/designer/src/StudioNavigation";
import { Badge, Empty } from "./Studio";
import { ApplicationThemeControl } from "@floem/report";
import {
  FloemApiError, type DatasetBindings, type DatasetDetails, type GatewaySource, type GatewaySourceStatus, type RefreshRun,
  type PublishedReport, type RefreshSchedule, type SharedReport, type VisualQuery, type WorkspaceContent,
} from "@floem/client";
import { InboxPage, ShareDialog } from "./share";
import { InvitePage, MailSettingsPage, UsersPage } from "./admin";
import { SecurityPage } from "./security";
import { PreparedPage } from "./prepared";
import { ModelLauncher, ModelSecurityGrant } from "./ModelLauncher";
import { AppSetupPage, AppTiles, AppViewerPage, AppsPage } from "./apps";
import type { AppListItem } from "@floem/client";
import { PagedViewer, ReportViewer } from "@floem/report";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, SessionProvider, navigate, useLive, usePath, useSession } from "./session";

const EmbedViewer = lazy(() => import("./EmbedViewer"));
const ReportEditor = lazy(() => import("./ReportEditor"));
const Explore = lazy(() => import("./Explore"));
const Forecasts = lazy(() => import("./Forecasts"));
const DeveloperAccess = lazy(() => import("./DeveloperAccess"));
const ModelEditor = lazy(() => import("./ModelEditor"));
const DataCenterPage = lazy(() => import("./DataCenter"));

export function App() {
  if (window.location.pathname.startsWith("/embed/")) return <Suspense fallback="Rapor yükleniyor…"><EmbedViewer /></Suspense>;
  return (
    <SessionProvider>
      <Router />
    </SessionProvider>
  );
}

interface UiError {
  status?: number;
  message: string;
  detail?: string;
}

function toUiError(e: unknown): UiError {
  if (e instanceof FloemApiError && e.status < 500) return { status: e.status, message: e.message, detail: e.detail };
  return { message: "İşlem tamamlanamadı. Bağlantıyı kontrol edip tekrar deneyin." };
}

const dateFmt = new Intl.DateTimeFormat("tr-TR", { dateStyle: "medium", timeStyle: "short" });
const when = (iso: string) => dateFmt.format(new Date(iso));

function ErrorPanel({ error }: { error: UiError }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="error-box" role="alert">
      <strong>{error.status === 403 ? "Yetkiniz yok: " : ""}{error.message}</strong>
      {error.detail && (
        <>
          <button className="link" onClick={() => setOpen(!open)}>
            {open ? "Ayrıntıları gizle" : "Ayrıntılar"}
          </button>
          {open && <pre>{error.detail}</pre>}
        </>
      )}
    </div>
  );
}

function Router() {
  const { user, isAdmin } = useSession();
  const path = usePath();
  const invite = /^\/invite\/([A-Za-z0-9_-]+)$/.exec(path);
  if (invite) return <InvitePage token={invite[1]} key={invite[1]} />;   // oturumsuz açılır
  if (!user) return <Login />;
  let page = <Home />;
  let m: RegExpExecArray | null;
  if ((m = /^\/report-drafts\/([a-f0-9]{32})$/.exec(path))) page = <Suspense fallback="Editör yükleniyor…"><ReportEditor id={m[1]} key={m[1]} /></Suspense>;
  else if ((m = /^\/model-drafts\/([a-f0-9]{32})$/.exec(path))) page = <Suspense fallback="Model yükleniyor…"><ModelEditor id={m[1]} key={m[1]} /></Suspense>;
  else if ((m = /^\/reports\/(\d+)/.exec(path))) page = <ReportPage id={Number(m[1])} key={m[1]} />;
  else if ((m = /^\/workspaces\/(\d+)\/explore(?:\/(\d+)(?:\/(\d+))?)?$/.exec(path))) page = <Suspense fallback="Keşfet yükleniyor…"><Explore key={path} wid={Number(m[1])} initial={Number(m[2]) || undefined} report={Number(m[3]) || undefined} /></Suspense>;
  else if ((m = /^\/workspaces\/(\d+)\/forecasts(?:\/([a-f0-9]{32}))?$/.exec(path))) page = <Suspense fallback="FLoemML yükleniyor…"><Forecasts wid={Number(m[1])} initialId={m[2]} key={path} /></Suspense>;
  else if ((m = /^\/workspaces\/(\d+)\/developer$/.exec(path))) page = <Suspense fallback="Servis erişimi yükleniyor…"><DeveloperAccess wid={Number(m[1])} key={m[1]} /></Suspense>;
  else if (path === "/apps") page = <AppsPage />;
  else if ((m = /^\/prepared-datasets\/([a-f0-9]{32})(?:\/versions\/(\d+))?$/.exec(path))) page = <PreparedPage id={m[1]} initialVersion={m[2]?Number(m[2]):undefined} key={path} />;
  else if ((m = /^\/apps\/(\d+)(?:\/(\d+))?$/.exec(path))) {
    return <Shell><AppViewerPage id={Number(m[1])} itemId={m[2] ? Number(m[2]) : null} key={m[1]} /></Shell>;
  }
  else if ((m = /^\/workspaces\/(\d+)\/app$/.exec(path))) page = <AppSetupPage workspaceId={Number(m[1])} key={m[1]} />;
  else if ((m = /^\/datasets\/(\d+)\/security$/.exec(path))) page = <SecurityPage id={Number(m[1])} key={m[1]} />;
  else if ((m = /^\/datasets\/(\d+)\/refresh$/.exec(path))) page = <DatasetRefreshPage id={Number(m[1])} key={m[1]} />;
  else if ((m = /^\/datasets\/(\d+)\/history$/.exec(path))) page = <HistoryPage id={Number(m[1])} key={m[1]} />;
  else if ((m = /^\/workspaces\/(\d+)\/gateways$/.exec(path))) page = <GatewayPage id={Number(m[1])} key={m[1]} />;
  else if ((m = /^\/workspaces\/(\d+)/.exec(path))) page = <WorkspacePage id={Number(m[1])} key={m[1]} />;
  else if (path === "/inbox") page = <InboxPage />;
  else if (path === "/admin/mail" && isAdmin) page = <MailSettingsPage />;
  else if (path === "/admin/users" && isAdmin) page = <UsersPage />;
  else if (path === "/admin/data-center" && isAdmin) page = <Suspense fallback="Veri Merkezi yükleniyor…"><DataCenterPage /></Suspense>;
  return <Shell>{page}</Shell>;
}

// ------------------------------------------------------------------ giriş
function Login() {
  const { login } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<UiError | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <form className="login-card" onSubmit={submit}>
        <div className="brand-lg"><img src={brandLogo} alt="FloemData" /></div><ApplicationThemeControl />
        <h1>Oturum açın</h1>
        <label>
          E-posta
          <input type="email" autoComplete="username" value={email} aria-invalid={error?.status === 401 || undefined} aria-describedby={error ? "login-error" : undefined} onChange={(e) => { setEmail(e.target.value); setError(null); }} required />
        </label>
        <label>
          Şifre
          <input type="password" autoComplete="current-password" value={password} aria-invalid={error?.status === 401 || undefined} aria-describedby={error ? "login-error" : undefined} onChange={(e) => { setPassword(e.target.value); setError(null); }} required />
        </label>
        {error && <div id="login-error"><ErrorPanel error={error} /></div>}
        <button className="primary" disabled={busy}>
          {busy ? "Giriş yapılıyor…" : "Oturum aç"}
        </button>
      </form>
    </div>
  );
}

// ------------------------------------------------------------------ kabuk
function Shell({ children }: { children: React.ReactNode }) {
  const { user, workspaces, logout, mailMode, isAdmin } = useSession();
  const path = usePath();
  function item(href: string, label: string, icon: StudioNavItem["icon"], group?: string): StudioNavItem {
    return { id: href, href, label, icon, group, current: path === href || (href !== "/" && path.startsWith(href + "/")) };
  }
  const items = [item("/", "Giriş", "home"), item("/apps", "Uygulamalar", "apps"),
    ...(mailMode === "outbox" ? [item("/inbox", "Gelen e-postalar", "inbox")] : []),
    ...workspaces.map(w => item(`/workspaces/${w.id}`, w.name, "workspace", "Çalışma alanları")),
    ...(isAdmin ? [item("/admin/data-center", "Veri Merkezi", "dataset", "Yönetim"), item("/admin/users", "Kullanıcılar", "users", "Yönetim"),
      item("/admin/mail", "E-posta sunucusu", "settings", "Yönetim")] : [])];
  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand"><img src={brandLogo} alt="FloemData" /></Link>
        <span className="spacer" />
        <ApplicationThemeControl /><span className="who">{user?.name} · {user?.email}</span>
        <button className="link light" onClick={logout}>Çıkış</button>
      </header>
      <StudioNavigation label="Gezinti" storageKey="floem.web.nav.compact" items={items} onSelect={navigate}/>
      <main className="content">{children}</main>
    </div>
  );
}

// ------------------------------------------------------------------ giriş sayfası
function Home() {
  const { client, guard, workspaces, isAdmin, reload } = useSession();
  const [workspaceSearch,setWorkspaceSearch]=useState(""), [createOpen,setCreateOpen]=useState(false);
  const [workspaceName, setWorkspaceName] = useState("");
  const [creatingWorkspace, setCreatingWorkspace] = useState(false);
  const [shared, setShared] = useState<SharedReport[] | null>(null);
  const [apps, setApps] = useState<AppListItem[]>([]);
  const [error, setError] = useState<UiError | null>(null);
  useEffect(() => {
    guard(client.sharedWithMe()).then(setShared).catch((e) => setError(toUiError(e)));
    guard(client.apps()).then(setApps).catch((e) => setError(toUiError(e)));
  }, [client, guard]);
  async function createWorkspace(event: FormEvent) {
    event.preventDefault();
    setCreatingWorkspace(true);
    setError(null);
    try {
      const workspace = await guard(client.createWorkspace(workspaceName.trim()));
      reload();
      navigate(`/workspaces/${workspace.id}`);
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setCreatingWorkspace(false);
    }
  }

  return (
    <div className="page-wrap">
      <h1>Çalışma alanlarım</h1>
      <div className="studio-toolbar"><label>Çalışma alanı ara<input type="search" value={workspaceSearch} onChange={e=>setWorkspaceSearch(e.target.value)}/></label>
        {isAdmin && <button className="primary" aria-expanded={createOpen} onClick={()=>setCreateOpen(v=>!v)}>Çalışma alanı oluştur</button>}</div>
      {error && <ErrorPanel error={error} />}
      {isAdmin && createOpen && (
        <form className="form-card" onSubmit={createWorkspace}>
          <label>
            Yeni çalışma alanı adı
            <input required maxLength={120} value={workspaceName} onChange={(e) => setWorkspaceName(e.target.value)} />
          </label>
          <div className="form-actions">
            <button className="primary" disabled={creatingWorkspace || !workspaceName.trim()}>Oluştur</button>
          </div>
        </form>
      )}
      {workspaces.length === 0 ? (
        <p className="muted small">
          Size açılan uygulamalar ve raporlar yukarıda görünür. Raporları hazırlayıp yayımlamak için bir çalışma
          alanına üye olmanız gerekir; bunu sistem yöneticiniz verir.
        </p>
      ) : (
      <section>
        <h2>Üyesi olduğum alanlar</h2>
        {!workspaces.some(w=>w.name.toLocaleLowerCase("tr").includes(workspaceSearch.trim().toLocaleLowerCase("tr"))) && <Empty>Eşleşen çalışma alanı yok.</Empty>}
        <div className="tiles">
          {workspaces.filter(w=>w.name.toLocaleLowerCase("tr").includes(workspaceSearch.trim().toLocaleLowerCase("tr"))).map((w) => (
            <Link key={w.id} to={`/workspaces/${w.id}`} className="tile">
              <strong>{w.name}</strong>
              <span className="muted">Rolünüz: {w.role_label}</span>
            </Link>
          ))}
        </div>
      </section>
      )}
      {apps.length > 0 && (
        <section>
          <h2>Uygulamalar</h2>
          <AppTiles apps={apps} />
        </section>
      )}
      <section>
        <h2>Benimle paylaşılanlar</h2>
        {shared && shared.length === 0 && <p className="muted">Henüz sizinle paylaşılan bir rapor yok.</p>}
        {shared && shared.length > 0 && (
          <table className="items">
            <thead>
              <tr><th>Ad</th><th>Çalışma alanı</th><th>Paylaşan</th><th>Son yayımlama</th></tr>
            </thead>
            <tbody>
              {shared.map((r) => (
                <tr key={r.id} onClick={() => navigate(`/reports/${r.id}`)}>
                  <td><FloemIcon name="report"/> <Link to={`/reports/${r.id}`}>{r.name}</Link></td>
                  <td>{r.workspace}</td>
                  <td>{r.shared_by}</td>
                  <td>{when(r.published_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ çalışma alanı
function WorkspaceManagement({ children,label="Yönetim" }: { children: ReactNode;label?:string }) {
  const menu = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const closeOutside = (event: PointerEvent) => {
      const el = menu.current;
      if (el?.open && event.target instanceof Node && !el.contains(event.target)) el.open = false;
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, []);
  return <details ref={menu} className={"studio-admin"+(label==="Oluştur"?" studio-create":"")}
    onBlur={e => {
      if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false;
    }}
    onKeyDown={e => {
      if (e.key === "Escape" && e.currentTarget.open) {
        e.preventDefault();
        e.currentTarget.open = false;
        e.currentTarget.querySelector("summary")?.focus();
      }
    }}>
    <summary className="button"><FloemIcon name={label==="Oluştur"?"add":"settings"}/>{label}</summary>
    <div className="studio-admin-panel" onClick={e=>{if((e.target as Element).closest("button,a") && menu.current)menu.current.open=false;}}>{children}</div>
  </details>;
}

function WorkspacePage({ id }: { id: number }) {
  const [search,setSearch]=useState(""),[kind,setKind]=useState(""),[status,setStatus]=useState(""),[sort,setSort]=useState("name");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [owner, setOwner] = useState("");
  const [removal,setRemoval]=useState<RemovalTarget|null>(null);
  const [detail,setDetail]=useState("");
  const [creatingReport, setCreatingReport] = useState(false);
  const [creatingModel, setCreatingModel] = useState(false);
  const [securityOpen, setSecurityOpen] = useState(false);
  const [model, setModel] = useState(0);
  const [name, setName] = useState("");
  const [creatingDraft, setCreatingDraft] = useState(false);
  const { client, guard, isAdmin, reload } = useSession();
  const [data, setData] = useState<WorkspaceContent | null>(null);
  const [error, setError] = useState<UiError | null>(null);
  const [deleting, setDeleting] = useState(false);
  useEffect(() => {
    let current = true;
    setData(null); setError(null);
    guard(client.content(id)).then(d => { if (current) setData(d); }).catch(e => { if (current) setError(toUiError(e)); });
    return () => { current = false; };
  }, [client, guard, id]);

  async function removeWorkspace(name: string) {
    if (!window.confirm(`“${name}” çalışma alanı silinsin mi? Bu işlem raporları, anlam modellerini, uygulamayı ve erişim izinlerini de kaldırır.`)) return;
    setDeleting(true);
    setError(null);
    try {
      await guard(client.deleteWorkspace(id));
      reload();
      navigate("/");
    } catch (e) {
      setError(toUiError(e));
    } finally {
      setDeleting(false);
    }
  }

  if (!data && error) return <div className="page-wrap"><ErrorPanel error={error} /></div>;
  if (!data) return <div className="page-wrap muted">Yükleniyor…</div>;
  const items = [
    ...(data.report_drafts ?? []).map(d => ({ ...d, kind: "Rapor taslağı" as const, published_at: d.updated_at ?? null, published_by: d.author ?? null, version: null })),
    ...(data.model_drafts ?? []).map(d => ({ ...d, kind: "Model taslağı" as const, published_at: d.updated_at ?? null, published_by: d.author ?? null, version: null })),
    ...data.reports.map((r) => ({ ...r, kind: "Rapor" as const })),
    ...data.datasets.map((d) => ({ ...d, kind: "Anlam modeli" as const })),
    ...(data.prepared_datasets ?? []).map(d => ({ ...d, published_by: d.owner, published_at: d.last_activity ?? d.refreshed_at,
      kind: "Hazırlanmış veri kümesi" as const })),
  ];
  const stateOf = (it: typeof items[number]) => {
    if (it.kind === "Rapor taslağı") return it.report_id ? "Düzenleme taslağı" : "Yeni taslak";
    if (it.kind === "Model taslağı") return it.model_id ? "Düzenleme taslağı" : "Yeni taslak";
    if (it.kind === "Rapor" && data.report_drafts?.some(d=>d.report_id===it.id)) return "Yayında · taslağı var";
    if (it.kind === "Hazırlanmış veri kümesi") {
      if (it.last_status === "failed") return "Son deneme başarısız";
      if (it.last_status === "running") return "Çalışıyor";
      if (it.last_status === "warning") return "Uyarılı";
    }
    if (it.kind === "Anlam modeli" && it.binding?.issue) return "Uyumsuz";
    return it.version ? "Yayında" : "Bekliyor";
  };
  const visible=items.filter(it=>(!owner || it.published_by === owner) && (!kind||it.kind===kind)&&(!status||stateOf(it)===status)&&
    it.name.toLocaleLowerCase("tr").includes(search.trim().toLocaleLowerCase("tr"))).sort((a,b)=>sort==="time"?
      (b.published_at??"").localeCompare(a.published_at??""):sort==="owner" ? (a.published_by ?? "").localeCompare(b.published_by ?? "", "tr") : a.name.localeCompare(b.name,"tr"));
  const canManage = data.workspace.role === "admin" || data.workspace.role === "member";
  const itemUrl = (it: (typeof items)[number]) => {
    switch (it.kind) {
      case "Rapor taslağı": return `/report-drafts/${it.id}`;
      case "Model taslağı": return `/model-drafts/${it.id}`;
      case "Rapor": return `/reports/${it.id}`;
      case "Hazırlanmış veri kümesi": return `/prepared-datasets/${it.id}`;
      case "Anlam modeli": return canManage ? `/datasets/${it.id}/${it.binding ? "security" : "refresh"}` : `/workspaces/${id}/explore/${it.id}`;
    }
  };
  return (
    <div className="page-wrap workspace-catalog">
      <header className="studio-hero"><div><h1>{data.workspace.name}</h1><span className="muted">{data.workspace.role_label}</span></div>
        <nav className="studio-actions" aria-label="Çalışma alanı araçları">
        <a href="#icerik" className="button" aria-current="page"><FloemIcon name="catalog"/>İçerik</a>
        <Link to={`/workspaces/${id}/explore`} className="button"><FloemIcon name="explore"/>Keşfet</Link>
        <AssistantEntry context={{wid:id}}/>
        {data.can_forecast && <Link to={`/workspaces/${id}/forecasts`} className="button"><FloemIcon name="experiment"/>FLoemML</Link>}
        </nav></header>
      <div className="studio-toolbar workspace-commands">
        {data.workspace.role!=="viewer" && (data.datasets.length>0 || data.prepared_datasets?.some(d=>d.version>0)) && <WorkspaceManagement label="Oluştur">
        {data.datasets.length > 0 && <button className="create-report" onClick={() => {
          setCreatingModel(false); setModel(data.datasets[0].id); setCreatingReport(x => !x);
        }}>Rapor oluştur</button>}
        {data.prepared_datasets?.some(a => a.version > 0) && <button onClick={()=>{setCreatingReport(false);setCreatingModel(x=>!x);}}>Model oluştur</button>}
        </WorkspaceManagement>}
        {data.app && (
          <Link to={`/apps/${data.app.id}`} className="button"><FloemIcon name="apps"/> Uygulamayı aç</Link>
        )}
        {canManage && data.reports.length > 0 && (
          <Link to={`/workspaces/${data.workspace.id}/app`} className={`button${data.app?.outdated ? " primary" : ""}`}>
            <FloemIcon name="apps"/>{data.app ? (data.app.outdated ? "Uygulamayı güncelle" : "Uygulamayı düzenle") : "Uygulama oluştur"}
          </Link>
        )}
        {(canManage || isAdmin) && <WorkspaceManagement>
          {isAdmin && <Link to="/admin/users"><FloemIcon name="users"/>Üyeler ve roller</Link>}
          {canManage && <Link to={`/workspaces/${id}/gateways`}><FloemIcon name="gateway"/>Floemway</Link>}
          {data.workspace.role === "admin" && <Link to={`/workspaces/${id}/developer`}>Geliştirici API’si</Link>}
          {data.workspace.role === "admin" && !!data.prepared_datasets?.length && <button aria-expanded={securityOpen} onClick={()=>setSecurityOpen(!securityOpen)}><FloemIcon name="users"/>Model güvenliği yetkilendirmesi</button>}
          {isAdmin && <button type="button" className="danger" onClick={() => void removeWorkspace(data.workspace.name)} disabled={deleting}>
            {deleting ? "Siliniyor…" : "Çalışma alanını sil"}
          </button>}
        </WorkspaceManagement>}
      </div>
      <p className="muted">

        {data.app && <> · Uygulama yayında: <strong>{data.app.name}</strong> (sürüm {data.app.version})
          {data.app.outdated && <span className="warn-text"> · raporlarda yayımlanmamış değişiklik var</span>}</>}
      </p>
      {error && <ErrorPanel error={error} />}
      {creatingModel && <ModelLauncher content={data} />}
      {securityOpen && data.workspace.role === "admin" && <ModelSecurityGrant wid={id} />}
      {creatingReport && <form className="draft-create" onSubmit={async e => {
        e.preventDefault(); setCreatingDraft(true);
        try { const d = await guard(client.createReportDraft(id, model, name.trim())); navigate(`/report-drafts/${d.id}`); }
        catch (err) { setError(toUiError(err)); } finally { setCreatingDraft(false); }
      }}><label>Anlam modeli<select value={model} onChange={e => setModel(Number(e.target.value))}>
        {data.datasets.map(d => <option key={d.id} value={d.id}>{d.name} · v{d.version}</option>)}</select></label>
        <label>Rapor adı<input required maxLength={200} value={name} onChange={e => setName(e.target.value)} /></label>
        <button className="primary" disabled={creatingDraft || !name.trim()}>Taslak oluştur</button></form>}
      <h2 id="icerik">İçerik kataloğu</h2>
      <div className="studio-toolbar catalog-tools"><label>İçerik ara<input type="search" value={search} onChange={e=>setSearch(e.target.value)}/></label>
        <button type="button" className="catalog-filter-toggle" aria-expanded={filtersOpen} aria-controls="catalog-filters" onClick={() => setFiltersOpen(!filtersOpen)}>Filtreler ve sıralama{(kind || status || owner) && " · Etkin"}</button>
        <div id="catalog-filters" className="catalog-filters" data-open={filtersOpen}><label>Tür<select aria-label="Tür" value={kind} onChange={e=>setKind(e.target.value)}><option value="">Tüm türler</option>{["Hazırlanmış veri kümesi","Anlam modeli","Rapor","Model taslağı","Rapor taslağı"].map(k=><option key={k}>{k}</option>)}</select></label>
        <label>Durum<select aria-label="Durum" value={status} onChange={e=>setStatus(e.target.value)}><option value="">Tüm durumlar</option>{["Düzenleme taslağı","Yeni taslak","Yayında · taslağı var","Yayında","Uyarılı","Son deneme başarısız","Çalışıyor","Uyumsuz","Bekliyor"].map(k=><option key={k}>{k}</option>)}</select></label>
        <label>Sahibi / yayımlayan<select value={owner} onChange={e=>setOwner(e.target.value)}><option value="">Tümü</option>{[...new Set(items.flatMap(it=>it.published_by ? [it.published_by] : []))].sort((a,b)=>a.localeCompare(b,"tr")).map(s=><option key={s}>{s}</option>)}</select></label>
        <label>Sıralama<select aria-label="Sıralama" value={sort} onChange={e=>setSort(e.target.value)}><option value="name">Ad (A–Z)</option><option value="time">Son işlem</option><option value="owner">Sahibi / yayımlayan</option></select></label></div></div>
      {removal && <CatalogRemoval wid={id} target={removal} onClose={()=>setRemoval(null)}
        refresh={async()=>setData(await guard(client.content(id)))}/>}
      {items.length === 0 ? (
        <div className="empty">
          <p>Bu çalışma alanında henüz içerik yok.</p>
          <p className="muted">Floem BI Desktop'ta <strong>Yayımla</strong> düğmesinden rapor veya hazırlanmış veri kümesi seçerek buraya içerik ekleyebilirsiniz.</p>
        </div>
      ) : !visible.length ? <Empty>Arama veya filtreyle eşleşen içerik yok.</Empty> : (
        <div className="studio-scroll" tabIndex={0} role="region" aria-label="İçerik kataloğu"><table className="items">
          <thead>
            <tr><th>Ad</th><th>Tür</th><th>Durum</th><th>Sahibi / yayımlayan</th><th>Son işlem</th><th>Sürüm</th><th>Ayrıntı</th>{data.workspace.role !== "viewer" && <th>İşlemler</th>}</tr>
          </thead>
          <tbody>
            {visible.map((it) => (
              <tr
                key={`${it.kind}-${it.id}`}
                className="catalog-row"
                onClick={e => { const url = itemUrl(it); if (url && !(e.target as Element).closest("a,button,select")) navigate(url); }}
                title={it.kind === "Anlam modeli" && canManage ? "Anlam modeli ayarları" : undefined}
              >
                <td>
                  <FloemIcon name={it.kind==="Rapor"?"report":it.kind==="Anlam modeli"?"model":it.kind==="Hazırlanmış veri kümesi"?"dataset":"design"}/> <Link to={itemUrl(it)}>{it.name}</Link>
                  {it.kind === "Anlam modeli" && it.gateway_source_count > 0 &&
                    <span className={it.gateway_ready ? "ok-text small" : "warn-text small"}>
                      {it.gateway_ready ? " · Floemway hazır" : " · Floemway bağlantısı bekliyor"}
                    </span>}
                </td>
                <td>{it.kind}</td><td><Badge tone={stateOf(it)==="Yayında"?"good":stateOf(it)==="Son deneme başarısız"?"error":it.kind.endsWith("taslağı")?"neutral":"warn"}>{stateOf(it)}</Badge>
                </td>
                <td>{it.published_by ?? "—"}</td>
                <td>{it.published_at ? when(it.published_at) : "—"}</td>
                <td>{it.version ? `${it.kind === "Rapor" ? "Rapor" : it.kind === "Anlam modeli" ? "Model" : "Veri"} v${it.version}` : "revision" in it ? `Taslak v${it.revision}` : "—"}</td>
                <td><button className="link" aria-expanded={detail===it.kind+it.id} aria-label={it.name+" ayrıntıları"} onClick={()=>setDetail(v=>v===it.kind+it.id?"":it.kind+it.id)}>Ayrıntı</button>
                  {detail===it.kind+it.id && <div className="catalog-lineage"><strong>{it.name}</strong>
                    {it.kind==="Rapor taslağı" && (it.report_id?<Link to={`/reports/${it.report_id}`}>Yayımlanmış raporu aç</Link>:"Yeni rapor taslağı")}
                    {it.kind==="Model taslağı" && (it.model_id?<Link to={`/datasets/${it.model_id}/security`}>Yayımlanmış modeli aç</Link>:"Yeni model taslağı")}
                    {it.kind==="Hazırlanmış veri kümesi" && data.datasets.filter(d=>d.binding?.prepared_id===it.id).map(d=><div key={d.id}><Link to={`/datasets/${d.id}/security`}>{d.name} · Model v{d.version}</Link>
                      {data.reports.filter(r=>r.dataset_id===d.id).map(r=><Link key={r.id} to={`/reports/${r.id}`}>{r.name} · Rapor v{r.version}</Link>)}</div>)}
                  {it.kind==="Anlam modeli" && data.reports.filter(r=>r.dataset_id===it.id).map(r=><div key={r.id}><Link to={`/reports/${r.id}`}>{r.name}</Link></div>)}
                  {it.kind === "Rapor" && data.datasets.filter(d=>d.id===it.dataset_id).map(d=><div key={d.id}>{d.binding && data.prepared_datasets?.filter(p=>p.id===d.binding?.prepared_id).map(p=>
                    <Link key={p.id} to={`/prepared-datasets/${p.id}/versions/${d.binding!.data_version}`}>{p.name} · Veri v{d.binding!.data_version}</Link>)}
                    <Link to={itemUrl({...d,kind:"Anlam modeli"})}>{d.name} · Model v{it.pinned_model_version ?? d.version}</Link></div>)}
                  {it.kind === "Rapor" && data.datasets.some(d => d.id === it.dataset_id && d.binding) && <>
                    <span> · {it.pinned_model_version ? `Sabit model v${it.pinned_model_version}` : "En yeni uyumlu model"}</span>
                    {data.can_secure_models && <button className="link" onClick={async () => {
                      try { const version = data.datasets.find(d => d.id === it.dataset_id)!.version;
                        await guard(client.reportModelPolicy(it.id, !it.pinned_model_version, version, it.pinned_model_version));
                        setData(await guard(client.content(id))); } catch(e) { setError(toUiError(e)); }
                    }}>{it.pinned_model_version ? "Güncel modele geçir" : "Model sürümünü sabitle"}</button>}</>}
                  {it.kind === "Anlam modeli" && it.binding && <>
                    {data.workspace.role !== "viewer" && <Link to={`/prepared-datasets/${it.binding.prepared_id}`}>
                      {data.prepared_datasets?.find(p => p.id === it.binding?.prepared_id)?.name ?? "Hazırlanmış veri"}
                    </Link>} · Veri v{it.binding.data_version} ({it.binding.policy === "fixed" ? "sabit" : "en yeni uyumlu"})
                    {it.binding.issue && <p className="warn-text">v{it.binding.checked_version} uyumsuz. {it.binding.issue}</p>}
                  </>}</div>}</td>
                {data.workspace.role !== "viewer" && <td><div className="studio-actions">
                  {it.kind === "Anlam modeli" && it.binding && <button className="link" onClick={() => {
                    void guard(client.editModelDraft(it.id)).then(d => navigate(`/model-drafts/${d.id}`)).catch(e => setError(toUiError(e)));
                  }}>Modeli düzenle</button>}
                  {(it.kind === "Rapor" || it.kind === "Anlam modeli") &&
                    <FloemDownloadButton className="link" kind={it.kind === "Rapor" ? "reports" : "datasets"} id={it.id} name={it.name}
                      onError={e => setError(toUiError(e))}/>}
                  {(canManage || it.kind==="Rapor taslağı" || it.kind==="Model taslağı") && <button className="catalog-delete" title={removalVerb[it.kind]+" · "+it.name} aria-label={removalVerb[it.kind]+" · "+it.kind+" · "+it.name}
                    onClick={()=>setRemoval({id:it.id,kind:it.kind,name:it.name,revision:"revision" in it?it.revision:undefined,
                      editing:it.kind==="Rapor taslağı"?!!it.report_id:it.kind==="Model taslağı"?!!it.model_id:false})}>
                    <FloemIcon name={it.kind.endsWith("taslağı")?"discard":"delete"}/><span>Sil</span></button>}
                </div></td>}
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </div>
  );
}

function GatewayPage({ id }: { id: number }) {
  const { client, guard } = useSession();
  const [items, setItems] = useState<import("@floem/client").GatewayInfo[]>([]);
  const [sources, setSources] = useState<GatewaySource[]>([]);
  const [publishedSources, setPublishedSources] = useState<GatewaySourceStatus[]>([]);
  const [name, setName] = useState("");
  const [source, setSource] = useState({ gateway_id: 0, server: "", database: "", username: "", password: "" });
  const [enrollment, setEnrollment] = useState<import("@floem/client").GatewayEnrollment | null>(null);
  const [error, setError] = useState<UiError | null>(null);
  const [saved, setSaved] = useState("");
  const load = useCallback(() => Promise.all([guard(client.gateways(id)), guard(client.gatewaySources(id)), guard(client.sourceStatus(id))])
    .then(([g, s, p]) => { setItems(g); setSources(s); setPublishedSources(p); }).catch((e) => setError(toUiError(e))), [client, guard, id]);
  useEffect(() => { load(); const timer = setInterval(load, 15000); return () => clearInterval(timer); }, [load]);
  async function create(e: FormEvent) {
    e.preventDefault(); setError(null);
    try { setEnrollment(await guard(client.createGateway(id, name))); setName(""); await load(); }
    catch (e) { setError(toUiError(e)); }
  }
  async function saveSource(e: FormEvent) {
    e.preventDefault(); setError(null); setSaved("");
    try {
      await guard(client.saveGatewaySource(source));
      setSource({ ...source, password: "" });
      setSaved("Bağlantı kaydedildi. Şifre yalnızca Floemway tarafından çözülebilir.");
      await load();
    } catch (err) { setError(toUiError(err)); }
  }
  const command = enrollment && `python -m floem_bi.gateway --server ${window.location.origin} --id ${enrollment.id} --token=${enrollment.registration_token}`;
  return <div className="page-wrap">
    <p><Link to={`/workspaces/${id}`}>← Çalışma alanı</Link></p>
    <h1>Floemway</h1>
    <p className="muted">Floemway, şirket ağındaki ayrı bir servistir. floembi.app'e dışa doğru bağlanır; Desktop'ta kayıtlı SQL bağlantıları yayımlama sırasında otomatik eşlenir.</p>
    {error && <ErrorPanel error={error} />}
    <form className="inline-form" onSubmit={create}>
      <label>Floemway adı<input value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} /></label>
      <button className="primary">Kayıt anahtarı oluştur</button>
    </form>
    {enrollment && <section><h2>{enrollment.name}: tek kullanımlık kayıt</h2>
      <p>Bu anahtar 15 dakika geçerlidir ve yalnızca şimdi gösterilir.</p><pre>{command}</pre>
      <button className="link" onClick={() => command && navigator.clipboard.writeText(command)}>Komutu kopyala</button>
      <button className="link" onClick={() => setEnrollment(null)}>Gizle</button>
    </section>}
    <table className="items"><thead><tr><th>Ad</th><th>Durum</th><th>Son bağlantı</th></tr></thead><tbody>
      {items.map((g) => <tr key={g.id}><td>{g.name}</td><td>{g.online ? "Çevrimiçi" : g.registered ? "Çevrimdışı" : "Kayıt bekliyor"}</td><td>{g.last_seen ? when(g.last_seen) : "Henüz bağlanmadı"}</td></tr>)}
      {items.length === 0 && <tr><td colSpan={3} className="muted">Henüz Floemway yok.</td></tr>}
    </tbody></table>
    <h2>Yayımlanan veri kaynakları</h2>
    <p className="hint">Desktop'tan yayımlanan bağlantılar burada görünür. Hazır durumu, Floemway bağlantı eşlemesini gösterir.</p>
    {publishedSources.some((s) => !s.ready) && <p className="hint warn">Floemway rapordan sonra kaydedildiyse Desktop'ta raporu yeniden yayımlayın. Desktop'taki SQL şifresi kayıtlıysa bağlantı otomatik eşlenir.</p>}
    <table className="items"><thead><tr><th>Anlam modeli</th><th>Sunucu</th><th>Veritabanı</th><th>SQL kullanıcısı</th><th>Floemway</th><th>Durum</th></tr></thead><tbody>
      {publishedSources.map((s) => <tr key={`${s.dataset_id}-${s.source_key}`} className="static">
        <td>{s.dataset_name}</td><td>{s.server}</td><td>{s.database}</td><td>{s.username}</td>
        <td>{s.gateway_name ?? "—"}</td><td className={s.ready ? "ok-text" : "warn-text"}>
          {s.gateway_supported === false ? "Floemway yenilemesi desteklenmiyor" : s.ready ? "Hazır" : "Bağlantı bekliyor"}</td>
      </tr>)}
      {publishedSources.length === 0 && <tr><td colSpan={6} className="muted">Henüz yayımlanmış kaynak bağlantısı yok.</td></tr>}
    </tbody></table>
    <section className="form-card gateway-form">
      <h2>Elle SQL Server bağlantısı</h2>
      <p className="hint">Desktop'tan otomatik eşlenmeyen bir kaynak için bağlantıyı burada tamamlayabilirsiniz.</p>
      <form onSubmit={saveSource} className="gateway-fields">
        <label>Floemway<select value={source.gateway_id} onChange={(e) => setSource({ ...source, gateway_id: Number(e.target.value) })} required>
          <option value={0}>Seçin</option>{items.filter((g) => g.registered).map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
        </select></label>
        <label>Sunucu<input value={source.server} onChange={(e) => setSource({ ...source, server: e.target.value })} required /></label>
        <label>Veritabanı<input value={source.database} onChange={(e) => setSource({ ...source, database: e.target.value })} required /></label>
        <label>SQL kullanıcısı<input value={source.username} onChange={(e) => setSource({ ...source, username: e.target.value })} required /></label>
        <label>Şifre<input type="password" autoComplete="new-password" value={source.password} onChange={(e) => setSource({ ...source, password: e.target.value })} required /></label>
        <button className="primary" disabled={!source.gateway_id}>Bağlantıyı kaydet</button>
      </form>
      {saved && <p className="ok-text" role="status">{saved}</p>}
    </section>
    <h2>Kaydedilen bağlantılar</h2>
    <table className="items"><thead><tr><th>Floemway</th><th>Sunucu</th><th>Veritabanı</th><th>Kullanıcı</th></tr></thead><tbody>
      {sources.map((s) => <tr key={s.id} className="static"><td>{s.gateway_name}</td><td>{s.server}</td><td>{s.database}</td><td>{s.username}</td></tr>)}
      {sources.length === 0 && <tr><td colSpan={4} className="muted">Henüz bağlantı tanımlanmadı.</td></tr>}
    </tbody></table>
  </div>;
}

function ScheduleForm({ id }: { id: number }) {
  const { client, guard } = useSession();
  const [schedule, setSchedule] = useState<RefreshSchedule | null>(null);
  const [times, setTimes] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState<UiError | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    guard(client.refreshSchedule(id)).then(value => {
      setSchedule(value); setTimes(value.times.join(", "));
    }).catch(e => setError(toUiError(e)));
  }, [id, client, guard]);
  async function save(event: FormEvent) {
    event.preventDefault();
    if (!schedule) return;
    setError(null); setStatus("");
    const daily = times.trim().split(/[,;\s]+/).filter(Boolean);
    if ((schedule.enabled && !daily.length) || daily.some(t => !/^([01]\d|2[0-3]):[0-5]\d$/.test(t))) {
      setError({ message: "Günlük saatleri 08:30, 17:00 biçiminde girin." }); return;
    }
    try { new Intl.DateTimeFormat("tr", { timeZone: schedule.timezone }); }
    catch { setError({ message: "Geçerli bir saat dilimi girin (ör. Europe/Istanbul)." }); return; }
    setSaving(true);
    try {
      const result = await guard(client.saveRefreshSchedule(id, { times: daily, enabled: schedule.enabled,
        timezone: schedule.timezone, notify_success: schedule.notify_success }));
      setSchedule(result); setTimes(result.times.join(", ")); setStatus("Yenileme ayarları kaydedildi.");
    } catch (e) { setError(toUiError(e)); }
    finally { setSaving(false); }
  }
  return <section className="form-card"><h2>Zamanlanmış yenileme</h2>
    {error && <ErrorPanel error={error} />}
    {schedule && <form onSubmit={save} onChange={() => setStatus("")} className="gateway-fields">
      <label><input type="checkbox" checked={schedule.enabled} onChange={e => setSchedule({ ...schedule, enabled: e.target.checked })} /> Günlük yenilemeyi etkinleştir</label>
      <label>Günlük saatler<input placeholder="08:30, 17:00" value={times} onChange={e => setTimes(e.target.value)} /></label>
      <label>Saat dilimi<input required value={schedule.timezone} onChange={e => setSchedule({ ...schedule, timezone: e.target.value })} /></label>
      <label><input type="checkbox" checked={schedule.notify_success} onChange={e => setSchedule({ ...schedule, notify_success: e.target.checked })} /> Başarılı yenilemeleri de model sahibine bildir</label>
      <button className="primary" disabled={saving}>Yenileme ayarlarını kaydet</button>
    </form>}
    {schedule?.next_run && <p>Sonraki yenileme (yerel saatiniz) · {when(schedule.next_run)}</p>}
    {status && <p role="status">{status}</p>}
  </section>;
}

function DatasetRefreshPage({ id }: { id: number }) {
  const { client, guard } = useSession();
  const [dataset, setDataset] = useState<DatasetDetails | null>(null);
  const [bindings, setBindings] = useState<DatasetBindings | null>(null);
  const [gateways, setGateways] = useState<import("@floem/client").GatewayInfo[]>([]);
  const [filePaths, setFilePaths] = useState<Record<string, import("@floem/client").DatasetFileBinding>>({});
  const [restBindings, setRestBindings] = useState<Record<string, import("@floem/client").DatasetRestBinding>>({});
  const [restSecrets, setRestSecrets] = useState<Record<string, string>>({});
  const [sources, setSources] = useState<GatewaySource[]>([]);
  const [selected, setSelected] = useState<Record<string, number>>({});
  const [history, setHistory] = useState<RefreshRun[]>([]);
  const [error, setError] = useState<UiError | null>(null);
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState(false);

  const loadHistory = useCallback(() => guard(client.refreshHistory(id)).then(setHistory)
    .catch((e) => setError(toUiError(e))), [client, guard, id]);
  useEffect(() => {
    guard(client.dataset(id)).then(async (d) => {
      setDataset(d);
      const [b, s, g] = await Promise.all([guard(client.datasetBindings(id)), guard(client.gatewaySources(d.workspace_id)),
        guard(client.gateways(d.workspace_id))]);
      setBindings(b); setSources(s);
      setGateways(g.filter(gateway => gateway.registered));
      setRestBindings(Object.fromEntries(b.sources.filter(x => x.gateway_binding === "rest_api")
        .map(x => [x.id, x.rest_binding ?? { gateway_id: 0, base_url: x.server }])));
      setRestSecrets({});
      setSelected(Object.fromEntries(b.sources.filter(x => !x.kind || x.gateway_binding === "sql_password").map(x => [x.id, x.binding_id ?? 0])));
      setFilePaths(Object.fromEntries(b.sources.filter(x => x.gateway_binding === "file_path")
        .map(x => [x.id, x.file_binding ?? { gateway_id: 0, path: "" }])));
    }).catch((e) => setError(toUiError(e)));
    void loadHistory();
    const timer = setInterval(() => { void loadHistory(); }, 5000);
    return () => clearInterval(timer);
  }, [client, guard, id, loadHistory]);
  useLive((event) => {
    if (event.type === "dataset" && event.dataset_id === id) {
      void guard(client.dataset(id)).then(setDataset).catch((e) => setError(toUiError(e)));
      void loadHistory();
    }
  });

  async function saveBindings(e: FormEvent) {
    e.preventDefault(); setError(null); setSaved("");
    try {
      const rest = Object.fromEntries(Object.entries(restBindings).map(([key, b]) => [
        key, { ...b, secret: restSecrets[key] || undefined },
      ]));
      const updated = await guard(client.saveDatasetBindings(id, { ...selected, ...filePaths, ...rest }));
      setBindings(updated);
      setRestSecrets({});
      setSaved("Veri kaynağı eşlemesi kaydedildi.");
    } catch (err) { setError(toUiError(err)); }
  }
  async function refresh() {
    setBusy(true); setError(null);
    try {
      await guard(client.refreshDataset(id));
      await loadHistory();
    } catch (err) { setError(toUiError(err)); }
    finally { setBusy(false); }
  }
  if (!dataset || !bindings) return <div className="page-wrap">{error ? <ErrorPanel error={error} /> : "Yükleniyor…"}</div>;
  return <div className="page-wrap dataset-refresh">
    <p><Link to={`/workspaces/${dataset.workspace_id}`}>← Çalışma alanı</Link></p>
    <div className="ws-head"><h1>{dataset.name}</h1><span className="spacer" />
      <Link className="button" to={`/datasets/${id}/security`}>Güvenlik</Link>
      <button className="primary" onClick={refresh} disabled={busy || history.some(r => r.status === "running" || r.status === "queued")}>
        {busy ? "Başlatılıyor…" : "⟳ Şimdi yenile"}
      </button>
    </div>
    <p className="muted">Anlam modeli sürümü {dataset.version}. Yenileme bitene kadar raporlar önceki veriyle çalışır.</p>
    {error && <ErrorPanel error={error} />}
    <section className="form-card">
      <h2>Floemway bağlantısı eşlemesi</h2>
      <p className="hint">Desktop'tan yayımlanan SQL bağlantıları otomatik eşlenir. Eksik kalan kaynakları burada tamamlayabilirsiniz.</p>
      {Object.keys(selected).length > 0 && sources.length === 0 &&
        <p className="hint warn">Henüz Floemway veri bağlantısı yok. Floemway kaydından sonra raporu Desktop'ta yeniden yayımlayın; kayıtlı SQL bağlantısı otomatik eşlenir.</p>}
      <form onSubmit={saveBindings} className="gateway-fields">
        {bindings.sources.map((x) => {
          const rest = restBindings[x.id];
          if (rest) return <fieldset key={x.id}><legend>REST API · {x.server} / {x.database}</legend>
            <label>Floemway<select required value={rest.gateway_id || ""} onChange={e => setRestBindings({
              ...restBindings, [x.id]: { ...rest, gateway_id: Number(e.target.value) } })}>
              <option value="">Floemway seçin</option>
              {gateways.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
            </select></label>
            <label>Floemway temel URL<input type="url" required value={rest.base_url} onChange={e => setRestBindings({
              ...restBindings, [x.id]: { ...rest, base_url: e.target.value } })} /></label>
            {x.auth !== "none" && <label>{x.auth === "api_key" ? "API anahtarı" : "Bearer belirteci"}
              <input type="password" autoComplete="off" value={restSecrets[x.id] ?? ""}
                required={x.rest_binding?.gateway_id !== rest.gateway_id || x.rest_binding?.base_url !== rest.base_url}
                placeholder={x.rest_binding ? "Değiştirmek için girin" : undefined}
                onChange={e => setRestSecrets(s => ({ ...s, [x.id]: e.target.value }))} /></label>}
          </fieldset>;
          const file = filePaths[x.id];
          if (file) return <fieldset key={x.id}><legend>{x.kind?.toUpperCase()} · {x.server}</legend>
            <label>Floemway<select required value={file.gateway_id || ""} onChange={e => setFilePaths({
              ...filePaths, [x.id]: { ...file, gateway_id: Number(e.target.value) } })}>
              <option value="">Floemway seçin</option>
              {gateways.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
            </select></label>
            <label>Floemway üzerindeki mutlak dosya yolu<input required value={file.path}
              onChange={e => setFilePaths({ ...filePaths, [x.id]: { ...file, path: e.target.value } })} /></label>
            <p className="hint">Dosyanın bulunduğu dizine Floemway makinesinde okuma izni verilmelidir.</p>
          </fieldset>;
          if (x.kind && !x.gateway_binding) return <p key={x.id}>{x.kind} için Floemway yenilemesi desteklenmiyor.</p>;
          const matches = sources.filter((s) => s.server.toLowerCase() === x.server.toLowerCase() &&
            s.database.toLowerCase() === x.database.toLowerCase());
          return <label key={x.id}>{x.server} / {x.database}
            <select value={selected[x.id] ?? 0} onChange={(e) => setSelected({ ...selected, [x.id]: Number(e.target.value) })} required>
              <option value={0}>Floemway bağlantısı seçin</option>
              {matches.map((s) => <option key={s.id} value={s.id}>{s.gateway_name} · {s.username}</option>)}
            </select>
          </label>;
        })}
        {bindings.sources.length === 0 && <p>Bu anlam modelinde kaynak bağlantısı yok.</p>}
        <button className="primary" disabled={!(Object.keys(selected).length || Object.keys(filePaths).length || Object.keys(restBindings).length) ||
          Object.values(selected).some(v => !v) || Object.values(filePaths).some(v => !v.gateway_id || !v.path.trim())}>Eşlemeyi kaydet</button>
      </form>
      {saved && <p className="ok-text" role="status">{saved}</p>}
      <p><Link to={`/workspaces/${dataset.workspace_id}/gateways`}>Floemway bağlantılarını yönet</Link></p>
    </section>
    <ScheduleForm id={id} />
    <HistoryTable history={history} />
  </div>;
}

function HistoryPage({ id }: { id: number }) {
  const { client, guard } = useSession();
  const [history, setHistory] = useState<RefreshRun[] | null>(null);
  const [error, setError] = useState<UiError | null>(null);
  useEffect(() => {
    guard(client.refreshHistory(id)).then(setHistory).catch(e => setError(toUiError(e)));
  }, [client, guard, id]);
  return <div className="page-wrap">{error ? <ErrorPanel error={error} /> : history
    ? <HistoryTable history={history} /> : "Yükleniyor…"}</div>;
}

function HistoryTable({ history }: { history: RefreshRun[] }) {
  return <><h2>Yenileme geçmişi</h2>
    <table className="items"><thead><tr><th>Başlangıç</th><th>Durum</th><th>Tablo / adım</th><th>Süre</th><th>Hata</th></tr></thead><tbody>
      {history.map((r) => <tr key={r.id} className="static">
        <td>{when(r.started_at)} · {r.trigger === "scheduled" ? "Zamanlanmış" : "Elle"}</td>
        <td>{({ queued: "Kuyrukta", running: "Çalışıyor", succeeded: "Başarılı", failed: "Hata" })[r.status]}</td>
        <td>{r.table_name ? `${r.table_name} · ` : ""}{r.stage}</td>
        <td>{(r.elapsed_ms / 1000).toFixed(1)} sn</td>
        <td>{r.error && <><strong className="bad-text">{r.error.message}</strong>
          {r.error.detail && <details><summary>Ham hata</summary><pre>{r.error.detail}</pre></details>}</>}</td>
      </tr>)}
      {history.length === 0 && <tr><td colSpan={5} className="muted">Henüz yenileme yapılmadı.</td></tr>}
    </tbody></table>
  </>;
}

// ------------------------------------------------------------------ rapor
function ReportPage({ id }: { id: number }) {
  const [selection,setSelection]=useState<ReportSelection>();
  const { client, guard } = useSession();
  const [report, setReport] = useState<PublishedReport | null>(null);
  const [error, setError] = useState<UiError | null>(null);
  const [downloadError, setDownloadError] = useState<UiError | null>(null);
  const [rev, setRev] = useState(0);
  const [sharing, setSharing] = useState(false);
  const [viewChoice, chooseView] = useState<{ id: number; paged: boolean }>();
  const paged = viewChoice?.id === id ? viewChoice.paged : !!report?.definition.paginated?.reports.some(t => t.params.some(p => p.key));
  const setPaged = (value: boolean) => chooseView({ id, paged: value });
  const pagedRunner = useMemo(() => client.pagedRunner(id), [id,client]);

  const reportRequest = useRef(0);
  const load = useCallback(() => {
    const request = ++reportRequest.current;
    guard(client.report(id))
      .then((r) => {
        if (request !== reportRequest.current) return;
        setError(null);
        setReport(r);
        setRev((x) => x + 1);
      })
      .catch((e) => {
        if (request !== reportRequest.current) return;
        setReport(null);
        setError(toUiError(e));
      });
  }, [client, guard, id]);
  useEffect(() => {
    load();
    return () => { reportRequest.current++; };
  }, [load]);

  const run = useCallback((q: VisualQuery) => guard(client.reportQuery(id, q)), [client, guard, id]);
  const workflow = useMemo(() => client.scenarioWorkflow(id), [client, id]);

  // Anlık güncelleme: rapor yeniden yayımlanınca açık ekran kendiliğinden yenilenir
  const [notice, setNotice] = useState<string | null>(null);
  useLive((e) => {
    if (e.type === "report" && e.report_id === id) {
      load();
      setNotice(`Rapor güncellendi (sürüm ${e.version})`);
    } else if (e.type === "dataset" && e.dataset_id === report?.dataset.id) {
      load();
      setNotice("Veri güncellendi");
    }
  });
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => setNotice(null), 6000);
    return () => clearTimeout(t);
  }, [notice]);

  if (error) {
    return (
      <div className="page-wrap">
        <ErrorPanel error={error} />
        <Link to="/">← Giriş sayfasına dön</Link>
      </div>
    );
  }
  if (!report) return <div className="page-wrap muted">Rapor yükleniyor…</div>;
  return (
    <div className="report-page">
      <div className="report-bar">
        <div>
          <strong>{report.name}</strong>
          <span className="muted">
            {" "}· {report.workspace.name} · Son yayımlama {when(report.published_at)} ({report.published_by}) · sürüm {report.version}
            {report.dataset.data_version && ` · Model v${report.dataset.version} · Veri v${report.dataset.data_version}`}
          </span>
        </div>
        <span className="spacer" />
        {notice && <span className="live-note" role="status">⟳ {notice}</span>}
        {report.rls_roles && (
          <span className="role rls" title="Satır düzeyi güvenlik: yalnızca bu rollerin görebildiği veriyi görüyorsunuz">
            🔒 {report.rls_roles.join(", ")}
          </span>
        )}
        <span className="role">{report.role_label}</span>
        {report.can_explore && <AssistantEntry context={{wid:report.workspace.id,modelId:report.dataset.id,reportId:id,...(!paged&&selection)}}/>}
        {report.can_explore && <Link to={`/workspaces/${report.workspace.id}/explore/${report.dataset.id}/${id}`} className="button">Keşfet</Link>}
        {["admin", "member", "contributor"].includes(report.role) && <button onClick={() => {
          void guard(client.editReport(id)).then(d => navigate(`/report-drafts/${d.id}`)).catch(e => setError(toUiError(e)));
        }}>Düzenle</button>}
        {["admin", "member", "contributor"].includes(report.role) &&
          <FloemDownloadButton kind="reports" id={id} name={report.name} onError={e => setDownloadError(toUiError(e))}/>}
        <button onClick={load} title="Raporu ve veriyi yeniden yükle">⟳ Yenile</button>
        {report.can_share && (
          <button className="primary" onClick={() => setSharing(true)} title="Raporu e-postayla paylaş">
            Paylaşım ve gömme
          </button>
        )}
      </div>
      {sharing && <ShareDialog report={report} onClose={() => setSharing(false)} />}
      {downloadError && <ErrorPanel error={downloadError} />}
      {report.data_role_required && <p role="status">Verileri görmek için model yöneticisinin size bir veri rolü ataması gerekiyor.</p>}
      <div className="report-body">
        {Boolean(report.definition.paginated?.reports.length) && <button onClick={() => setPaged(!paged)}>{paged ? "Rapor tuvaline dön" : "Sayfalı raporları aç"}</button>}
        {paged && report.definition.paginated ? <PagedViewer key={report.id} dataRev={rev} library={report.definition.paginated} runner={pagedRunner}/> :
          <ReportViewer report={report.definition} run={run} onSelectionChange={report.can_explore?setSelection:undefined}
            workflow={report.can_explore ? workflow : undefined} dataRev={`${report.dataset.version}:${rev}`} />}
      </div>
    </div>
  );
}
