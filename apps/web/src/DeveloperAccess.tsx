import { useEffect, useState } from "react";
import type { PreparedVersion, ServiceCatalog, ServiceDataRole, ServiceIdentity, ServiceOperation } from "@floem/client";
import { message } from "./ExploreResult";
import { Link, useSession } from "./session";

const labels: Record<ServiceOperation, string> = {
  metadata: "Metadata oku", schema: "Şema oku", rows: "Ham hazırlanmış satırları oku", forecast_results: "Yayımlanmış tahminleri oku",
};

function roleText(identity: ServiceIdentity) {
  const r = identity.role;
  if (!r) return "Veri rolü atanmamış";
  const scope = r.mode === "all" ? "tüm satırlar" : `${r.column} = ${r.value}`;
  return `${r.name} · ${r.table} · ${scope}`;
}

function IdentityForm({ wid, assets, saved }: { wid:number; assets:ServiceCatalog["assets"]; saved:(id:string)=>void }) {
  const { client, guard } = useSession();
  const [assetId, setAssetId] = useState(assets[0]?.id ?? "");
  const [tables, setTables] = useState<PreparedVersion["tables"]>([]);
  const [name, setName] = useState(""), [roleName, setRoleName] = useState("");
  const [mode, setMode] = useState<"none" | "all" | "equals">("none");
  const [tableIndex, setTableIndex] = useState(0), [column, setColumn] = useState(""), [value, setValue] = useState("");
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const selected = assets.find(a => a.id === assetId);
  const version = selected?.version;
  useEffect(() => {
    if (!version) return;
    let active = true;
    setTables([]); setTableIndex(0); setColumn(""); setError("");
    guard(client.preparedVersion(assetId, version)).then(v => { if (active) setTables(v.tables); })
      .catch(e => { if (active) setError(message(e)); });
    return () => { active = false; };
  }, [assetId, version, client, guard]);
  const table = tables[tableIndex];
  return <form className="explore-form" onSubmit={async e => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      const role: ServiceDataRole | null = mode === "none" ? null : {
        name:roleName.trim(), table:table.name, mode, ...(mode === "equals" ? {column, value} : {}),
      };
      const identity = await guard(client.createServiceIdentity(wid, name.trim(), assetId, role));
      saved(identity.id); setName("");
    } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }}>
    <label>Servis adı<input required maxLength={120} value={name} onChange={e=>setName(e.target.value)} /></label>
    <label>Varlık<select aria-label="Varlık" value={assetId} onChange={e=>setAssetId(e.target.value)}>
      {assets.map(a=><option key={a.id} value={a.id}>{a.name} · v{a.version} · {a.id}</option>)}</select></label>
    <label>Satır erişimi<select aria-label="Satır erişimi" value={mode} onChange={e=>setMode(e.target.value as typeof mode)}>
      <option value="none">Veri rolü yok · erişim kapalı</option><option value="equals">Sütun değerine eşit satırlar</option>
      <option value="all">Seçilen tablonun tüm satırları</option></select></label>
    {mode !== "none" && <><label>Veri rolünün adı<input required maxLength={120} value={roleName} onChange={e=>setRoleName(e.target.value)}/></label>
      <label>Yetkili tablo<select aria-label="Yetkili tablo" value={tableIndex} onChange={e=>{setTableIndex(Number(e.target.value));setColumn("");}}>
        {tables.map((t,i)=><option key={t.name} value={i}>{t.name}</option>)}</select></label></>}
    {mode === "equals" && <><label>Rol sütunu<select required aria-label="Rol sütunu" value={column} onChange={e=>setColumn(e.target.value)}>
      <option value="">Sütun seç</option>{table?.columns.map(c=><option key={c.name}>{c.name}</option>)}</select></label>
      <label>Eşleşme değeri<input value={value} maxLength={512} onChange={e=>setValue(e.target.value)}/></label></>}
    <button disabled={busy || !name.trim() || !selected || (mode!=="none" && (!roleName.trim() || !table))}>Servis kimliği oluştur</button>
    {error && <span role="alert">{error}</span>}
  </form>;
}

