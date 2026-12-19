import type { DatasetSecurity, DemoLead, DemoLink } from "@floem/client";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { CopyButton } from "./CopyButton";
import { DemoMail, errText } from "./DemoMail";
import { useSession } from "./session";

/**
 * Raporun e-postayla açılan demo bağlantıları (çalışma alanı yöneticisi): bağlantı oluşturma ve kapatma,
 * giriş sayıları ve ziyaretçilerin bıraktığı adresler. Adresler doğrulanmaz; liste CSV olarak indirilebilir.
 */

const dateFmt = new Intl.DateTimeFormat("tr-TR", { dateStyle: "medium", timeStyle: "short" });
const numberFmt = new Intl.NumberFormat("tr-TR");
const when = (iso: string) => dateFmt.format(new Date(iso));
const SLUG = /^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$/;

type Role = DatasetSecurity["roles"][number];
interface Visitor { email: string; visits: number; first: string; last: string }

/** Aynı adresin girişleri tek satırda: giriş sayısı, ilk ve son giriş; son girişi yeni olan üstte */
export function visitors(leads: DemoLead[]): Visitor[] {
  const byEmail = new Map<string, Visitor & { firstAt: number; lastAt: number }>();
  for (const lead of leads) {
    const at = Date.parse(lead.created_at);
    const v = byEmail.get(lead.email);
    if (!v) {
      byEmail.set(lead.email, { email: lead.email, visits: 1, first: lead.created_at, last: lead.created_at, firstAt: at, lastAt: at });
      continue;
    }
    v.visits += 1;
    if (at < v.firstAt) Object.assign(v, { first: lead.created_at, firstAt: at });
    if (at > v.lastAt) Object.assign(v, { last: lead.created_at, lastAt: at });
  }
  return [...byEmail.values()].sort((a, b) => b.lastAt - a.lastAt)
    .map(({ email, visits, first, last }) => ({ email, visits, first, last }));
}

