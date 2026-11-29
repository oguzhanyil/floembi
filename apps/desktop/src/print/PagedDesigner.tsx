import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ToolButton, ToolIcon } from "../components/ToolIcon";
import {
  latestReports,
  type ItemKind,
  type PagedLibrary,
  type PagedReport,
  type PrintBand,
  type PrintItem,
  type PrintParameter,
} from "@floem/client";
import { PagedViewer } from "@floem/report";
import { useDocument } from "../document";
import { useClient } from "../api";
import { PagedCanvas } from "./PagedCanvas";
import { Choice, Num, PagedProperties } from "./PagedProperties";
import { bands, item, newReport, paperWidth, tools } from "./pagedModel";
import "./pagedDesigner.css";

const fieldOrder = new Intl.Collator("tr", { numeric: true, sensitivity: "base" });
const searchName = (s: string) => s.toLocaleLowerCase("tr").replaceAll("ı", "i");
const zoomLevels = [0.25, 0.5, 0.6, 0.75, 0.85, 1, 1.25, 1.5, 1.75, 2];

export function PagedDesigner({ id, selectReport, picker }: { id: string; selectReport(id: string): void; picker: ReactNode }) {
  const { doc, editPaged, flushPaged, reload } = useDocument(),
    client = useClient();
  const library = doc!.paginated ?? { reports: [] },
    catalog = latestReports(library),
    tables = doc!.model.tablolar;
  const tableFields = (name: string) =>
    tables
      .find((t) => t.ad === name)
      ?.sutunlar.filter((c) => !c.gizli)
      .map((c) => c.ad) ?? [];
  const [source, setSource] = useState(tables[0]?.ad ?? "");
  const [starter, setStarter] = useState("canvas");
  const [propertiesOpen, setPropertiesOpen] = useState(true);
  const [fieldSearch, setFieldSearch] = useState("");
  const selectedRow = useRef<HTMLButtonElement>(null);
  const inspector = useRef<HTMLLabelElement>(null);
  const studio = useRef<HTMLDivElement>(null);
  const newDialog = useRef<HTMLDialogElement>(null);
  const [bandKey, setBandKey] = useState("detail"),
    [selection, setSelection] = useState<string[]>([]),
    [preview, setPreview] = useState(() => !!catalog.find(r => r.id === id)?.params.some(p => p.key));
  const selected = selection.length === 1 ? selection[0] : "";
  const setSelected = (id: string) => setSelection(id ? [id] : []);
  const [grid, setGrid] = useState(2),
    [zoom, setZoom] = useState(0.85),
    [draw, setDraw] = useState(false),
    [notice, setNotice] = useState("");
  const [version, setVersion] = useState(""),
    [group, setGroup] = useState(""),
    [sort, setSort] = useState(""),
    [param, setParam] = useState("");
  const past = useRef<PagedLibrary[]>([]),
    future = useRef<PagedLibrary[]>([]);
  const t = catalog.find((r) => r.id === id) ?? catalog[0],
    fields = tableFields(t?.table ?? source);
  const [activeId, setActiveId] = useState(id);
  if (id !== activeId) {
    setActiveId(id);
    setFieldSearch("");
    setSelected("");
    setBandKey("detail");
    setVersion("");
    setPreview(!!t?.params.some(p => p.key));
  }
  const key = (b: PrintBand) => b.kind + (b.group || ""),
    b = t?.bands.find((x) => key(x) === bandKey) ?? t?.bands.find((x) => x.kind === "detail");
  const o = b?.objects.find((x) => x.id === selected),
    width = t ? paperWidth(t) : 186;
  const query = searchName(fieldSearch.trim());
  const visibleFields = fields.filter(f => searchName(f).includes(query)).sort(fieldOrder.compare);
  useEffect(() => {
    const row = selectedRow.current;
    const list = row?.parentElement;
    if (!row || !list) return;
    const top = row.offsetTop, bottom = top + row.offsetHeight;
    if (top < list.scrollTop) list.scrollTop = top;
    else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
  }, [selected, preview, bandKey]);
  const runner = useMemo(() => {
    const api = client.pagedRunner(doc!.id);
    return {
      ...api,
      preview: async (...args: Parameters<typeof api.preview>) => {
        const result = await api.preview(...args);
        if (args[2] && !result.latestFromSnapshot) await reload();
        return result;
      },
    };
  }, [client, doc!.id, reload]);
  function put(report: PagedReport) {
    past.current = [...past.current.slice(-49), library];
    future.current = [];
    const before = library.reports.findIndex((r) => r.id === report.id && r.version === report.version);
    editPaged({
      reports:
        before < 0
          ? [...library.reports, report]
          : library.reports.map((r, i) => (i === before ? report : r)),
    });
    setNotice("");
    setActiveId(report.id);
    selectReport(report.id);
  }
  const edit = (p: Partial<PagedReport>) => put({ ...t, ...p });
  function changeTable(table: string) {
    const columns = new Set(tables.find(v => v.ad === table)?.sutunlar.map(c => c.ad));
    const used = [
      ...[...t.groups, ...t.params, ...t.sort].map(v => v.field),
      ...t.bands.flatMap(b => b.objects.flatMap(o => [
        o.field, o.column, o.measure, o.rule?.field, o.formula?.field, o.formula?.other, o.formula?.condition?.field,
      ])),
    ];
    const missing = [...new Set(used.filter((f): f is string => !!f && !columns.has(f)))];
    edit({ table });
    setFieldSearch("");
    setGroup("");
    setParam("");
    setSort("");
    if (missing.length) setNotice("Yeni tabloda bulunmayan alanları tasarımda güncelleyin: " + missing.join(", "));
  }
  const replace = (old: PrintBand, next: PrintBand) =>
    edit({ bands: t.bands.map((v) => (v === old ? next : v)) });
  function valid(band: PrintBand) {
    const flow = band.objects.filter((o) => o.kind === "subreport" || o.kind === "crossTab");
    if (
      flow.length &&
      (flow.length > 1 ||
        !["detail", "reportFooter", "groupFooter"].includes(band.kind) ||
        band.objects.some((v) => v !== flow[0] && v.y + v.h > flow[0].y + 0.01))
    ) {
      setNotice(
        "Alt rapor ve çapraz tablo, detay veya toplam bölümünün sonunda yer alır. Bu nesne için üstte boş alan bırakın.",
      );
      return false;
    }
    return true;
  }
  const patch = (band: PrintBand, id: string, p: Partial<PrintItem>) => {
    const next = { ...band, objects: band.objects.map((v) => (v.id === id ? { ...v, ...p } : v)) };
    if (valid(next)) replace(band, next);
  };
  function move(from: PrintBand, to: PrintBand, obj: PrintItem, x: number, y: number) {
    if (obj.locked || from === to) return;
    const moved = {
      ...obj,
      x: Math.max(0, Math.min(width - obj.w, x)),
      y: Math.max(0, Math.min(400 - obj.h, y)),
    };
    const next = { ...to, height: Math.max(to.height, moved.y + moved.h), objects: [...to.objects, moved] };
    if (!valid(next)) return;
    edit({
      bands: t.bands.map((v) =>
        v === from ? { ...v, objects: v.objects.filter((i) => i.id !== obj.id) } : v === to ? next : v,
      ),
    });
    setBandKey(key(to));
    setSelected(obj.id);
  }
  function duplicate(b: PrintBand, o: PrintItem) {
    const y = Math.min(400 - o.h, o.y + 3),
      copy = {
        ...structuredClone(o),
        id: crypto.randomUUID(),
        locked: false,
        x: Math.min(width - o.w, o.x + 3),
        y,
      };
    const next = { ...b, height: Math.max(b.height, y + o.h), objects: [...b.objects, copy] };
    if (valid(next)) {
      replace(b, next);
      setSelected(copy.id);
    }
  }
  function removeSelection() {
    const ids = new Set(selection);
    const removable = t.bands.flatMap(b => b.objects.filter(o => ids.has(o.id) && !o.locked));
    if (!removable.length) return;
    const removed = new Set(removable.map(o => o.id));
    edit({ bands: t.bands.map(b => ({ ...b, objects: b.objects.filter(o => !removed.has(o.id)) })) });
    setSelection(selection.filter(id => !removed.has(id)));
  }
  function history(redo: boolean) {
    const from = redo ? future : past,
      to = redo ? past : future;
    const before = from.current.pop();
    if (before) {
      to.current.push(library);
      editPaged(before);
      setSelected("");
      setNotice("");
    }
  }
  useEffect(() => {
    if (preview || !t) return;
    function shortcut(e: KeyboardEvent) {
      const target = e.target;
      if (e.defaultPrevented || e.altKey || document.querySelector("dialog:modal") ||
        !(target instanceof HTMLElement) || (target !== document.body && !studio.current?.contains(target)) ||
        target.isContentEditable || target.closest("input, textarea, select")) return;
      const key = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && (key === "z" || key === "y")) {
        e.preventDefault();
        history(key === "y" || e.shiftKey);
      } else if (e.key === "Delete" && selection.length) {
        e.preventDefault();
        removeSelection();
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  });
  function add(band: PrintBand, kind: ItemKind, x = 0, y = 0, field = fields[0], w?: number, h?: number) {
    const flow = kind === "subreport" || kind === "crossTab",
      existing = band.objects.find((o) => o.kind === "subreport" || o.kind === "crossTab");
    if (flow && (!["detail", "groupFooter", "reportFooter"].includes(band.kind) || existing)) {
      setNotice("Alt rapor ve çapraz tablo için boş bir detay veya toplam bölümü sonu seçin.");
      return;
    }
    if (flow) y = Math.max(y, 0, ...band.objects.map((v) => v.y + v.h));
    const height = h ?? (kind === "barcode" ? 15 : kind === "line" ? 0.4 : 7),
      limit = existing?.y ?? 400;
    if (!flow && y + height > limit) {
      setNotice("Bu nesneyi bölümdeki alt raporun veya çapraz tablonun üstüne yerleştirin.");
      return;
    }
    const child = catalog.find((r) => r.id !== t.id);
    const obj = item(kind, {
      field: kind === "field" || kind === "barcode" || flow ? field : "",
      text: kind === "text" ? "Metin" : "",
      x: Math.max(0, Math.min(x, width - 1)),
      y: Math.max(0, Math.min(y, 400 - height)),
      h: height,
      w: Math.min(
        w ?? (flow ? width : kind === "line" ? 65 : 42),
        width - Math.max(0, Math.min(x, width - 1)),
      ),
      ...(kind === "formula" ? { formula: { op: "field", field: fields[0] } } : {}),
      ...(kind === "subreport"
        ? { target: child?.id ?? "", childField: tableFields(child?.table ?? "")[0] ?? "" }
        : {}),
      ...(kind === "crossTab"
        ? {
            column: fields[1] ?? fields[0],
            measure: fields.find((f) => /total|tutar|miktar|quantity/i.test(f)) ?? fields[0],
          }
        : {}),
    });
    replace(band, { ...band, height: Math.max(band.height, obj.y + obj.h), objects: [...band.objects, obj] });
    setBandKey(key(band));
    setSelected(obj.id);
    setDraw(false);
  }
  function formatPage(change: Partial<PagedReport>) {
    const next = { ...t, ...change },
      w = paperWidth(next);
    const oldHeight=paperWidth({...t,landscape:!t.landscape});
    const newHeight=paperWidth({...next,landscape:!next.landscape});
    next.bands = t.bands.map((b) => {
      const height=b.height===oldHeight ? newHeight : Math.min(b.height,newHeight);
      return {...b,height,objects:b.objects.map(o=>({...o,
        x: Math.min(o.x, Math.max(0, w-o.w)), w:Math.min(o.w,w),
        y: Math.min(o.y, Math.max(0,height-o.h)), h:Math.min(o.h,height)
      }))};
    });
    put(next);
  }
  const versions = library.reports.filter((r) => r.id === t?.id).sort((a, b) => b.version - a.version);
  return (
    <div className="pg-studio" ref={studio}>
      <div className="pg-toolbar">
        {picker}
        {t && <>
          <ToolButton icon="design" label="Tasarım" aria-pressed={!preview} onClick={() => setPreview(false)} />
          <ToolButton icon="preview" label="Baskı önizleme" aria-pressed={preview} onClick={async () => {
            try {
              await flushPaged();
              setNotice("");
              setPreview(true);
            } catch (e) {
              setNotice(e instanceof Error ? e.message : String(e));
            }
          }} />
        </>}
        <ToolButton icon="newReport" label="Yeni rapor" aria-haspopup="dialog" onClick={() => {
          setSource(tables[0]?.ad ?? "");
          setStarter("canvas");
          newDialog.current?.showModal();
        }} />
        {t && (
          <>
            <ToolButton icon="copy" label="Raporu kopyala"
              onClick={() => {
                put({
                  ...structuredClone(t),
                  id: crypto.randomUUID(),
                  name: t.name + " kopyası",
                  version: 1,
                });
                setPreview(false);
              }}
            />
            <ToolButton icon="undo" label="Geri al" disabled={!past.current.length || preview} onClick={() => history(false)} />
            <ToolButton icon="redo" label="Yinele" disabled={!future.current.length || preview} onClick={() => history(true)} />
          </>
        )}
      </div>
      <dialog ref={newDialog} className="pg-new-dialog" aria-labelledby="pg-new-heading">
        <form onSubmit={e => {
          e.preventDefault();
          const mode = source ? starter : "canvas";
          put(newReport(source, tableFields(source), mode));
          setPreview(false);
          setBandKey(mode === "canvas" ? "reportHeader" : "detail");
          setVersion("");
          setSelected("");
          newDialog.current?.close();
        }}>
          <header className="modal-head"><h2 id="pg-new-heading">Yeni rapor</h2></header>
          <div className="modal-body form">
            <Choice label="Veri kaynağı" empty="Bağlantısız belge" value={source}
              options={tables.map(v => v.ad)} change={setSource} />
            <Choice label="Başlangıç düzeni" value={source ? starter : "canvas"} change={setStarter}
              options={source ? [["canvas", "Serbest sayfa"], ["record", "Her kayıt için bir form"], ["list", "Veri listesi"]]
                : [["canvas", "Serbest sayfa"]]} />
          </div>
          <footer className="modal-foot">
            <button type="button" onClick={() => newDialog.current?.close()}>İptal</button>
            <button type="submit" className="primary">Oluştur</button>
          </footer>
        </form>
      </dialog>
      {notice && (
        <p className="pg-notice" role="alert">
          {notice}
        </p>
      )}
      {!t || !b ? (
        <p className="pg-empty">
          <strong>Yeni rapor</strong> ile sayfa açın. Metin kutularını ve çizgileri sayfaya
          sürükleyebilirsiniz.
        </p>
      ) : preview ? (
        <PagedViewer key={t.id} dataRev={doc!.revision} library={library} runner={runner} initial={t.id} showReportSelector={false} />
      ) : (
        <div className="pg-work">
          <aside className="pg-panel">
            <details open={propertiesOpen} onToggle={e => setPropertiesOpen(e.currentTarget.open)}>
              <summary>Rapor özellikleri</summary>
              <label>
                Rapor adı
                <input value={t.name} onChange={(e) => edit({ name: e.target.value })} />
              </label>
              <label>
                Kategori
                <input value={t.category} onChange={(e) => edit({ category: e.target.value })} />
              </label>
              <Choice
                label={t.table ? "Bağlı model tablosu" : "Modele bağla"}
                empty={t.table ? undefined : "Bağlantısız belge"}
                value={t.table}
                options={tables.map((v) => v.ad)}
                change={changeTable}
              />
              <div className="pg-pair">
                <Choice
                  label="Kâğıt"
                  value={t.paper}
                  options={["A4", "A3"]}
                  change={(v) => formatPage({ paper: v as PagedReport["paper"] })}
                />
                <Choice
                  label="Yön"
                  value={t.landscape ? "Yatay" : "Dikey"}
                  options={["Dikey", "Yatay"]}
                  change={(v) => formatPage({ landscape: v === "Yatay" })}
                />
              </div>
              <Num
                label="Kenar boşluğu (mm)"
                value={t.margin}
                max={50}
                change={(margin) => formatPage({ margin })}
              />
              <div className="pg-pair">
                <Choice
                  label="Izgara (mm)"
                  value={String(grid)}
                  options={[["0", "Kapalı"], "1", "2", "5"]}
                  change={(s) => setGrid(+s)}
                />
                <Choice
                  label="Yakınlaştırma"
                  value={String(zoom)}
                  options={zoomLevels.map(z => [String(z), "%" + Math.round(z * 100)])}
                  change={(s) => setZoom(+s)}
                />
              </div>
            </details>
            <fieldset>
              <legend>Nesneler</legend>
              <div className="pg-palette">
                {Object.entries(tools).map(([k, n]) => (
                  <ToolButton icon={k as ItemKind} label={n}
                    aria-current={o?.kind === k ? "true" : undefined}
                    key={k}
                    draggable
                    disabled={!fields.length && ["field", "formula", "subreport", "crossTab"].includes(k)}
                    onDragStart={(e) => e.dataTransfer.setData("floem-tool", k)}
                    onClick={() =>
                      add(
                        b,
                        k as ItemKind,
                        0,
                        Math.min(
                          390,
                          Math.max(0, ...b.objects.map((v) => v.y + v.h)) + (b.objects.length ? 2 : 0),
                        ),
                      )
                    }
                  />
                ))}
              </div>
              <ToolButton icon="design" label="Çizgiyi sürükleyerek çiz" aria-pressed={draw} onClick={() => setDraw(!draw)} />
            </fieldset>
            <details open>
              <summary>Veri alanları · {t.table}</summary>
              <input type="search" aria-label="Veri alanı ara" placeholder="Veri alanı ara" value={fieldSearch}
                onChange={e => setFieldSearch(e.target.value)} />
              <div className="pg-fields">
                {visibleFields.map((f) => (
                  <button
                    key={f}
                    type="button" title={f}
                    aria-current={(o?.field === f || o?.formula?.field === f) ? "true" : undefined}
                    draggable
                    onDragStart={(e) => e.dataTransfer.setData("floem-field", f)}
                    onClick={() => add(b, "field", 0, 0, f)}
                  >
                    <ToolIcon icon="field" /><span>{f}</span>
                  </button>
                ))}
                {!!query && !visibleFields.length && <small role="status">Eşleşen alan yok.</small>}
              </div>
            </details>
            <details>
              <summary>Gruplama ve sıralama</summary>
              {t.groups.map((g, i) => (
                <div key={g.field} className="pg-entry">
                  <b>
                    {i + 1}. {g.field}
                  </b>
                  {(["desc", "repeat", "newPage"] as const).map((prop, k) => (
                    <label key={prop}>
                      <input
                        type="checkbox"
                        checked={g[prop] ?? prop === "repeat"}
                        onChange={(e) =>
                          edit({
                            groups: t.groups.map((v, j) =>
                              i === j ? { ...v, [prop]: e.target.checked } : v,
                            ),
                          })
                        }
                      />
                      {["Azalan", "Başlığı yinele", "Yeni sayfada başlat"][k]}
                    </label>
                  ))}
                  <ToolButton icon="remove" label="Grubu kaldır"
                    onClick={() =>
                      edit({
                        groups: t.groups.filter((x) => x !== g),
                        bands: t.bands.filter((b) => b.group !== g.field),
                      })
                    }
                  />
                </div>
              ))}
              <Choice
                label="Grup alanı"
                empty="Alan seçin"
                value={group}
                options={fields.filter((f) => !t.groups.some((g) => g.field === f))}
                change={setGroup}
              />
              <ToolButton icon="add" label="Grup ekle"
                disabled={!fields.includes(group) || t.groups.some((g) => g.field === group)}
                onClick={() => {
                  edit({
                    groups: [...t.groups, { field: group, repeat: true }],
                    bands: [
                      ...t.bands,
                      {
                        kind: "groupHeader",
                        group,
                        height: 9,
                        objects: [item("field", { field: group, bold: true, w: width, h: 8 })],
                      },
                      { kind: "groupFooter", group, height: 8, objects: [] },
                    ],
                  });
                  setGroup("");
                }}
              />
              {t.sort.map((s, i) => (
                <div className="pg-entry" key={i}>
                  {s.field}
                  <label>
                    <input
                      type="checkbox"
                      checked={!!s.desc}
                      onChange={(e) =>
                        edit({ sort: t.sort.map((v, j) => (i === j ? { ...v, desc: e.target.checked } : v)) })
                      }
                    />
                    Azalan
                  </label>
                  <ToolButton icon="remove" label="Sıralamayı kaldır" onClick={() => edit({ sort: t.sort.filter((_, j) => i !== j) })} />
                </div>
              ))}
              <Choice
                label="Sıralama alanı"
                value={sort}
                empty="Alan seçin"
                options={fields}
                change={setSort}
              />
              <ToolButton icon="add" label="Sıralama ekle"
                disabled={!fields.includes(sort) || t.sort.some((s) => s.field === sort)}
                onClick={() => {
                  edit({ sort: [...t.sort, { field: sort }] });
                  setSort("");
                }}
              />
            </details>
            <details>
              <summary>Parametreler</summary>
              {t.params.map((p, i) => {
                const set = (v: Partial<PrintParameter>) =>
                  edit({ params: t.params.map((s, j) => (i === j ? { ...s, ...v } : s)) });
                return (
                  <div key={i} className="pg-entry">
                    <b>{p.field}</b>
                    <label><input type="checkbox" checked={!!p.key} onChange={e => {
                      const checked = e.target.checked;
                      edit({ params: t.params.map((s, j) => j === i ? { ...s, key: checked, op: checked ? "eq" : s.op }
                        : checked && s.key ? { ...s, key: false } : s) });
                    }} />Anahtar (Key)</label>
                    <label>
                      Parametre adı
                      <input value={p.label} onChange={(e) => set({ label: e.target.value })} />
                    </label>
                    <label>
                      Başlangıç değeri
                      <input disabled={p.key}
                        value={String(p.default ?? "")}
                        onChange={(e) => set({ default: e.target.value })}
                      />
                    </label>
                    <Choice
                      label="Girdi türü"
                      value={p.kind}
                      options={[
                        ["choice", "Dinamik seçim"],
                        ["date", "Tarih"],
                        ["number", "Sayı"],
                        ["text", "Metin"],
                      ]}
                      change={(v) => set({ kind: v as PrintParameter["kind"] })}
                    />
                    {!p.key && <Choice
                      label="Filtre"
                      value={p.op}
                      options={[
                        ["eq", "Eşit"],
                        ["ge", "En az / başlangıç"],
                        ["le", "En çok / bitiş"],
                        ["contains", "İçerir"],
                      ]}
                      change={(v) => set({ op: v as PrintParameter["op"] })}
                    />}
                    <ToolButton icon="remove" label="Parametreyi kaldır" onClick={() => edit({ params: t.params.filter((_, j) => j !== i) })} />
                  </div>
                );
              })}
              <Choice
                label="Parametre alanı"
                value={param}
                empty="Alan seçin"
                options={fields}
                change={setParam}
              />
              <ToolButton icon="add" label="Parametre ekle"
                disabled={!fields.includes(param)}
                onClick={() => {
                  let label = param;
                  let n = 2;
                  while (t.params.some((p) => p.label === label)) label = param + " " + n++;
                  edit({ params: [...t.params, { field: param, label, kind: "choice", op: "eq" }] });
                  setParam("");
                }}
              />
            </details>
            <details>
              <summary>Sürümler · v{t.version}</summary>
              <ToolButton icon="newReport" label="Yeni sürüm başlat" onClick={() => put({ ...structuredClone(t), version: t.version + 1 })} />
              <Choice
                label="Önceki sürüm"
                empty="Sürüm seçin"
                value={version}
                options={versions.filter((r) => r.version < t.version).map((r) => String(r.version))}
                change={setVersion}
              />
              <ToolButton icon="restore" label="Sürümü geri yükle"
                disabled={!versions.some((v) => v.version === Number(version) && v.version < t.version)}
                onClick={() => {
                  const old = versions.find((r) => r.version === +version)!;
                  put({ ...structuredClone(old), version: t.version + 1 });
                  setVersion("");
                }}
              />
            </details>
          </aside>
          <PagedCanvas
            key={t.id}
            t={t}
            band={b}
            selectBand={(v) => setBandKey(key(v))}
            selection={selection}
            select={setSelected}
            selectMany={setSelection}
            showProperties={() => requestAnimationFrame(() => {
              inspector.current?.focus();
              inspector.current?.scrollIntoView({ block: "nearest" });
            })}
            add={add}
            change={patch}
            move={move}
            duplicate={duplicate}
            remove={removeSelection}
            grid={grid}
            zoom={zoom}
            changeZoom={direction => setZoom(z => zoomLevels[Math.max(0, Math.min(zoomLevels.length - 1, zoomLevels.indexOf(z) + direction))])}
            draw={draw}
          />
          <aside className="pg-panel">
            <fieldset>
              <legend>
                {bands[b.kind]} {b.group}
              </legend>
              <Num
                label="Bölüm yüksekliği (mm)"
                min={Math.max(0, ...b.objects.map((o) => o.y + o.h))}
                max={400}
                value={b.height}
                change={(height) => replace(b, { ...b, height })}
              />
            </fieldset>
            <fieldset>
              <legend>Bölümdeki nesneler</legend>
              <div className="pg-object-list">
                {b.objects.map((v, i) => {
                  const name = v.text || v.field || v.formula?.field || tools[v.kind];
                  return <button key={v.id} type="button" title={tools[v.kind] + " · " + name}
                    ref={v.id === selected ? selectedRow : undefined} aria-pressed={selection.includes(v.id)}
                    onClick={() => setSelected(v.id)}>
                    <ToolIcon icon={v.kind} /><span>{i + 1}. {name}</span>
                  </button>;
                })}
                {!b.objects.length && <small>Bu bölümde nesne yok.</small>}
              </div>
            </fieldset>
            {selection.length > 1 && <div className="pg-actions">
              <span>{selection.length} nesne seçili</span>
              <ToolButton icon="remove" label="Seçili nesneleri sil" onClick={removeSelection} />
            </div>}
            {o && (
              <>
                <label ref={inspector} tabIndex={-1}>
                  <input
                    type="checkbox"
                    checked={!!o.locked}
                    onChange={(e) => patch(b, o.id, { locked: e.target.checked })}
                  />{" "}
                  Nesneyi kilitle
                </label>
                <fieldset disabled={o.locked}>
                  <Choice
                    label="Bölüme taşı"
                    value={key(b)}
                    options={t.bands.map((v) => [key(v), bands[v.kind] + " " + (v.group || "")])}
                    change={(v) => move(b, t.bands.find((s) => key(s) === v)!, o, o.x, 0)}
                  />
                  <div className="pg-actions">
                    <ToolButton icon="copy" label="Çoğalt" onClick={() => duplicate(b, o)} />
                    <ToolButton icon="front" label="Öne getir"
                      onClick={() => replace(b, { ...b, objects: [...b.objects.filter((v) => v !== o), o] })}
                    />
                    <ToolButton icon="back" label="Arkaya gönder"
                      onClick={() => replace(b, { ...b, objects: [o, ...b.objects.filter((v) => v !== o)] })}
                    />
                  </div>
                  <PagedProperties
                    t={t}
                    b={b}
                    o={o}
                    fields={fields}
                    library={catalog}
                    tableFields={tableFields}
                    edit={(p) => patch(b, o.id, p)}
                    remove={removeSelection}
                  />
                </fieldset>
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