export default function DeveloperAccess({wid}:{wid:number}) {
  const {client, guard} = useSession();
  const [catalog, setCatalog] = useState<ServiceCatalog>(), [rev, setRev] = useState(0);
  const [active, setActive] = useState(""), [days, setDays] = useState(30);
  const [ops, setOps] = useState<ServiceOperation[]>(["metadata"]), [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  useEffect(() => {
    let open = true;
    guard(client.serviceCatalog(wid)).then(data=>{
      if (open) {setCatalog(data);setActive(id=>id || data.identities[0]?.id || "");}
    }).catch(e=>open && setError(message(e)));
    return ()=>{open=false;};
  }, [client, guard, wid, rev]);
  const identity = catalog?.identities.find(i=>i.id===active);
  const selectedAsset = catalog?.assets.find(a=>a.id===identity?.asset_id);
  const availableOps = (Object.keys(labels) as ServiceOperation[]).filter(op=>op!=="forecast_results" || selectedAsset?.forecast_version);
  const selectedOps = ops.filter(op=>availableOps.includes(op));
  const refresh = ()=>setRev(v=>v+1);
  async function revoke(id:string) {
    setBusy(true);setError("");
    try {await guard(client.revokeServiceKey(wid,id));setSecret("");refresh();}
    catch(e){setError(message(e));} finally{setBusy(false);}
  }
  return <main className="page-wrap explore"><Link to={`/workspaces/${wid}`}>Çalışma alanına dön</Link>
    <h1>Geliştirici API’si</h1>{error && <p role="alert">{error}</p>}
    {catalog && <><p>Kurum {catalog.organization_id} · Çalışma alanı {wid} · API v1</p>
      <h2>Servis kimlikleri</h2>
      {catalog.assets.length ? <IdentityForm wid={wid} assets={catalog.assets} saved={id=>{setActive(id);refresh();}}/> :
        <p>Servis erişimi vermek için hazırlanmış bir veri kümesi yayımlayın.</p>}
      {catalog.identities.length > 0 && <><h2>Erişim anahtarı oluştur</h2>
        <form className="explore-form" onSubmit={async e=>{
          e.preventDefault();setBusy(true);setSecret("");setError("");
          try {const issued=await guard(client.issueServiceKey(wid,active,selectedOps,days));setSecret(issued.token);refresh();}
          catch(e){setError(message(e));}finally{setBusy(false);}
        }}>
          <label>Servis kimliği<select aria-label="Servis kimliği" value={active} onChange={e=>{setActive(e.target.value);setSecret("");}}>
            {catalog.identities.map(i=><option key={i.id} value={i.id}>{i.name} · {i.id.slice(0,8)}</option>)}</select></label>
          <label>Geçerlilik (gün)<input required type="number" min={1} max={365} value={days||""} onChange={e=>setDays(Number(e.target.value))}/></label>
          {availableOps.map(op=><label key={op}><input type="checkbox" checked={ops.includes(op)}
            onChange={e=>setOps(list=>e.target.checked?[...list,op]:list.filter(o=>o!==op))}/>{labels[op]}</label>)}
          <button disabled={!identity||busy||!selectedOps.length}>Anahtar oluştur</button>
        </form>{identity && <p>{selectedAsset?.name} · <code>{identity.asset_id}</code> · {roleText(identity)}
          {selectedAsset?.forecast_version && <> · Onaylı tahmin sürümü {selectedAsset.forecast_version}</>}</p>}</>}
      {secret && <div role="status"><label>Anahtar yalnız bu kez gösterilir<input readOnly value={secret} autoComplete="off"
        spellCheck={false} onFocus={e=>e.target.select()} /></label><button onClick={()=>setSecret("")}>Anahtarı gizle</button></div>}
      <h2>Verilen anahtarlar</h2>
      {!catalog.keys.length && <p>Henüz erişim anahtarı yok.</p>}
      {catalog.keys.map(k=>{
        const p=catalog.identities.find(i=>i.id===k.identity_id);
        const expired=Date.parse(k.expires_at)<=Date.now();
        return <section key={k.id}><h3>{p?.name} · {k.id.slice(0,8)}</h3>
          <p>{catalog.assets.find(a=>a.id===p?.asset_id)?.name} · {p && roleText(p)} · {k.operations.map(op=>labels[op]).join(", ")}</p>
          <p>{k.revoked_at ? "İptal edildi" : expired ? "Süresi doldu" : "Etkin"} · Bitiş {new Date(k.expires_at).toLocaleString("tr-TR")}</p>
          {!k.revoked_at && !expired && <button disabled={busy} onClick={()=>void revoke(k.id)}>Anahtarı iptal et</button>}</section>;
      })}</>}
  </main>;
}