const pad = (n: number) => String(n).padStart(2, "0");
/** Excel'in tarih olarak tanıdığı yerel saat: 2026-12-15 14:05 */
function stamp(iso: string) {
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** Ziyaretçi adresleri dışarıdan gelir: "=" ile başlayan bir adres Excel'de formül olarak çalışmasın. */
function cell(value: string) {
  const safe = /^[=+\-@\t\r]/.test(value) ? "'" + value : value;
  return `"${safe.replace(/"/g, '""')}"`;
}

/** Türkçe Excel noktalı virgülü ayırıcı sayar; BOM Türkçe karakterlerin doğru açılmasını sağlar. */
export function visitorsCsv(rows: Visitor[]) {
  const lines = [["E-posta", "Giriş sayısı", "İlk giriş", "Son giriş"],
    ...rows.map(v => [v.email, String(v.visits), stamp(v.first), stamp(v.last)])];
  return "﻿" + lines.map(line => line.map(cell).join(";")).join("\r\n") + "\r\n";
}

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function DemoLinks({ rid, datasetId }: { rid: number; datasetId: number }) {
  const { client, guard } = useSession();
  const [links, setLinks] = useState<DemoLink[] | null>(null);
  const [roles, setRoles] = useState<Role[] | null>(null);   // null: okunamadı, sunucu karar verir
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [mailFor, setMailFor] = useState<string | null>(null);   // tanıtım e-postası paneli açık bağlantı
  const [leads, setLeads] = useState<{ slug: string; rows: DemoLead[] } | null>(null);
  const [search, setSearch] = useState("");
  const [slug, setSlug] = useState("");
  const [role, setRole] = useState("");
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<string | null>(null);

  const load = useCallback(() => guard(client.demoLinks(rid)).then(setLinks), [client, guard, rid]);
  useEffect(() => { void load().catch(e => setError(errText(e))); }, [load]);
  useEffect(() => {
    guard(client.datasetSecurity(datasetId)).then(s => {
      setRoles(s.roles);
      if (s.roles.length === 1) setRole(s.roles[0].name);
    }).catch(() => setRoles(null));
  }, [client, guard, datasetId]);

  const showLeads = useCallback((target: string) => {
    setOpen(target);
    setMailFor(null);
    setSearch("");
    guard(client.demoLeads(rid, target)).then(rows => setLeads({ slug: target, rows }))
      .catch(e => { setError(errText(e)); setOpen(null); });
  }, [client, guard, rid]);

  const rows = useMemo(() => leads && leads.slug === open ? visitors(leads.rows) : null, [leads, open]);
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows && q ? rows.filter(v => v.email.includes(q)) : rows;
  }, [rows, search]);
  const selected = roles?.find(r => r.name === role);

  async function revoke(target: string) {
    if (!window.confirm(`"${target}" demo bağlantısı kapatılsın mı? Açık demo oturumları da kapanır; ziyaretçi listesi silinmez.`)) return;
    setBusy(true);
    setError("");
    try {
      await guard(client.revokeDemoLink(rid, target));
      if (mailFor === target) setMailFor(null);
      await load();
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    const name = slug.trim();
    if (!SLUG.test(name)) {
      setError("Bağlantı adı küçük harf, rakam ve tireden oluşmalı; en fazla 40 karakter, tireyle başlayıp bitemez.");
      return;
    }
    setBusy(true);
    setError("");
    setCreated(null);
    try {
      const link = await guard(client.createDemoLink(rid, name, role || null));
      setCreated(link.url);
      setSlug("");
      await load();
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="demo-links" aria-label="Demo bağlantıları">
      <h3>Demo bağlantıları</h3>
      <p className="hint">
        Hesabı olmayan kişiler e-posta adresini yazarak raporu salt-okur açar. Adresler doğrulanmaz; bağlantıyı bilen
        herkes herhangi bir adresle girebilir.
      </p>
      {links === null && !error && <p className="muted">Yükleniyor…</p>}
      {links?.length === 0 && <p className="muted">Bu rapor için demo bağlantısı yok.</p>}
      {!!links?.length && (
        <table className="items compact">
          <tbody>
            {links.map(l => (
              <tr key={l.slug} className="static">
                <td>
                  <strong>{l.slug}</strong>{" "}
                  <span className={l.revoked_at ? "demo-state off" : "demo-state"}>{l.revoked_at ? "Kapatıldı" : "Etkin"}</span>
                  <div className="muted small demo-url">
                    <span>{l.url}</span>
                    {!l.revoked_at && <CopyButton value={l.url} label="Bağlantıyı" />}
                  </div>
                </td>
                <td>
                  <strong>{numberFmt.format(l.people)}</strong> kişi · {numberFmt.format(l.visits)} giriş
                  <div className="muted small">{l.last_visit ? `Son giriş ${when(l.last_visit)}` : "Henüz giriş yok"}</div>
                </td>
                <td className="demo-actions">
                  <button type="button" className="link" aria-expanded={open === l.slug}
                    onClick={() => (open === l.slug ? setOpen(null) : showLeads(l.slug))}>
                    {open === l.slug ? "Gizle" : "Ziyaretçiler"}
                  </button>
                  {!l.revoked_at && (
                    <button type="button" className="link" aria-expanded={mailFor === l.slug}
                      onClick={() => { setOpen(null); setMailFor(mailFor === l.slug ? null : l.slug); }}>
                      E-postayla gönder
                    </button>
                  )}
                  {!l.revoked_at && (
                    <button type="button" className="link danger" disabled={busy} onClick={() => void revoke(l.slug)}>
                      Bağlantıyı kapat
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {open && (
        <div className="demo-leads" role="region" aria-label={`${open} ziyaretçileri`}>
          <div className="demo-leads-head">
            <strong>{open} ziyaretçileri</strong>
            <input type="search" value={search} placeholder="E-postada ara" aria-label="Ziyaretçilerde ara"
              disabled={!rows?.length} onChange={e => setSearch(e.target.value)} />
            <button type="button" disabled={!shown?.length}
              onClick={() => shown && download(`demo-${open}-ziyaretciler-${stamp(new Date().toISOString()).slice(0, 10)}.csv`,
                visitorsCsv(shown))}>
              CSV indir
            </button>
            <button type="button" className="link" onClick={() => { void load().catch(() => {}); showLeads(open); }}>
              Yenile
            </button>
          </div>
          {!rows && <p className="muted">Yükleniyor…</p>}
          {rows?.length === 0 && <p className="muted">Bu bağlantıdan henüz kimse girmedi.</p>}
          {!!rows?.length && shown?.length === 0 && <p className="muted">Aramayla eşleşen adres yok.</p>}
          {!!shown?.length && (
            <div className="demo-leads-scroll">
              <table className="items compact">
                <thead>
                  <tr><th>E-posta</th><th className="num">Giriş</th><th>Son giriş</th></tr>
                </thead>
                <tbody>
                  {shown.map(v => (
                    <tr key={v.email} className="static">
                      <td className="demo-email">{v.email}</td>
                      <td className="num">{numberFmt.format(v.visits)}</td>
                      <td>
                        {when(v.last)}
                        {v.visits > 1 && <div className="muted small">İlk: {when(v.first)}</div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {!!rows?.length && (
            <p className="hint">
              {numberFmt.format(rows.length)} farklı adres, {numberFmt.format(leads?.rows.length ?? 0)} giriş.
              Aynı sekmede 8 saat içinde yeniden açan kişi yeni giriş sayılmaz.
            </p>
          )}
        </div>
      )}

      {mailFor && <DemoMail rid={rid} slug={mailFor} onClose={() => setMailFor(null)} />}

      <form className="demo-create" onSubmit={create}>
        <label>
          Yeni bağlantı adı
          <input value={slug} placeholder="ör. bayi-toplantisi" maxLength={40} autoComplete="off" spellCheck={false}
            onChange={e => setSlug(e.target.value.toLowerCase())} />
        </label>
        {!!roles?.length && (
          <label>
            Ziyaretçinin veri rolü
            <select value={role} onChange={e => setRole(e.target.value)}>
              {roles.length > 1 && <option value="">Rol seçin</option>}
              {roles.map(r => <option key={r.name} value={r.name}>{r.name}</option>)}
            </select>
          </label>
        )}
        {selected && selected.filters.length === 0 && (
          <p className="hint warn">Bu rol filtresizdir; ziyaretçi bütün satırları görür. Yalnız herkese gösterilebilecek veriyle kullanın.</p>
        )}
        {roles?.length === 0 && (
          <p className="hint warn">Demo için modelde bir veri rolü gerekir. Anlam modelinin Güvenlik ekranında tanımlayın.</p>
        )}
        <button type="submit" disabled={busy || !slug.trim() || roles?.length === 0 || (!!roles && roles.length > 1 && !role)}>
          Demo bağlantısı oluştur
        </button>
      </form>
      {created && (
        <p className="ok-text demo-url">
          Bağlantı oluşturuldu: <code>{created}</code> <CopyButton value={created} label="Bağlantıyı" />
        </p>
      )}
      {error && <p role="alert" className="error-box">{error}</p>}
    </section>
  );
}
