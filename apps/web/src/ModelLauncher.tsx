import { useEffect, useState } from "react";
import { type WorkspaceContent } from "@floem/client";
import { navigate, useSession } from "./session";
import { message } from "./ExploreResult";

export function ModelLauncher({ content }: { content: WorkspaceContent }) {
  const { client, guard } = useSession();
  const assets = content.prepared_datasets?.filter(s => s.version > 0) ?? [];
  const [source, setSource] = useState(assets[0]?.id ?? "");
  const [versions, setVersions] = useState<number[]>([]);
  const [number, setNumber] = useState(0);
  const [name, setName] = useState("");
  const [policy, setPolicy] = useState("latest_compatible");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    setVersions([]); setNumber(0);
    if (source) guard(client.preparedDataset(source)).then(d => {
      if (active) { setVersions(d.versions.map(v => v.version)); setNumber(d.version); }
    }).catch(e => active && setError(message(e)));
    return () => { active = false; };
  }, [source, client, guard]);
  return <form className="draft-create" onSubmit={async e => {
    e.preventDefault(); setBusy(true); setError("");
    try { const d = await guard(client.createModelDraft(content.workspace.id, source, number, name.trim(), policy)); navigate("/model-drafts/" + d.id); }
    catch (err) { setError(message(err)); } finally { setBusy(false); }
  }}>
    <label>Hazırlanmış veri kümesi<select value={source} onChange={e => setSource(e.target.value)}>
      {assets.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
    <label>Kaynak veri sürümü<select value={number} onChange={e => setNumber(Number(e.target.value))}>
      {versions.map(v => <option key={v} value={v}>v{v}</option>)}</select></label>
    <label>Veri sürümü tercihi<select value={policy} onChange={e => setPolicy(e.target.value)}>
      <option value="latest_compatible">En yeni uyumlu veri</option><option value="fixed">Seçilen veride kal</option></select></label>
    <label>Model adı<input required maxLength={200} value={name} onChange={e => setName(e.target.value)} /></label>
    <button disabled={busy || !number || !name.trim()}>Model taslağı oluştur</button>
    {error && <span role="alert">{error}</span>}
  </form>;
}

export function ModelSecurityGrant({ wid }: { wid: number }) {
  const { client, guard } = useSession();
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState("");
  async function update(enabled: boolean) {
    try { await guard(client.grantModelSecurity(wid, email.trim(), enabled)); setStatus(enabled ? "Üyeye RLS düzenleme yetkisi verildi." : "Yetki kaldırıldı."); }
    catch(e) { setStatus(message(e)); }
  }
  return <details open><summary>Model güvenliği yetkilendirmesi</summary><div className="draft-create">
    <label>Çalışma alanı üyesinin e-postası<input type="email" value={email} onChange={e => setEmail(e.target.value)} /></label>
    <button disabled={!email.trim()} onClick={() => void update(true)}>RLS yetkisi ver</button>
    <button disabled={!email.trim()} onClick={() => void update(false)}>RLS yetkisini kaldır</button>
    <span role="status">{status}</span></div></details>;
}
