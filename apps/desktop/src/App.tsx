import { FloemIcon } from "@floem/report/src/FloemIcon";
import { ModalBackdrop } from "@floem/designer/src/ModalBackdrop";
import { StudioNavigation, type StudioNavItem } from "@floem/designer/src/StudioNavigation";
import brandLogo from "../../../branding/floemdata-horizontal-dark.png";
import { ApplicationThemeControl } from "@floem/report";
import type { ConnectResult, Connection, ImportItem, ViewAs } from "@floem/client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ClientProvider, toUiError, useClient } from "./api";
import { DateTableDialog } from "./components/DateTableDialog";
import { ErrorBox } from "./components/ErrorBox";
import { ToolButton } from "./components/ToolIcon";
import { DataSourceDialog } from "./components/DataSourceDialog";
import { PackageDialog } from "./components/PackageDialog";
import { FormulaBar, type MeasureEdit } from "./components/FormulaBar";
import { GetDataDialog, type GetDataMode } from "./components/GetDataDialog";
import { JobDialog } from "./components/JobDialog";
import { PublishDialog } from "./components/PublishDialog";
import { Navigator, type SelectedObject } from "./components/Navigator";
import { SqlView, type SqlSource } from "./components/SqlView";
import { DocumentProvider, useDocument } from "./document";
import { DataView } from "./components/DataView";
import { ModelView } from "./model/ModelView";
import { ReportView } from "./report/ReportView";
import { PrintDesigner } from "./print/PrintDesigner";
import { RolesDialog, ViewAsDialog } from "./model/RolesDialog";
import { FloemQueryEditor } from "./transform/FloemQueryEditor";

type View = "rapor" | "veri" | "model" | "sql" | "belge";
const PACKAGES_OFFERED = "floem.desktop.packages.offered";

const VIEWS: { id: View; label: string; icon: StudioNavItem["icon"] }[] = [
  { id: "rapor", label: "Rapor görünümü", icon: "report" },
  { id: "belge", label: "Belge Tasarımcısı", icon: "document" },
  { id: "veri", label: "Tablo görünümü", icon: "table" },
  { id: "model", label: "Model görünümü", icon: "model" },
  { id: "sql", label: "SQL sorgusu", icon: "sql" },
];

export function App() {
  return (
    <ClientProvider>
      <DocumentProvider>
        <Shell />
      </DocumentProvider>
    </ClientProvider>
  );
}

