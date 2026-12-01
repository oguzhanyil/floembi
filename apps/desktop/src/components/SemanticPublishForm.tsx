import { FloemApiError, type DesktopClient, type SemanticMatch, type SemanticTarget } from "@floem/client";
import { useEffect, useState } from "react";
import { useClient } from "../api";

export function SemanticPublishForm({ wid, name, revision, busy, onBusy, onError, onDone }: {
  wid: number; name: string; revision: number; busy: boolean; onBusy(b: boolean): void;
  onError(e: unknown): void; onDone(result: { url: string; name: string; version: number }): void;
}) {
  const client = useClient();
  const [catalog, setCatalog] = useState<Awaited<ReturnType<DesktopClient["semanticSources"]>>>();
  const [key, setKey] = useState("");
  const [modelId, setModelId] = useState(0);
  const [conflict, setConflict] = useState("");
  const [update, setUpdate] = useState(false);
  const [modelName, setModelName] = useState(name);
  const [reportName, setReportName] = useState(name);
  const [policy, setPolicy] = useState<SemanticTarget["policy"]>("latest_compatible");
  const [fixed, setFixed] = useState(0);
  const [versions, setVersions] = useState<number[]>([]);
  const [match, setMatch] = useState<{ signature: string; result: SemanticMatch }>();
  useEffect(() => {
    let active = true;
    client.semanticSources(wid).then(list => {
      if (active) { setCatalog(list); setKey(list.sources[0]?.id ?? ""); }
    }).catch(e => { if (active) onError(e); });
    return () => { active = false; };
  }, [client, wid, onError]);
  useEffect(() => {
    if (!key) return;
    let active = true;
    setVersions([]);
    client.sourceVersions(key).then(items => {
      if (active) setVersions(items.map(v => v.version));
    }).catch(e => { if (active) onError(e); });
    return () => { active = false; };
  }, [client, key, onError]);
  const models = catalog?.models.filter(m => m.binding.prepared_id === key) ?? [];
  const model = models.find(m => m.id === modelId);
  const action = model ? (update ? "update" : "reuse") : "create";
  const selectedVersion = fixed || versions[0];
  const target: SemanticTarget = { prepared_id: key, model_name: model?.name ?? modelName.trim(), report_name: reportName.trim(),
    action, model_id: model?.id ?? null, expected_version: model?.version ?? null, policy,
    fixed_version: policy === "fixed" && action !== "reuse" ? selectedVersion ?? null : null };
  const signature = JSON.stringify([target, revision]);
  const checked = match?.signature === signature ? match.result : undefined;
  async function submit() {
    onBusy(true);
    try {
      if (checked) {
        const result = await client.publishSemantic(wid, { ...target, expected_report_version: checked.report_version });
        onDone({ url: result.url, name: reportName, version: result.report_version });
      } else {
        setMatch({ signature, result: await client.validateSemantic(wid, target) });
      }
    } catch (e) {
      setMatch(undefined);
      if (e instanceof FloemApiError && e.code === "model_changed") setConflict([e.message, e.detail].filter(Boolean).join("\n"));
      else onError(e);
    }
    finally { onBusy(false); }
  }
  if (!catalog) return <p>Hazırlanmış veri kümeleri yükleniyor…</p>;
  if (!catalog.sources.length) return <p>Önce bu çalışma alanına hazırlanmış bir veri kümesi yayımlayın.</p>;
  return <fieldset className="form" disabled={busy}>
    <legend>Model ve veri bağı</legend>
    {conflict && <div role="alert"><pre>{conflict}</pre>
      <button onClick={async () => {
        onBusy(true);
        try { setCatalog(await client.semanticSources(wid)); setMatch(undefined); setUpdate(false); setConflict(""); }
        catch (e) { onError(e); } finally { onBusy(false); }
      }}>Güncel model sürümünü yükle</button></div>}
    <label>Hazırlanmış veri kümesi<select value={key} onChange={e => {
      setKey(e.target.value); setModelId(0); setUpdate(false); setFixed(0); setPolicy("latest_compatible");
    }}>{catalog.sources.map(s => <option key={s.id} value={s.id}>{s.name} · {s.id.slice(0, 8)}</option>)}</select></label>
    <label>Anlam modeli<select value={modelId} onChange={e => {
      const next = models.find(m => m.id === Number(e.target.value));
      setModelId(next?.id ?? 0); setUpdate(false); setPolicy(next?.binding.policy ?? "latest_compatible");
      setFixed(next?.binding.data_version ?? 0);
    }}><option value={0}>Yeni anlam modeli oluştur</option>
      {models.map(m => <option key={m.id} value={m.id}>{m.name} · v{m.version}</option>)}</select></label>
    {model ? <label><input type="checkbox" checked={update} onChange={e => setUpdate(e.target.checked)} />
      Paylaşılan model tanımını ve veri bağını güncelle</label> :
      <label>Model adı<input required maxLength={200} value={modelName} onChange={e => setModelName(e.target.value)} /></label>}
    {action === "reuse" && <p>Yalnız rapor tanımı yayımlanır. Model v{model?.version}, veri v{model?.binding.data_version}.</p>}
    {action !== "reuse" && <label>Veri sürümü politikası<select value={policy}
      onChange={e => setPolicy(e.target.value as SemanticTarget["policy"])}>
      <option value="latest_compatible">En yeni uyumlu sürüm</option><option value="fixed">Sabit sürüm</option>
    </select></label>}
    {policy === "fixed" && action !== "reuse" && <label>Sabit veri sürümü<select value={selectedVersion ?? ""}
      onChange={e => setFixed(Number(e.target.value))}>
      {versions.map(n => <option key={n} value={n}>v{n}</option>)}</select></label>}
    <label>Rapor adı<input required maxLength={200} value={reportName} onChange={e => setReportName(e.target.value)} /></label>
    {checked && <div role="status"><strong>Veri v{checked.data_version} ile uyumlu</strong>
      {Boolean(checked.report_version) && <p>Bu yayın mevcut raporun v{checked.report_version} sürümünü değiştirecek.</p>}
      {checked.issue && <p>{checked.issue}</p>}
      {checked.model_diff && <details open><summary>Yayımlanacak model değişiklikleri</summary><pre>{checked.model_diff}</pre></details>}
      {checked.tables.map(t => <details key={t.table}><summary>{t.table} · {t.columns.length} sütun</summary>
        <p>{t.source} · {t.columns.join(", ")}</p></details>)}</div>}
    <button className="primary" disabled={!!conflict || !key || !target.model_name || !target.report_name ||
      (policy === "fixed" && action !== "reuse" && !selectedVersion)} onClick={() => void submit()}>
      {checked ? "Bağlı raporu yayımla" : "Tablo ve sütun eşleşmesini doğrula"}
    </button>
  </fieldset>;
}
