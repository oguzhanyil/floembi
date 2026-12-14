import { FloemIcon } from "@floem/report/src/FloemIcon";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import brandLogo from "../../../branding/floemdata-horizontal-dark.png";
import {
  api, ApiError, type Auth, type CheckResult, type Company, type Connected, type KeyCheck, type Kind, type Progress,
  type Start,
} from "./api";

type Step = 1 | 2 | 3 | 4;
interface UiError { message: string; detail?: string; code?: string }

const numberFmt = new Intl.NumberFormat("tr-TR");
const decimalFmt = new Intl.NumberFormat("tr-TR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const dateFmt = new Intl.DateTimeFormat("tr-TR", { dateStyle: "long" });
const today = () => new Date().toISOString().slice(0, 10);
const megabytes = (bytes: number) => `${decimalFmt.format(bytes / 1024 / 1024)} MB`;
const fileStem = (text: string) => text.replace(/[<>:"/\\|?*\x00-\x1f]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 80) || "SAP";
const RUNNING = new Set(["okuma", "gonderim"]);

function duration(seconds: number) {
  const s = Math.max(0, Math.round(seconds));
  return s < 60 ? `${s} sn` : `${Math.floor(s / 60)} dk ${s % 60} sn`;
}

function toUiError(e: unknown): UiError {
  if (e instanceof ApiError) return { message: e.message, detail: e.detail, code: e.code };
  return { message: "Beklenmeyen bir hata oluştu", detail: String(e) };
}

function ErrorBox({ error }: { error: UiError }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="error-box" role="alert">
      <FloemIcon name="error" />
      <div>
        <strong>{error.message}</strong>
        {error.detail && <button type="button" className="link" onClick={() => setOpen(!open)}>{open ? "Ayrıntıyı gizle" : "Ayrıntı"}</button>}
        {open && error.detail && <pre>{error.detail}</pre>}
      </div>
    </div>
  );
}

function Spinner() {
  return <span className="spinner" aria-hidden="true" />;
}

const STEPS: { id: Step; title: string; icon: string }[] = [
  { id: 1, title: "SAP sunucusu", icon: "connection" },
  { id: 2, title: "Şirket ve modüller", icon: "database" },
  { id: 3, title: "Hedef", icon: "publish" },
  { id: 4, title: "Aktarım", icon: "run" },
];

export function App() {
  const [start, setStart] = useState<Start | null>(null);
  const [bootError, setBootError] = useState<UiError | null>(null);
  const [step, setStep] = useState<Step>(1);
  const [error, setError] = useState<UiError | null>(null);
  const [busy, setBusy] = useState<"" | "connect" | "check" | "key" | "start" | "send">("");

  // 1 · bağlantı
  const [kind, setKind] = useState<Kind>("sqlserver");
  const [server, setServer] = useState("");
  const [auth, setAuth] = useState<Auth>("sql");
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [verifyCert, setVerifyCert] = useState(false);
  const [connected, setConnected] = useState<Connected | null>(null);

  // 2 · şirket ve modüller
  const [database, setDatabase] = useState("");
  const [company, setCompany] = useState("");
  const [typedDb, setTypedDb] = useState("");
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  // 3 · hedef
  const [sendRemote, setSendRemote] = useState(true);
  const [address, setAddress] = useState("");
  const [key, setKey] = useState("");
  const [editKey, setEditKey] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [remember, setRemember] = useState(true);
  const [keyCheck, setKeyCheck] = useState<KeyCheck | null>(null);
  const [saveLocal, setSaveLocal] = useState(true);
  const [localPath, setLocalPath] = useState("");
  const [pathEdited, setPathEdited] = useState(false);
  const [overwrite, setOverwrite] = useState(false);
  const [askOverwrite, setAskOverwrite] = useState(false);

  // 4 · aktarım
  const [progress, setProgress] = useState<Progress | null>(null);

  useEffect(() => {
    api<Start>("GET", "/api/baslangic").then(s => {
      setStart(s);
      const a = s.ayarlar;
      if (a.tur) setKind(a.tur);
      if (a.sunucu) setServer(a.sunucu);
      if (a.kimlik) setAuth(a.kimlik);
      if (a.kullanici) setUser(a.kullanici);
      if (a.veritabani) setTypedDb(a.veritabani);
      setAddress(a.merkez_adresi || s.varsayilan_adres);
      if (a.merkez_etkin !== undefined) setSendRemote(a.merkez_etkin);
      if (a.yerel_etkin !== undefined) setSaveLocal(a.yerel_etkin);
      setEditKey(!s.anahtar_kayitli);
      setRemember(true);
    }).catch(e => setBootError(toUiError(e)));
  }, []);

  const pkg = start?.paketler[kind];
  const running = progress !== null && RUNNING.has(progress.asama);
  const savedKeyInUse = !!start?.anahtar_kayitli && !editKey;

  // Aktarım sürerken pencere kapatılmak istenirse tarayıcı onay sorar.
  useEffect(() => {
    if (!running) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [running]);

  const poll = useRef<number | null>(null);
  const follow = useCallback(() => {
    if (poll.current) window.clearInterval(poll.current);
    poll.current = window.setInterval(async () => {
      try {
        const p = await api<Progress>("GET", "/api/ilerleme");
        setProgress(p);
        if (!RUNNING.has(p.asama) && poll.current) {
          window.clearInterval(poll.current);
          poll.current = null;
        }
      } catch (e) {
        setError(toUiError(e));
      }
    }, 400);
  }, []);
  useEffect(() => () => { if (poll.current) window.clearInterval(poll.current); }, []);

  async function connect(e?: FormEvent) {
    e?.preventDefault();
    setBusy("connect");
    setError(null);
    try {
      const result = await api<Connected>("POST", "/api/baglan", {
        tur: kind, sunucu: server, kimlik: kind === "hana" ? "sql" : auth, kullanici: user, sifre: password,
        sertifika_dogrula: verifyCert,
      });
      setConnected(result);
      setCheck(null);
      setDatabase("");
      setStep(2);
      const remembered = result.sirketler.find(c => c.veritabani === start?.ayarlar.veritabani);
      if (remembered) void chooseCompany(remembered);
      else if (result.sirketler.length === 1) void chooseCompany(result.sirketler[0]);
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusy("");
    }
  }

  async function chooseCompany(c: Company) {
    setDatabase(c.veritabani);
    setCompany(c.ad);
    setCheck(null);
    setError(null);
    setBusy("check");
    try {
      const result = await api<CheckResult>("POST", "/api/denetle", { veritabani: c.veritabani });
      setCheck(result);
      setSelected(new Set(result.modules.filter(m => m.ok).map(m => m.id)));
      if (!pathEdited) {
        const folder = start?.ayarlar.yerel_klasor || start?.varsayilan_klasor || "";
        setLocalPath(`${folder}\\${fileStem(c.ad || c.veritabani)}-${today()}.floem`);
      }
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusy("");
    }
  }

  async function testKey() {
    setBusy("key");
    setError(null);
    setKeyCheck(null);
    try {
      setKeyCheck(await api<KeyCheck>("POST", "/api/merkez/dene", { adres: address, anahtar: savedKeyInUse ? null : key }));
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusy("");
    }
  }

  const remote = () => ({ etkin: sendRemote, adres: address, anahtar: savedKeyInUse ? null : key, hatirla: remember });

  async function begin() {
    setBusy("start");
    setError(null);
    try {
      await api("POST", "/api/aktar", {
        veritabani: database, sirket: company, moduller: [...selected],
        yerel: { etkin: saveLocal, yol: localPath, uzerine_yaz: overwrite }, merkez: remote(),
      });
      setAskOverwrite(false);
      setProgress({ asama: "okuma", tablolar: [] });
      setStep(4);
      follow();
    } catch (err) {
      const ui = toUiError(err);
      if (ui.code === "file_exists") setAskOverwrite(true);
      setError(ui);
    } finally {
      setBusy("");
    }
  }

  async function resend() {
    setBusy("send");
    setError(null);
    try {
      await api("POST", "/api/gonder", remote());
      setProgress(p => ({ ...(p ?? { asama: "gonderim" }), asama: "gonderim", hata: null }));
      follow();
    } catch (err) {
      setError(toUiError(err));
    } finally {
      setBusy("");
    }
  }

  async function open(target: "klasor" | "desktop" | "merkez", page?: string) {
    setError(null);
    try {
      await api("POST", "/api/ac", { hedef: target, sayfa: page ?? "" });
    } catch (err) {
      setError(toUiError(err));
    }
  }

  async function closeTool() {
    await api("POST", "/api/kapat").catch(() => undefined);
    window.close();
  }

  const moduleChecks = useMemo(() => new Map(check?.modules.map(m => [m.id, m]) ?? []), [check]);
  const chosen = pkg?.moduller.filter(m => selected.has(m.id)) ?? [];
  const tableCount = chosen.reduce((n, m) => n + (moduleChecks.get(m.id)?.tables ?? 0), 0);
  const pageCount = chosen.reduce((n, m) => n + m.sayfalar, 0);
  const remoteReady = !sendRemote || (address.trim() !== "" && (savedKeyInUse || key.trim().startsWith("fdc_")));
  const localReady = !saveLocal || localPath.trim() !== "";
  const canStart = (sendRemote || saveLocal) && remoteReady && localReady && !!check?.ok;

  if (bootError) return <div className="boot"><ErrorBox error={bootError} /></div>;
  if (!start || !pkg) return <div className="boot"><Spinner /> Yükleniyor…</div>;

  const done = (s: Step) => (s === 1 && !!connected) || (s === 2 && !!check?.ok && selected.size > 0)
    || (s === 3 && step === 4) || (s === 4 && progress?.asama === "bitti");
  const reachable = (s: Step) => !running && (s === 1 || (s === 2 && !!connected) || (s === 3 && !!check?.ok)
    || (s === 4 && progress !== null));
  const subtitle: Record<Step, string> = {
    1: connected ? server : "Bağlantı bilgileri",
    2: database ? (company || database) : "Şirketi seçin",
    3: [sendRemote && "Veri Merkezi", saveLocal && "bu bilgisayar"].filter(Boolean).join(" + ") || "Seçilmedi",
    4: progress ? { bekliyor: "Bekliyor", okuma: "SAP okunuyor…", gonderim: "Gönderiliyor…", bitti: "Tamamlandı",
      hata: "Hata", iptal: "İptal edildi" }[progress.asama] : "Başlamadı",
  };

  return (
    <div className="app">
      <header className="titlebar">
        <img className="brand" src={brandLogo} alt="FloemData" />
        <span className="product">SAP Aktarım</span>
        <span className="spacer" />
        <span className="version">{start.baslik} {start.surum}</span>
      </header>
      <div className="layout">
        <nav className="steps" aria-label="Adımlar">
          {STEPS.map(s => (
            <button key={s.id} type="button" className={"step" + (step === s.id ? " current" : "") + (done(s.id) ? " done" : "")}
              disabled={!reachable(s.id)} aria-current={step === s.id ? "step" : undefined} onClick={() => { setError(null); setStep(s.id); }}>
              <span className="step-mark">{done(s.id) && step !== s.id ? <FloemIcon name="check" size={16} /> : s.id}</span>
              <span className="step-text"><strong>{s.title}</strong><small>{subtitle[s.id]}</small></span>
            </button>
          ))}
          <div className="steps-note">
            <FloemIcon name="lock" size={16} />
            <span>SAP verisi yalnızca okunur. Şifreler dosyaya yazılmaz.</span>
          </div>
        </nav>

        <main className="panel">
          {step === 1 && (
            <form className="page" onSubmit={connect}>
              <PageHead icon="connection" title="SAP Business One sunucusu"
                lead="Şirket veritabanına bağlanın. Sorgular yalnızca okur; SQL Server'da salt okunur bağlantı kullanılır." />
              <div className="page-body">
                <div className="source-types" role="radiogroup" aria-label="Veritabanı türü">
                  {([["sqlserver", "SQL Server", "sql-server", "SAP Business One for SQL Server"],
                    ["hana", "SAP HANA", "hana", "SAP Business One for HANA"]] as const).map(([id, label, icon, note]) => (
                    <button key={id} type="button" role="radio" aria-checked={kind === id} className={kind === id ? "active" : ""}
                      onClick={() => { setKind(id); setConnected(null); setCheck(null); }}>
                      <FloemIcon name={icon} size={22} /><span><strong>{label}</strong><small>{note}</small></span>
                    </button>
                  ))}
                </div>
                <label>Sunucu
                  <input value={server} onChange={e => setServer(e.target.value)} autoFocus required
                    placeholder={kind === "sqlserver" ? "SAPSRV\\SQL2019 ya da sunucu,1433" : "hana-sunucu:30015"} />
                </label>
                {kind === "sqlserver" && (
                  <div className="segmented" role="radiogroup" aria-label="Kimlik doğrulama">
                    {([["sql", "SQL kullanıcısı"], ["windows", "Windows oturumu"]] as const).map(([id, label]) => (
                      <button key={id} type="button" role="radio" aria-checked={auth === id} className={auth === id ? "active" : ""}
                        onClick={() => setAuth(id)}>{label}</button>
                    ))}
                  </div>
                )}
                {(kind === "hana" || auth === "sql") ? (
                  <div className="row2">
                    <label>Kullanıcı<input value={user} onChange={e => setUser(e.target.value)} autoComplete="username" required /></label>
                    <label>Şifre<input type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete="current-password" required /></label>
                  </div>
                ) : (
                  <p className="hint">Bu bilgisayarda oturum açmış Windows kullanıcısıyla bağlanılır. Zamanlanmış görev için önerilen yöntem budur.</p>
                )}
                <details className="advanced">
                  <summary>Gelişmiş</summary>
                  <label className="inline"><input type="checkbox" checked={verifyCert} onChange={e => setVerifyCert(e.target.checked)} />
                    Sunucu sertifikasını doğrula (sunucuda güvenilir bir sertifika kuruluysa)</label>
                </details>
                {connected && (
                  <div className="status ok"><FloemIcon name="success" />Bağlandı: {connected.sunucu_bilgisi.urun} {connected.sunucu_bilgisi.surum}
                    {connected.sunucu_bilgisi.oturum && <> · oturum: {connected.sunucu_bilgisi.oturum}</>}</div>
                )}
                {error && <ErrorBox error={error} />}
              </div>
              <footer className="page-foot">
                <span className="spacer" />
                <button className="primary" disabled={busy === "connect" || !server.trim()}>
                  {busy === "connect" ? <><Spinner /> Bağlanılıyor…</> : <>Bağlan <FloemIcon name="next" size={16} /></>}
                </button>
              </footer>
            </form>
          )}

          {step === 2 && connected && (
            <div className="page">
              <PageHead icon="database" title="Şirket ve modüller"
                lead="Aktarılacak SAP şirketini seçin. Modüller veri okunmadan denetlenir; şirkette karşılanmayan modül atlanır." />
              <div className="page-body">
                <section>
                  <h2>{kind === "hana" ? "Şirket şeması" : "Şirket veritabanı"}</h2>
                  {connected.sirketler.length > 0 ? (
                    <div className="companies" role="radiogroup">
                      {connected.sirketler.map(c => (
                        <button key={c.veritabani} type="button" role="radio" aria-checked={database === c.veritabani}
                          className={"company" + (database === c.veritabani ? " active" : "")} disabled={busy === "check"}
                          onClick={() => void chooseCompany(c)}>
                          <FloemIcon name="database" />
                          <span><strong>{c.ad || c.veritabani}</strong><small>{c.ad ? c.veritabani : "SAP Business One şirketi"}</small></span>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <form className="inline-form" onSubmit={e => { e.preventDefault(); void chooseCompany({ veritabani: typedDb.trim(), ad: "" }); }}>
                      <p className="hint">{connected.listelendi ? "Bu oturumla erişilebilen SAP şirketi bulunamadı." : "Şirketler listelenemedi (liste yetkisi yok)."} Veritabanı adını yazın.</p>
                      <input value={typedDb} onChange={e => setTypedDb(e.target.value)} placeholder={kind === "hana" ? "SBODEMOTR" : "SBODEMOTR"} />
                      <button type="submit" disabled={!typedDb.trim() || busy === "check"}>Denetle</button>
                    </form>
                  )}
                </section>
                {busy === "check" && <div className="status"><Spinner /> {database} denetleniyor… (sorgular derleniyor, veri okunmuyor)</div>}
                {check && (
                  <section>
                    <h2>Modüller</h2>
                    {!check.ok && <div className="status bad"><FloemIcon name="warning" />Bu veritabanı SAP Business One paketinin temel tablolarını karşılamıyor. Doğru şirketi seçin.</div>}
                    <div className="modules">
                      {pkg.moduller.map(m => {
                        const c = moduleChecks.get(m.id);
                        const ok = !!c?.ok;
                        return (
                          <label key={m.id} className={"module" + (ok ? "" : " unavailable")}>
                            <input type="checkbox" checked={selected.has(m.id)} disabled={m.zorunlu || !ok}
                              onChange={e => setSelected(cur => { const n = new Set(cur); if (e.target.checked) n.add(m.id); else n.delete(m.id); return n; })} />
                            <span className="module-text">
                              <strong>{m.ad}{m.zorunlu && <span className="tag">her zaman</span>}</strong>
                              <small>{m.aciklama}</small>
                              <small className="meta">{c?.tables ?? 0} tablo · {m.sayfalar} rapor sayfası</small>
                              {!ok && c?.errors.slice(0, 2).map(er => <small key={er.table} className="module-error" title={er.error}>{er.table}: {er.error}</small>)}
                            </span>
                            <span className={"badge " + (ok ? "ok" : "bad")}>{ok ? "Hazır" : "Eksik tablo"}</span>
                          </label>
                        );
                      })}
                    </div>
                  </section>
                )}
                {error && <ErrorBox error={error} />}
              </div>
              <footer className="page-foot">
                <button type="button" onClick={() => setStep(1)}><FloemIcon name="previous" size={16} /> Geri</button>
                <span className="spacer" />
                {check?.ok && <span className="muted">{chosen.length} modül · {tableCount} tablo · {pageCount} rapor sayfası</span>}
                <button className="primary" disabled={!check?.ok || busy !== ""} onClick={() => { setError(null); setStep(3); }}>
                  Devam <FloemIcon name="next" size={16} /></button>
              </footer>
            </div>
          )}

          {step === 3 && check?.ok && (
            <div className="page">
              <PageHead icon="publish" title="Veri nereye gidecek?"
                lead="Veri tek bir .floem dosyasına yazılır: anlam modeli, rapor sayfaları ve SAP verisi. Dosya Floem BI Desktop'ta sunucuya bağlanmadan açılır." />
              <div className="page-body">
                <Target icon="publish" title="Floem BI Veri Merkezi'ne gönder" checked={sendRemote} onChange={setSendRemote}
                  text="Dosya floembi.app'te Yönetim › Veri Merkezi ekranına düşer; yönetici oradan indirir.">
                  <div className="row2">
                    <label>Floem BI adresi<input value={address} onChange={e => { setAddress(e.target.value); setKeyCheck(null); }} placeholder={start.varsayilan_adres} /></label>
                    {savedKeyInUse ? (
                      <div className="field">
                        <span>Aktarım anahtarı</span>
                        <div className="saved-key"><FloemIcon name="key" size={16} />Bu bilgisayarda kayıtlı anahtar
                          <button type="button" className="link" onClick={() => { setEditKey(true); setKeyCheck(null); }}>Değiştir</button></div>
                      </div>
                    ) : (
                      <label>Aktarım anahtarı
                        <span className="key-input">
                          <input type={showKey ? "text" : "password"} value={key} onChange={e => { setKey(e.target.value.trim()); setKeyCheck(null); }}
                            placeholder="fdc_…" autoComplete="off" spellCheck={false} />
                          <button type="button" className="link" onClick={() => setShowKey(!showKey)}>{showKey ? "Gizle" : "Göster"}</button>
                        </span>
                      </label>
                    )}
                  </div>
                  <div className="target-actions">
                    <button type="button" onClick={() => void testKey()} disabled={busy === "key" || !remoteReady}>
                      {busy === "key" ? <><Spinner /> Deneniyor…</> : "Bağlantıyı dene"}</button>
                    {keyCheck && <span className="ok-text"><FloemIcon name="success" size={16} />Anahtar geçerli: <strong>{keyCheck.ad}</strong>
                      {keyCheck.son && <> · {dateFmt.format(new Date(keyCheck.son))} tarihine kadar</>}</span>}
                  </div>
                  <label className="inline"><input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)} />
                    Adresi ve anahtarı bu Windows hesabında şifreli hatırla</label>
                  <p className="hint">Anahtarı yönetici Veri Merkezi'nde oluşturur; anahtar yalnızca dosya yükleyebilir.
                    Dosyayla birlikte şirket adı, SAP sunucu adı ve bu bilgisayarın adı ({start.bilgisayar}) gönderilir.</p>
                </Target>
                <Target icon="save" title="Bu bilgisayara da kaydet" checked={saveLocal} onChange={setSaveLocal}
                  text="Dosyanın bir kopyası bu bilgisayarda kalır; Floem BI Desktop kuruluysa hemen açılabilir.">
                  <label>Dosya<input value={localPath} onChange={e => { setLocalPath(e.target.value); setPathEdited(true); setAskOverwrite(false); setOverwrite(false); }} spellCheck={false} /></label>
                  {askOverwrite && <label className="inline warn"><input type="checkbox" checked={overwrite} onChange={e => setOverwrite(e.target.checked)} />
                    Var olan dosyanın üzerine yaz</label>}
                </Target>
                {!sendRemote && !saveLocal && <div className="status bad"><FloemIcon name="warning" />En az bir hedef seçin.</div>}
                {error && <ErrorBox error={error} />}
              </div>
              <footer className="page-foot">
                <button type="button" onClick={() => setStep(2)}><FloemIcon name="previous" size={16} /> Geri</button>
                <span className="spacer" />
                <span className="muted">{company || database} · {chosen.length} modül · {tableCount} tablo</span>
                <button className="primary" disabled={!canStart || busy === "start"} onClick={() => void begin()}>
                  {busy === "start" ? <><Spinner /> Başlatılıyor…</> : <><FloemIcon name="run" size={16} /> Aktarımı başlat</>}
                </button>
              </footer>
            </div>
          )}

          {step === 4 && progress && (
            <TransferPage progress={progress} sendRemote={sendRemote} desktop={start.desktop} error={error} busy={busy}
              onCancel={() => void api("POST", "/api/iptal")} onOpen={open} onResend={() => void resend()}
              onBack={() => { setError(null); setStep(3); }} onNew={() => { setError(null); setProgress(null); setStep(2); }}
              onClose={() => void closeTool()} />
          )}
        </main>
      </div>
    </div>
  );
}

function PageHead({ icon, title, lead }: { icon: string; title: string; lead: string }) {
  return (
    <header className="page-head">
      <span className="page-icon"><FloemIcon name={icon} size={22} /></span>
      <div><h1>{title}</h1><p>{lead}</p></div>
    </header>
  );
}

function Target({ icon, title, text, checked, onChange, children }: {
  icon: string; title: string; text: string; checked: boolean; onChange(v: boolean): void; children: ReactNode;
}) {
  return (
    <section className={"target" + (checked ? " active" : "")}>
      <label className="target-head">
        <input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} />
        <FloemIcon name={icon} size={20} />
        <span><strong>{title}</strong><small>{text}</small></span>
      </label>
      {checked && <div className="target-body">{children}</div>}
    </section>
  );
}

function TransferPage({ progress, sendRemote, desktop, error, busy, onCancel, onOpen, onResend, onBack, onNew, onClose }: {
  progress: Progress; sendRemote: boolean; desktop: boolean; error: UiError | null; busy: string;
  onCancel(): void; onOpen(target: "klasor" | "desktop" | "merkez", page?: string): void; onResend(): void;
  onBack(): void; onNew(): void; onClose(): void;
}) {
  const tables = progress.tablolar ?? [];
  const finished = tables.filter(t => t.durum === "done").length;
  const rows = tables.reduce((n, t) => n + t.satir, 0);
  const phase = progress.asama;
  const result = progress.sonuc ?? null;
  const sent = progress.gonderilen ?? 0, size = progress.boyut ?? 0;
  const readDone = phase !== "okuma" && (result !== null || phase === "gonderim");
  const sendPercent = size ? Math.round(sent * 100 / size) : 0;
  const listRef = useRef<HTMLDivElement>(null);
  const active = tables.findIndex(t => t.durum === "running");
  useEffect(() => {
    const row = listRef.current?.querySelector<HTMLElement>(".job-row.running");
    row?.scrollIntoView({ block: "nearest" });
  }, [active]);

  return (
    <div className="page">
      <PageHead icon={{ bitti: "success", hata: "error", iptal: "cancelled" }[phase as string] ?? "run"} title={phase === "bitti" ? "Aktarım tamamlandı" : phase === "hata" ? "Aktarım tamamlanamadı"
        : phase === "iptal" ? "Aktarım iptal edildi" : "Aktarım sürüyor"}
        lead={phase === "bitti" ? (result?.merkez ? "Dosya Veri Merkezi'ne ulaştı; yönetici web'den indirip Floem BI Desktop'ta açabilir." : "Dosya hazır.")
          : RUNNING.has(phase) ? "SAP verisi tablo tablo okunuyor. Pencereyi kapatmayın." : "Ayrıntılar aşağıda."} />
      <div className="page-body">
        <ol className="phases">
          <li className={readDone ? "done" : phase === "okuma" ? "running" : (phase === "hata" || phase === "iptal") && !result ? "failed" : ""}>
            <span className="phase-mark">{readDone ? <FloemIcon name="check" size={16} /> : phase === "okuma" ? <Spinner /> : "1"}</span>
            <div>
              <strong>{readDone ? "SAP verisi okundu" : "SAP verisi okunuyor"}</strong>
              <small>{tables.length ? `${finished} / ${tables.length} tablo · ${numberFmt.format(rows)} satır` : "Hazırlanıyor…"}</small>
              {phase === "okuma" && tables.length > 0 && <div className="bar"><span style={{ width: `${Math.round(finished * 100 / tables.length)}%` }} /></div>}
            </div>
          </li>
          {sendRemote && (
            <li className={result?.merkez ? "done" : phase === "gonderim" ? "running" : phase === "hata" && result ? "failed" : ""}>
              <span className="phase-mark">{result?.merkez ? <FloemIcon name="check" size={16} /> : phase === "gonderim" ? <Spinner /> : "2"}</span>
              <div>
                <strong>{result?.merkez ? "Veri Merkezi'ne gönderildi" : "Veri Merkezi'ne gönderiliyor"}</strong>
                <small>{size ? `${megabytes(sent)} / ${megabytes(size)} · %${sendPercent}` : "Okuma bitince başlar"}</small>
                {phase === "gonderim" && size > 0 && <div className="bar"><span style={{ width: `${sendPercent}%` }} /></div>}
              </div>
            </li>
          )}
        </ol>

        {phase === "bitti" && result && (
          <div className="result">
            <div className="tiles">
              <div><strong>{result.tablo}</strong><span>tablo</span></div>
              <div><strong>{numberFmt.format(result.satir)}</strong><span>satır</span></div>
              <div><strong>{megabytes(result.boyut)}</strong><span>dosya</span></div>
              <div><strong>{duration(result.sure)}</strong><span>süre</span></div>
            </div>
            {result.merkez && (
              <div className="result-line">
                <FloemIcon name="publish" />
                <span><strong>Veri Merkezi'ne gönderildi</strong><small>{result.merkez.dosya} · {result.merkez.adres}</small></span>
                <button type="button" onClick={() => onOpen("merkez", result.merkez!.sayfa)}>Veri Merkezi'ni aç</button>
              </div>
            )}
            {result.dosya && (
              <div className="result-line">
                <FloemIcon name="save" />
                <span><strong>Bu bilgisayara kaydedildi</strong><small>{result.dosya}</small></span>
                <button type="button" onClick={() => onOpen("klasor")}>Klasörü aç</button>
                {desktop && <button type="button" onClick={() => onOpen("desktop")}>Floem BI'da aç</button>}
              </div>
            )}
            <p className="hint">Modüller: {result.moduller.join(", ")}
              {result.atlanan.length > 0 && <> · Atlanan (şirkette karşılanmayan): {result.atlanan.join(", ")}</>}
              {result.bos_tablolar.length > 0 && <> · Boş tablo: {result.bos_tablolar.length}</>}</p>
            {result.uyarilar.map(w => <p key={w} className="hint warn">{w}</p>)}
          </div>
        )}

        {(phase === "hata" || phase === "iptal") && progress.hata && (
          <>
            <ErrorBox error={progress.hata} />
            {progress.hata.gonderim && result && (
              <p className="hint">Dosya hazırlandı ({megabytes(result.boyut)}) ama Veri Merkezi'ne gönderilemedi. Bağlantıyı kontrol edip yeniden gönderebilirsiniz.</p>
            )}
          </>
        )}
        {error && <ErrorBox error={error} />}

        {tables.length > 0 && (
          <details className="tables" open={phase === "okuma" || phase === "hata"}>
            <summary>Tablolar ({finished}/{tables.length})</summary>
            <div className="job-list" ref={listRef}>
              {tables.map(t => (
                <div key={t.ad} className={"job-row " + t.durum}>
                  <span className="job-icon">{t.durum === "done" ? "✓" : t.durum === "running" ? <Spinner /> : t.durum === "failed" ? "!" : "·"}</span>
                  <span className="job-name">{t.ad}{t.hata && <small>{t.hata}</small>}</span>
                  <span className="job-rows">{t.durum === "pending" ? "" : numberFmt.format(t.satir)}</span>
                </div>
              ))}
            </div>
          </details>
        )}
      </div>
      <footer className="page-foot">
        {RUNNING.has(phase) ? (
          <>
            <span className="muted">{duration(progress.sure ?? 0)}</span>
            <span className="spacer" />
            <button type="button" className="danger" disabled={progress.iptal_istendi} onClick={onCancel}>
              <FloemIcon name="stop" size={16} /> {progress.iptal_istendi ? "İptal ediliyor…" : "İptal"}</button>
          </>
        ) : (
          <>
            <button type="button" onClick={onBack}><FloemIcon name="previous" size={16} /> Hedefe dön</button>
            <span className="spacer" />
            {phase === "hata" && progress.hata?.gonderim && result && (
              <button type="button" className="primary" disabled={busy === "send"} onClick={onResend}><FloemIcon name="refresh" size={16} /> Yeniden gönder</button>
            )}
            {phase === "bitti" && <button type="button" onClick={onNew}>Yeni aktarım</button>}
            <button type="button" className={phase === "bitti" ? "primary" : ""} onClick={onClose}>Kapat</button>
          </>
        )}
      </footer>
    </div>
  );
}
