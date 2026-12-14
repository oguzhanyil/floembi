import { FloemIcon } from "@floem/report/src/FloemIcon";
import {
  FloemApiError, type DataCenterFile, type DataCenterKey, type DataCenterNewKey, type DataCenterOverview,
} from "@floem/client";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { useLive, useSession } from "./session";

/**
 * Veri Merkezi (sistem yöneticisi): Floem SAP Aktarım'ın müşteri sunucularından gönderdiği .floem dosyaları.
 * Dosya indirilip Floem BI Desktop'ta sunucuya bağlanmadan açılır. Aktarım anahtarı yalnızca yükleme yapar.
 */

const dateFmt = new Intl.DateTimeFormat("tr-TR", { dateStyle: "medium", timeStyle: "short" });
const dayFmt = new Intl.DateTimeFormat("tr-TR", { dateStyle: "medium" });
const numberFmt = new Intl.NumberFormat("tr-TR");
const decimalFmt = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1 });
const when = (iso: string) => dateFmt.format(new Date(iso));
const size = (bytes: number) => bytes >= 1024 ** 3 ? `${decimalFmt.format(bytes / 1024 ** 3)} GB`
  : `${decimalFmt.format(bytes / 1024 ** 2)} MB`;
const SOURCE: Record<string, string> = { sqlserver: "SQL Server", hana: "SAP HANA" };
const KEY_STATUS: Record<DataCenterKey["status"], string> = { active: "Etkin", expired: "Süresi doldu", revoked: "İptal edildi" };
const DURATIONS = [30, 90, 180, 365];

interface Err { message: string; detail?: string }
function toErr(e: unknown): Err {
  if (e instanceof FloemApiError) return { message: e.message, detail: e.detail };
  return { message: "İşlem tamamlanamadı. Bağlantıyı kontrol edip tekrar deneyin." };
}

function Copy({ value, label }: { value: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" className="link" aria-label={`${label} kopyala`} onClick={() => {
      void navigator.clipboard?.writeText(value).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); });
    }}>
      <FloemIcon name={done ? "check" : "copy"} size={16} />{done ? "Kopyalandı" : "Kopyala"}
    </button>
  );
}

