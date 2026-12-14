import { ModalBackdrop } from "@floem/designer/src/ModalBackdrop";
import type { AnalyticsPackage, Connection, PackageCheck } from "@floem/client";
import { useEffect, useState, type FormEvent } from "react";
import { toUiError, useClient, useConnectorCatalog, type UiError } from "../api";
import { useDocument } from "../document";
import { ErrorBox } from "./ErrorBox";
import { GetDataDialog } from "./GetDataDialog";

interface Props {
  connections: Connection[];
  onConnected(connection: Connection): void;
  onInstalled(): void;
  onClose(): void;
}

const DISCARD = "Kaydedilmemiş değişiklikler kaybolacak. Devam edilsin mi?";

/** Hazır analiz paketi kurulumu: kaynak veritabanını seç, uygunluğu denetle, modülleri seç, kur. */
export function PackageDialog({ connections, onConnected, onInstalled, onClose }: Props) {
  const client = useClient();
  const catalog = useConnectorCatalog();
  const { doc, setDoc, trackJob } = useDocument();
  const [packages, setPackages] = useState<AnalyticsPackage[] | null>(null);
  const [packageId, setPackageId] = useState("");
  const [connectionId, setConnectionId] = useState("");
  const [databases, setDatabases] = useState<string[]>([]);
  const [database, setDatabase] = useState("");
  const [check, setCheck] = useState<PackageCheck | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState<"" | "databases" | "check" | "install">("");
  const [error, setError] = useState<UiError | null>(null);
  const pkg = packages?.find(p => p.id === packageId);
  // SAP HANA'da şirket verisi ayrı bir veritabanında değil, şirket şemasındadır.
  const schemaBased = pkg?.kaynakTuru === "hana";
  const options = connections.filter(c => c.kind === pkg?.kaynakTuru);

  useEffect(() => {
    client.listPackages().then(list => {
      setPackages(list);
      setPackageId(list[0]?.id ?? "");
      setSelected(new Set(list[0]?.moduller.map(m => m.id) ?? []));
    }).catch(e => setError(toUiError(e)));
  }, [client]);

  async function chooseConnection(id: string, preferred?: string | null) {
    setConnectionId(id);
    setCheck(null);
    setDatabases([]);
    setDatabase("");
    setError(null);
    if (!id) return;
    setBusy("databases");
    try {
      const list = await client.databases(id);
      setDatabases(list);
      const current = preferred ?? connections.find(c => c.id === id)?.database ?? "";
      setDatabase(list.includes(current) ? current : "");
    } catch (e) {
      setError(toUiError(e));
    } finally {
      setBusy("");
    }
  }

  async function runCheck() {
    if (!pkg || !connectionId || !database) return;
    setBusy("check");
    setError(null);
    try {
      const result = await client.checkPackage(pkg.id, connectionId, database);
      setCheck(result);
      // Hazır olmayan modüller seçimden çıkar; zorunlu modül her zaman kurulur.
      setSelected(current => new Set(pkg.moduller.filter(m =>
        m.zorunlu || (current.has(m.id) && result.modules.find(r => r.id === m.id)?.ok)).map(m => m.id)));
    } catch (e) {
      setError(toUiError(e));
    } finally {
      setBusy("");
    }
  }

  async function install(e: FormEvent) {
    e.preventDefault();
    if (!pkg || !check?.ok || busy) return;
    if (doc?.dirty && !window.confirm(DISCARD)) return;
    setBusy("install");
    setError(null);
    try {
      const result = await client.installPackage(pkg.id, connectionId, database,
        pkg.moduller.filter(m => !m.zorunlu && selected.has(m.id)).map(m => m.id));
      setDoc(result.document);
      trackJob(result.job);
      onInstalled();
    } catch (e) {
      setError(toUiError(e));
      setBusy("");
    }
  }

  function toggle(id: string) {
    setSelected(current => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }

  if (adding && pkg) return <GetDataDialog sourceKind={pkg.kaynakTuru} onClose={() => setAdding(false)}
    onConnected={c => { onConnected(c); setAdding(false); void chooseConnection(c.id, c.database); }} />;
  const status = (id: string) => check?.modules.find(m => m.id === id);
  return <ModalBackdrop role="dialog" aria-modal="true" aria-label="Hazır analiz paketleri" className="modal-backdrop">
    <form className="modal package-dialog" onSubmit={install} aria-label="Hazır analiz paketleri">
      <header className="modal-head"><h2>Hazır analiz paketleri</h2>
        <button type="button" className="link" onClick={onClose} disabled={busy === "install"} aria-label="Kapat">✕</button>
      </header>
      <div className="modal-body form">
        {!packages && !error && <p role="status">Paketler yükleniyor…</p>}
        {packages && <div className="package-list" role="radiogroup" aria-label="Paket">
          {packages.map(p => <label key={p.id} className={"package-card" + (p.id === packageId ? " selected" : "")}>
            <input type="radio" name="package" value={p.id} checked={p.id === packageId} disabled={!!busy}
              onChange={() => { setPackageId(p.id); setCheck(null); setSelected(new Set(p.moduller.map(m => m.id))); }} />
            <span><strong>{p.ad}</strong> <span className="muted">· sürüm {p.surum}</span>
              <small>{p.aciklama}</small></span>
          </label>)}
        </div>}
        {pkg && <>
          <label>Kaynak bağlantısı
            <select required value={connectionId} disabled={!!busy} onChange={e => void chooseConnection(e.target.value)}>
              <option value="">{catalog.label(pkg.kaynakTuru)} bağlantısı seçin</option>
              {options.map(c => <option key={c.id} value={c.id}>
                {c.server || c.id}{c.database && " · " + c.database}{c.user && " · " + c.user}</option>)}
            </select>
          </label>
          <label>{schemaBased ? "Şirket şeması" : "Şirket veritabanı"}
            <select required value={database} disabled={!!busy || !connectionId}
              onChange={e => { setDatabase(e.target.value); setCheck(null); }}>
              <option value="">{busy === "databases" ? (schemaBased ? "Şemalar alınıyor…" : "Veritabanları alınıyor…")
                : (schemaBased ? "Şema seçin" : "Veritabanı seçin")}</option>
              {databases.map(d => <option key={d} value={d}>{d}</option>)}
            </select>
          </label>
          <fieldset className="package-modules" disabled={!!busy}>
            <legend>Modüller {check && <span className="muted">· {check.ok ? (schemaBased ? "şema uygun" : "veritabanı uygun")
              : "temel tablolar eksik"}</span>}</legend>
            {pkg.moduller.map(m => {
              const s = status(m.id);
              const unavailable = s && !s.ok;
              return <label key={m.id} className={"package-module" + (unavailable ? " unavailable" : "")}>
                <input type="checkbox" checked={m.zorunlu || (selected.has(m.id) && !unavailable)}
                  disabled={m.zorunlu || !!unavailable} onChange={() => toggle(m.id)} />
                <span>
                  <strong>{m.ad}</strong>{m.zorunlu && <span className="muted"> · her zaman kurulur</span>}
                  {s && <span className={s.ok ? "package-ok" : "package-fail"}>{s.ok ? " ✓ hazır" : " ✕ kurulamaz"}</span>}
                  <small>{m.aciklama} · {m.tablolar.length} veri kümesi{m.sayfalar.length > 0 && ` · ${m.sayfalar.length} rapor sayfası`}</small>
                  {unavailable && <small className="package-error" title={s.errors.map(x => `${x.table}: ${x.error}`).join("\n")}>
                    {s.errors[0].table}: {s.errors[0].error}{s.errors.length > 1 && ` (+${s.errors.length - 1})`}</small>}
                </span>
              </label>;
            })}
          </fieldset>
          <p className="hint">Kurulum yeni bir rapor açar; seçilen modüllerin veri kümeleri, ölçüleri ve rapor sayfaları
            oluşturulur ve veriler bu {schemaBased ? "şemadan" : "veritabanından"} yalnızca okunarak (SELECT) yüklenir.</p>
        </>}
        {error && <ErrorBox error={error} />}
      </div>
      <footer className="modal-foot">
        {pkg && <button type="button" onClick={() => setAdding(true)} disabled={!!busy}>Yeni {catalog.label(pkg.kaynakTuru)} bağlantısı</button>}
        <button type="button" onClick={() => void runCheck()} disabled={!!busy || !pkg || !connectionId || !database}>
          {busy === "check" ? "Denetleniyor…" : "Uygunluğu denetle"}</button>
        <button className="primary" disabled={!!busy || !check?.ok}>{busy === "install" ? "Kuruluyor…" : "Paketi kur"}</button>
      </footer>
    </form>
  </ModalBackdrop>;
}
