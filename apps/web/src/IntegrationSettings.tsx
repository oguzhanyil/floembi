import type { EmbedIntegration } from "@floem/client";
import { useCallback, useEffect, useState } from "react";
import { useSession } from "./session";

export function IntegrationSettings({rid}: {rid: number}) {
  const {client, guard} = useSession();
  const [items, setItems] = useState<EmbedIntegration[]>([]);
  const [edit, setEdit] = useState("");
  const [name, setName] = useState("");
  const [origins, setOrigins] = useState("");
  const [secret, setSecret] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => guard(client.integrations(rid)).then(setItems), [client, guard, rid]);
  useEffect(() => { void load().catch(e => setError(String(e))); }, [load]);
  async function save(revoke?: string) {
    setBusy(true); setError(""); setSecret("");
    const allowed = origins.trim().split(/\s+/);
    try {
      if (revoke) await guard(client.revokeIntegration(rid, revoke));
      else if (edit) await guard(client.configureIntegration(rid, edit, allowed));
      else setSecret((await guard(client.createIntegration(rid, name.trim(), allowed))).secret);
      setEdit(""); setName(""); setOrigins(""); await load();
    } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }
  return <section className="embed-integrations" aria-label="Gömme entegrasyonları">
    <h3>Gömme entegrasyonları</h3>
    {items.map(i => <div key={i.id}>
      <strong>{i.name}</strong> · {i.revoked_at ? "İptal edildi" : "Etkin"}
      <div>{i.origins.join(", ")}</div><code>{i.path}</code>
      {!i.revoked_at && <div><button type="button" disabled={busy} onClick={() => {
        setSecret(""); setEdit(i.id); setName(i.name); setOrigins(i.origins.join("\n"));
      }}>Kökenleri düzenle</button> <button type="button" disabled={busy} onClick={() => void save(i.id)}>Entegrasyonu iptal et</button></div>}
    </div>)}
    <label>Entegrasyon adı<input value={name} disabled={!!edit} onChange={e => setName(e.target.value)} /></label>
    <label>İzin verilen kökenler (her satıra bir HTTPS kökeni)<textarea rows={2} value={origins}
      placeholder="https://portal.example.com" onChange={e => setOrigins(e.target.value)} /></label>
    <button type="button" disabled={busy || !name.trim() || !origins.trim()} onClick={() => void save()}>
      {edit ? "Kökenleri kaydet" : "Entegrasyon oluştur"}</button>
    {edit && <button type="button" onClick={() => { setEdit(""); setName(""); setOrigins(""); }}>Vazgeç</button>}
    {secret && <label>Sunucu anahtarı · yalnız bir kez gösterilir<input readOnly value={secret} autoComplete="off" /></label>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