function Shell() {
  const client = useClient();
  const { doc, save, open, opening, newDocument, error, setError, job, trackJob, external, takeExternal, keepMine, notice, setNotice } = useDocument();
  const [view, setView] = useState<View>("rapor");
  const openedDocId = useRef("");
  useEffect(() => {
    if (!doc || openedDocId.current === doc.id) return;
    openedDocId.current = doc.id;
    if ((doc.documentTemplates?.length || doc.paginated?.reports.length) && !doc.report.pages.some(p => p.visuals.length)) setView("belge");
  }, [doc]);
  const [reportToolbar, setReportToolbar] = useState<HTMLDivElement | null>(null);
  const [connections, setConnections] = useState<Connection[]>([]);
  const [editSourceDoc, setEditSourceDoc] = useState("");
  const [getData, setGetData] = useState<GetDataMode | null>(null);
  const [sqlSource, setSqlSource] = useState<SqlSource | null>(null);
  const [navigator, setNavigator] = useState<ConnectResult | null>(null);
  const [publishMode, setPublishMode] = useState<"publish" | "settings" | null>(null);
  const [measureEdit, setMeasureEdit] = useState<MeasureEdit | null>(null);
  const [dateDialog, setDateDialog] = useState(false);
  const [transform, setTransform] = useState<{ table?: string } | null>(null);
  const [rolesOpen, setRolesOpen] = useState(false);
  const [packagesOpen, setPackagesOpen] = useState(false);
  const [viewAsOpen, setViewAsOpen] = useState(false);
  const [viewAs, setViewAs] = useState<ViewAs | null>(null);
  // Rol silinir/yeniden adlandırılırsa ya da başka belge açılırsa "Farklı görüntüle" kapanır
  const roleNames = (doc?.model.roller ?? []).map((r) => r.ad);
  const activeViewAs = viewAs && viewAs.roles.every((r) => roleNames.includes(r)) ? viewAs : null;
  // Yeni ölçünün ana tablosu: olgu tablosu tahmini (en çok satırlı tablo)
  const defaultMeasureTable = () => {
    const tables = doc?.model.tablolar ?? [];
    const rows = (t: string) => doc?.stats[t]?.rows ?? 0;
    return [...tables].sort((a, b) => rows(b.ad) - rows(a.ad))[0]?.ad ?? "";
  };

  const refreshConnections = useCallback(() => {
    client.listConnections().then(setConnections).catch((e) => setError(toUiError(e)));
  }, [client, setError]);
  useEffect(refreshConnections, [refreshConnections]);
  useEffect(() => {
    window.floem?.getConfig().then((c) => {
      if (c.startView && VIEWS.some((v) => v.id === c.startView)) setView(c.startView as View);
    });
  }, []);

  const tableCount = doc?.model.tablolar.length ?? 0;
  // İlk çalıştırmada boş belgeyle açılırsa hazır paketler (ör. SAP Business One) bir kez önerilir.
  const offeredPackages = useRef(false);
  useEffect(() => {
    if (!doc || offeredPackages.current) return;
    offeredPackages.current = true;
    if (!doc.path && tableCount === 0 && !localStorage.getItem(PACKAGES_OFFERED)) setPackagesOpen(true);
  }, [doc, tableCount]);
  function closePackages() {
    localStorage.setItem(PACKAGES_OFFERED, "1");
    setPackagesOpen(false);
  }
  const busy = job?.status === "running";
  const sourceIds = new Set(doc?.model.tablolar.map(t => t.sorgu?.kaynak));
  const sources = doc?.model.veri_kaynaklari.filter(s => sourceIds.has(s.id)) ?? [];

  async function reopen(c: Connection) {
    // Kayıtlı bağlantıyı Gezgin'de aç (şifre Windows'ta kayıtlı olmalı)
    try {
      const dbs = await client.databases(c.id);
      setNavigator({ ...c, databases: dbs, server_info: { version: "", edition: "", database: c.database ?? "", login: c.user ?? "" } });
    } catch (e) {
      setError(toUiError(e));
    }
  }

  async function startImport(connectionId: string, items: ImportItem[]) {
    try {
      trackJob(await client.startImport(connectionId, null, items));
      return true;
    } catch (e) {
      setError(toUiError(e));
      return false;
    }
  }

  async function loadFromNavigator(selection: SelectedObject[]) {
    if (!navigator) return;
    const ok = await startImport(
      navigator.id,
      selection.map((s) => ({ database: s.database, schema: s.schema, table: s.name, header_row: s.header_row })),
    );
    if (ok) setNavigator(null);
  }

  function openSql(connection: ConnectResult, database = connection.database) {
    setNavigator(null);
    setSqlSource({ id: connection.id, database, databases: connection.databases });
    setView("sql");
  }

  async function refresh(tables?: string[]) {
    try {
      trackJob(await client.startRefresh(tables));
    } catch (e) {
      setError(toUiError(e));
    }
  }

  return (
    <div className="app">
      <header className="titlebar">
        <img className="brand" src={brandLogo} alt="FloemData" />
        <span className="doc">
          {doc?.name ?? "…"}
          {doc?.dirty && <span className="dirty" title="Kaydedilmemiş değişiklikler var"> ●</span>}
        </span>
        {doc?.path && <span className="doc-path" title={doc.path}>{doc.path}</span>}
      <ApplicationThemeControl />
      </header>

      <nav className="ribbon" aria-label="Giriş">
        <div className="ribbon-group">
          <button className="ribbon-btn" onClick={() => void newDocument()} title="Ctrl+N">
            <FloemIcon name="add" size={22}/>Yeni
          </button>
          <button className="ribbon-btn" onClick={() => void open()} title="Ctrl+O">
            <FloemIcon name="open" size={22}/>Aç
          </button>
          <button className="ribbon-btn" onClick={() => void save()} title="Ctrl+S" disabled={busy}>
            <FloemIcon name="save" size={22}/>Kaydet
          </button>
          <button className="ribbon-btn" onClick={() => void save(true)} title="Ctrl+Shift+S" disabled={busy}>
            <FloemIcon name="save-as" size={22}/>Farklı kaydet
          </button>
          <span className="ribbon-label">Dosya</span>
        </div>
        {view === "rapor" && (tableCount > 0 || doc?.report.pages.some((p) => p.visuals.length > 0)) && <div className="ribbon-group">
          <div ref={setReportToolbar} />
          <span className="ribbon-label">Rapor</span>
        </div>}
        <div className="ribbon-group">
          <button className="ribbon-btn" onClick={() => setGetData("tables")}>
            <FloemIcon name="import" size={22}/>Veri al
          </button>
          <button
            className="ribbon-btn"
            onClick={() => setTransform({})}
            disabled={busy || !doc?.model.tablolar.some((t) => t.sorgu)}
            title="Floem Query düzenleyicisi: sütun böl, filtrele, birleştir…"
          >
            <FloemIcon name="transform" size={22}/>Verileri dönüştür
          </button>
          <button className="ribbon-btn" onClick={() => setView("sql")}>
            <FloemIcon name="sql" size={22}/>SQL sorgusu
          </button>
          <button className="ribbon-btn" onClick={() => setPackagesOpen(true)} disabled={busy}
            title="Hazır analiz paketleri: SAP Business One veri kümeleri ve raporları">
            <FloemIcon name="apps" size={22}/>Paketler
          </button>
          <ToolButton className="ribbon-btn" icon="connect" label="Bağlantıyı değiştir"
            onClick={() => setEditSourceDoc(doc!.id)} disabled={busy || !sources.length} />
          <ToolButton className="ribbon-btn" icon="refresh" label="Yenile · Tüm tabloları kaynaktan yeniden yükle"
            onClick={() => void refresh()}
            disabled={busy || !doc?.model.tablolar.some((t) => t.sorgu)}
          />
          <span className="ribbon-label">Veri</span>
        </div>
        <div className="ribbon-group">
          <button
            className="ribbon-btn"
            onClick={() => setPublishMode("publish")}
            disabled={busy || tableCount === 0}
            title="Raporu veya hazırlanmış veri kümesini yayımla"
          >
            <FloemIcon name="publish" size={22}/>Yayımla
          </button>
          <button className="ribbon-btn" title="Floemway ayarları" onClick={() => setPublishMode("settings")}>
            <FloemIcon name="gateway" size={22}/>FloemWay
          </button>
          <span className="ribbon-label">Paylaş</span>
        </div>
        <div className="ribbon-group">
          <button
            className="ribbon-btn"
            onClick={() => setMeasureEdit({ mode: "new", table: defaultMeasureTable() })}
            disabled={tableCount === 0}
            title="Yeni FDX ölçüsü (formül çubuğu)"
          >
            <FloemIcon name="add" size={22}/>Yeni ölçü
          </button>
          <button className="ribbon-btn" onClick={() => setDateDialog(true)} disabled={tableCount === 0} title="Takvim tablosu oluştur">
            <FloemIcon name="date-table" size={22}/>Tarih tablosu
          </button>
          <span className="ribbon-label">Hesaplamalar</span>
        </div>
        <div className="ribbon-group">
          <button className="ribbon-btn" onClick={() => setRolesOpen(true)} disabled={tableCount === 0}
            title="Satır düzeyi güvenlik rolleri ve FDX filtreleri">
            <FloemIcon name="security" size={22}/>Rolleri yönet
          </button>
          <button className="ribbon-btn" onClick={() => setViewAsOpen(true)} disabled={tableCount === 0}
            title="Raporu seçilen rollerin gözünden görüntüle">
            <FloemIcon name="preview" size={22}/>Farklı görüntüle
          </button>
          <span className="ribbon-label">Güvenlik</span>
        </div>
        <div className="ribbon-group">
          {connections.slice(0, 4).map((c) => (
            <button key={c.id} className="ribbon-btn small" onClick={() => reopen(c)} title="Gezgin'de aç">
              {c.server}
              <span className="muted">{c.auth === "windows" ? "Windows" : c.user}</span>
            </button>
          ))}
          {connections.length === 0 && <span className="muted pad">Henüz bağlantı yok</span>}
          <span className="ribbon-label">Son kaynaklar</span>
        </div>
      </nav>

      <div className="formula-slot">
        {measureEdit && (
          <FormulaBar
            key={measureEdit.mode === "edit" ? `e:${measureEdit.name}` : `n:${measureEdit.table}`}
            edit={measureEdit}
            onClose={() => setMeasureEdit(null)}
          />
        )}
      </div>

      <div className="workspace">
        <StudioNavigation label="Görünümler" storageKey="floem.desktop.nav.compact"
          items={VIEWS.map(v => ({ ...v, current: view === v.id }))} onSelect={id => setView(id as View)} />
        <main className="canvas">
          {(error || external || notice) && (
            <div className="floating-stack">
              {error && (
                <div className="floating-error">
                  <ErrorBox error={error} onClose={() => setError(null)} />
                </div>
              )}
              {external && (
                <div className="external-bar" role="alert">
                  <span>
                    {external.fromSave ? "Kaydedilmedi: " : ""}Bu dosya Floem dışında (ör. Floem MCP ile) değiştirildi.
                    Dış değişikliği alırsanız kaydedilmemiş değişiklikleriniz kaybolur.
                  </span>
                  <button onClick={() => void takeExternal()} disabled={opening}>Dış değişikliği al</button>
                  <button onClick={() => void keepMine()} disabled={opening}>
                    {external.fromSave ? "Benimkiyle üzerine yaz" : "Benimkini koru"}
                  </button>
                </div>
              )}
              {notice && !external && (
                <div className="external-bar info" role="status">
                  <span>{notice}</span>
                  <button className="link" onClick={() => setNotice(null)} aria-label="Kapat">✕</button>
                </div>
              )}
            </div>
          )}
          {view === "rapor" && tableCount > 0 && activeViewAs && (
            <div className="viewas-bar" role="status">
              <span>
                👁 Şu anda görüntülenen: <strong>{activeViewAs.roles.join(", ")}</strong>
                {activeViewAs.upn && <> · kullanıcı <strong>{activeViewAs.upn}</strong></>}
              </span>
              <button onClick={() => setViewAsOpen(true)}>Değiştir</button>
              <button onClick={() => setViewAs(null)}>Görüntülemeyi durdur</button>
            </div>
          )}
          {view === "rapor" && (tableCount > 0 || doc?.report.pages.some((p) => p.visuals.length > 0)) && (
            <ReportView
              key={doc?.id}
              viewAs={activeViewAs}
              toolbarTarget={reportToolbar}
              onEditMeasure={(name) => setMeasureEdit({ mode: "edit", name })}
            />
          )}
          {view === "rapor" && tableCount === 0 && !doc?.report.pages.some((p) => p.visuals.length > 0) && (
            <div className="empty-state">
              <h2>Rapora veri ekleyin</h2>
              <p>Başlamak için bir kaynağa bağlanın. Yüklediğiniz tablolar burada görselleştirilebilecek.</p>
              <div className="start-actions">
                <button className="tile" onClick={() => setGetData("tables")}>
                  <strong>Veri al</strong>
                  <span>SQL Server, HANA, SQLite veya REST</span>
                </button>
                <button className="tile" onClick={() => void open()}>
                  <strong>Dosya aç</strong>
                  <span>Floem veya Power BI · .pbip / .pbix</span>
                </button>
                <button className="tile" onClick={() => setPackagesOpen(true)}>
                  <strong>Hazır paket kur</strong>
                  <span>SAP Business One · veri kümeleri ve raporlar</span>
                </button>
              </div>
            </div>
          )}
          {view === "belge" && (activeViewAs ? <div className="empty-state">
            <h2>Rol önizlemesi açık</h2><p>Belge tasarımına dönmek için rol önizlemesini kapatın.</p>
            <button onClick={() => setViewAs(null)}>Farklı görüntülemeyi durdur</button>
          </div> : doc && <PrintDesigner key={doc.id} />)}
          {view === "model" && (
            <ModelView
              onGetData={() => setGetData("tables")}
              onRefreshTable={(t) => void refresh([t])}
              onTransformTable={(t) => setTransform({ table: t })}
              onEditMeasure={(name) => setMeasureEdit({ mode: "edit", name })}
              onNewMeasure={(table) => setMeasureEdit({ mode: "new", table })}
            />
          )}
          {view === "sql" && (
            <SqlView
              connections={connections}
              source={sqlSource}
              onSourceChange={setSqlSource}
              onNewConnection={() => setGetData("sql")}
              onImport={(connectionId, database, sql, name) => startImport(connectionId, [{ database, sql, name }])}
              onProcedure={(connectionId, item) => startImport(connectionId, [item])}
            />
          )}
          {view === "veri" && tableCount > 0 && (
            <DataView
              key={doc?.id}
              onRefreshTable={(t) => void refresh([t])}
              onTransformTable={(t) => setTransform({ table: t })}
              onNewMeasure={(table) => setMeasureEdit({ mode: "new", table })}
            />
          )}
          {view === "veri" && tableCount === 0 && (
            <div className="empty-state">
              <h2>Tablo görünümü</h2>
              <p>Modelde henüz tablo yok. Veri al ile tabloları yükleyin.</p>
              <button className="primary" onClick={() => setGetData("tables")}>
                Veri al
              </button>
            </div>
          )}
        </main>
      </div>

      {doc && editSourceDoc === doc.id && sources.length > 0 && <DataSourceDialog
        sources={sources} connections={connections} onClose={() => setEditSourceDoc("")}
        onConnected={c => setConnections(current => [...current.filter(item => item.id !== c.id), c])} />}
      {getData && (
        <GetDataDialog
          initialMode={getData}
          onClose={() => setGetData(null)}
          onConnected={(c, mode) => {
            setGetData(null);
            setConnections((current) => [...current.filter((item) => item.id !== c.id), c]);
            if (mode === "sql") openSql(c);
            else setNavigator(c);
          }}
        />
      )}
      {navigator && <Navigator connection={navigator} onClose={() => setNavigator(null)} onLoad={loadFromNavigator}
        onOpenSql={(database) => openSql(navigator, database)} />}
      {opening && <ModalBackdrop className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Dosya açılıyor"><div className="modal" role="status" aria-busy="true"><h2><span className="loading-spinner" aria-hidden="true" /> Dosya açılıyor…</h2><p>Power BI dosyalarında yerleşim, model ve gömülü veri aktarımı biraz sürebilir.</p></div></ModalBackdrop>}
      {job && <JobDialog onShowModel={() => setView("model")} />}
      {publishMode && <PublishDialog mode={publishMode} onClose={() => setPublishMode(null)} />}
      {rolesOpen && <RolesDialog onClose={() => setRolesOpen(false)} />}
      {packagesOpen && <PackageDialog connections={connections} onClose={closePackages}
        onConnected={c => setConnections(current => [...current.filter(item => item.id !== c.id), c])}
        onInstalled={() => { closePackages(); setView("rapor"); }} />}
      {viewAsOpen && (
        <ViewAsDialog
          current={activeViewAs}
          onClose={() => setViewAsOpen(false)}
          onApply={(v) => {
            setViewAs(v);
            setViewAsOpen(false);
            setView("rapor");
          }}
        />
      )}
      {transform && <FloemQueryEditor initialTable={transform.table} onClose={() => setTransform(null)} />}
      {dateDialog && (
        <DateTableDialog
          onClose={() => setDateDialog(false)}
          onDone={() => {
            setDateDialog(false);
            setView("model");
          }}
        />
      )}
    </div>
  );
}