export default function DataCenterPage() {
  const { client, guard } = useSession();
  const [data, setData] = useState<DataCenterOverview | null>(null);
  const [error, setError] = useState<Err | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [name, setName] = useState("");
  const [days, setDays] = useState(90);
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<DataCenterNewKey | null>(null);
  const [working, setWorking] = useState<string | null>(null);

  const load = useCallback(() => {
    guard(client.dataCenter()).then(setData).catch(e => setError(toErr(e)));
  }, [client, guard]);
  useEffect(load, [load]);
  // Yeni dosya geldiğinde sayfa kendiliğinden yenilenir; yükleme sürerken ilerleme de güncellenir.
  useLive(e => { if (e.type === "data-center") load(); });
  const uploading = !!data?.files.some(f => f.status !== "ready");
  useEffect(() => {
    if (!uploading) return;
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [uploading, load]);

  async function createKey(e: FormEvent) {
    e.preventDefault();
    setCreating(true);
    setError(null);
    setFlash(null);
    try {
      setCreated(await guard(client.createCollectionKey(name.trim(), days)));
      setName("");
      load();
    } catch (err) {
      setError(toErr(err));
    } finally {
      setCreating(false);
    }
  }

  async function revoke(k: DataCenterKey) {
    if (!window.confirm(`"${k.name}" anahtarı iptal edilsin mi? Bu anahtarla yapılan aktarımlar artık kabul edilmez.`)) return;
    setError(null);
    try {
      await guard(client.revokeCollectionKey(k.id));
      if (created?.id === k.id) setCreated(null);
      setFlash(`"${k.name}" anahtarı iptal edildi`);
      load();
    } catch (err) {
      setError(toErr(err));
    }
  }

  async function download(f: DataCenterFile) {
    setWorking(f.id);
    setError(null);
    try {
      const { url, filename } = await guard(client.collectedFileDownload(f.id));
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (err) {
      setError(toErr(err));
    } finally {
      setWorking(null);
    }
  }

  async function remove(f: DataCenterFile) {
    if (!window.confirm(`${f.file_name} silinsin mi? Dosya sunucudan kalıcı olarak kaldırılır.`)) return;
    setWorking(f.id);
    setError(null);
    try {
      await guard(client.deleteCollectedFile(f.id));
      setFlash(`${f.file_name} silindi`);
      load();
    } catch (err) {
      setError(toErr(err));
    } finally {
      setWorking(null);
    }
  }

  const files = useMemo(() => {
    const q = search.trim().toLocaleLowerCase("tr");
    const all = data?.files ?? [];
    if (!q) return all;
    return all.filter(f => [f.file_name, f.key_name, f.info.company, f.info.database, f.info.server, f.info.machine]
      .some(v => v?.toLocaleLowerCase("tr").includes(q)));
  }, [data, search]);

  if (!data) {
    return <div className="page-wrap">{error ? <div className="error-box" role="alert"><strong>{error.message}</strong></div>
      : <p className="muted">Yükleniyor…</p>}</div>;
  }
  const ready = data.files.filter(f => f.status === "ready");
  const companies = new Set(ready.map(f => f.info.company || f.info.database || f.file_name));

  return (
    <div className="page-wrap admin data-center">
      <h1>Veri Merkezi</h1>
      <p className="muted">
        Floem SAP Aktarım ile müşteri sunucularından gönderilen veri dosyaları burada toplanır. Dosyayı indirip
        Floem BI Desktop'ta açın: anlam modeli, rapor sayfaları ve veri içindedir; sunucu bağlantısı gerekmez.
      </p>

      <div className="dc-tiles">
        <div><strong>{ready.length}</strong><span>veri dosyası</span></div>
        <div><strong>{companies.size}</strong><span>şirket</span></div>
        <div><strong>{size(ready.reduce((n, f) => n + f.size, 0))}</strong><span>toplam boyut</span></div>
        <div><strong>{ready[0] ? when(ready[0].completed_at ?? ready[0].created_at) : "—"}</strong><span>son gelen</span></div>
      </div>

      {error && <div className="error-box" role="alert"><strong>{error.message}</strong>{error.detail && <span className="small">{error.detail}</span>}</div>}
      {flash && <p className="ok-text" role="status">✓ {flash}</p>}

      <div className="dc-head">
        <h2>Gelen veri dosyaları</h2>
        {data.files.length > 3 && <input type="search" value={search} placeholder="Şirket, anahtar ya da bilgisayar ara"
          aria-label="Dosyalarda ara" onChange={e => setSearch(e.target.value)} />}
      </div>
      {data.files.length === 0 ? (
        <div className="dc-empty">
          <FloemIcon name="database" size={28} />
          <div>
            <strong>Henüz dosya gelmedi</strong>
            <p className="muted">Aşağıdan bir aktarım anahtarı oluşturun ve müşterinin SAP sunucusunda Floem SAP Aktarım'ı
              çalıştırırken Hedef adımında bu adresi ve anahtarı girin. Aktarım bitince dosya burada kendiliğinden görünür.</p>
          </div>
        </div>
      ) : (
        <div className="studio-scroll">
          <table className="items compact dc-files">
            <thead>
              <tr><th>Şirket</th><th>SAP kaynağı</th><th>İçerik</th><th>Gönderen</th><th>Geldi</th><th /></tr>
            </thead>
            <tbody>
              {files.map(f => {
                const i = f.info;
                const busy = working === f.id;
                return (
                  <tr key={f.id} className="static">
                    <td>
                      <strong>{i.company || i.database || f.file_name}</strong>
                      <div className="muted small">{f.file_name}</div>
                    </td>
                    <td>
                      {SOURCE[i.source_kind ?? ""] ?? (i.source_kind || "—")}{i.database && <> · {i.database}</>}
                      {i.server && <div className="muted small">{i.server}</div>}
                    </td>
                    <td>
                      {f.status === "ready" ? (
                        <>
                          {i.tables ?? "?"} tablo · {numberFmt.format(i.rows ?? 0)} satır · {i.pages ?? 0} sayfa
                          <div className="muted small" title={(i.modules ?? []).join(", ")}>{size(f.size)}
                            {i.modules?.length ? <> · {i.modules.length} modül</> : null}</div>
                        </>
                      ) : (
                        <span className="dc-progress">
                          {f.status === "verifying" ? "Denetleniyor…" : `Yükleniyor · %${Math.floor(f.received * 100 / Math.max(f.size, 1))}`}
                          <span className="bar"><span style={{ width: `${Math.floor(f.received * 100 / Math.max(f.size, 1))}%` }} /></span>
                        </span>
                      )}
                    </td>
                    <td>
                      {f.key_name}
                      {i.machine && <div className="muted small">{i.machine}</div>}
                    </td>
                    <td>{when(f.completed_at ?? f.created_at)}</td>
                    <td className="actions">
                      {f.status === "ready" && (
                        <button type="button" className="primary" disabled={busy} title="Floem BI Desktop'ta açılır"
                          onClick={() => void download(f)}><FloemIcon name="download" size={16} /> {busy ? "Hazırlanıyor…" : "İndir"}</button>
                      )}
                      <button type="button" className="link danger" disabled={busy || f.status === "verifying"} onClick={() => void remove(f)}>Sil</button>
                    </td>
                  </tr>
                );
              })}
              {files.length === 0 && <tr className="static"><td colSpan={6} className="muted">Aramayla eşleşen dosya yok.</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      <h2>Aktarım anahtarları</h2>
      <form className="form-card" onSubmit={createKey}>
        <p className="muted">Her müşteri ya da sunucu için ayrı anahtar oluşturun. Anahtar yalnızca bu Veri Merkezi'ne dosya
          yükleyebilir; dosyaları göremez, indiremez ya da silemez. İptal ettiğiniz anahtar hemen geçersiz olur.</p>
        <div className="dc-key-form">
          <label>Ad<input value={name} onChange={e => setName(e.target.value)} required maxLength={120} placeholder="ör. Deneme A.Ş. – merkez sunucu" /></label>
          <label>Geçerlilik
            <select value={days} onChange={e => setDays(Number(e.target.value))}>
              {DURATIONS.map(d => <option key={d} value={d}>{d} gün</option>)}
            </select>
          </label>
          <button className="primary" disabled={creating || !name.trim()}><FloemIcon name="key" size={16} /> {creating ? "Oluşturuluyor…" : "Anahtar oluştur"}</button>
        </div>
        {created && (
          <div className="dc-new-key" role="status">
            <strong><FloemIcon name="success" size={16} /> "{created.name}" anahtarı oluşturuldu. Anahtarı şimdi kopyalayın; bir daha gösterilmez.</strong>
            <dl>
              <dt>Floem BI adresi</dt>
              <dd><code>{created.server_url}</code><Copy value={created.server_url} label="Adresi" /></dd>
              <dt>Aktarım anahtarı</dt>
              <dd><code>{created.token}</code><Copy value={created.token} label="Anahtarı" /></dd>
              <dt>Geçerlilik</dt>
              <dd>{dayFmt.format(new Date(created.expires_at))} tarihine kadar</dd>
            </dl>
            <p className="muted small">Floem SAP Aktarım'da Hedef adımında "Floem BI Veri Merkezi'ne gönder"i seçip bu iki bilgiyi girin.
              Zamanlanmış görev için anahtarı FLOEM_MERKEZ_ANAHTARI ortam değişkenine yazın ya da arayüzde "hatırla"yı seçin.</p>
            <button type="button" className="link" onClick={() => setCreated(null)}>Kapat</button>
          </div>
        )}
      </form>
      {data.keys.length > 0 && (
        <table className="items compact">
          <thead>
            <tr><th>Anahtar</th><th>Durum</th><th>Son kullanım</th><th>Geçerlilik</th><th>Dosya</th><th /></tr>
          </thead>
          <tbody>
            {data.keys.map(k => (
              <tr key={k.id} className="static">
                <td>{k.name}<div className="muted small">{k.created_by ?? "—"} · {when(k.created_at)}</div></td>
                <td><span className={"dc-key-status " + k.status}>{KEY_STATUS[k.status]}</span></td>
                <td>{k.last_used_at ? when(k.last_used_at) : <span className="muted">Kullanılmadı</span>}</td>
                <td>{dayFmt.format(new Date(k.expires_at))}</td>
                <td>{k.files}</td>
                <td className="actions">{k.status === "active" &&
                  <button type="button" className="link danger" onClick={() => void revoke(k)}>İptal et</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
