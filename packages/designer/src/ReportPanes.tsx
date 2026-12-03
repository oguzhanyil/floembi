import type { ActionIcon, Agg, FieldRef, ModelTable, ReportPage, ValueRef, Visual, VisualAction, VisualFormat, VisualType } from "@floem/client";
import {
  GridOptionButton, type GridOption, AGG_LABEL, SERIES, VISUAL_DEFS, VISUAL_GROUPS, groupLabel, safeActionIcon, valueLabel, type WellDef, type WellKey,
} from "@floem/report";
import { useEffect, useState, type ReactNode } from "react";
import { FIELD_MIME, isMeasure, readPayload, usesField, type FieldPayload } from "./fields";
import { CalcIcon, ColumnTypeIcon, DateTableIcon, TableIcon } from "./icons";
import { VisualTypeIcon } from "./VisualTypeIcon";
import { RichTextEditor } from "./RichTextEditor";
import { WELL_MIME, readWellDrag, setWell, wellItems, type WellDrag } from "./wells";
import { RuntimePanel } from "./RuntimePanel";

const readField = readPayload;

function VisualFilters({ tables, visual, onChange }: { tables: ModelTable[]; visual: Visual; onChange(v: Visual): void }) {
  const [field, setField] = useState("");
  const [text, setText] = useState("");
  const options = tables.filter(t => !t.gizli).flatMap(t => t.sutunlar.filter(c => !c.gizli)
    .map(c => ({ key: JSON.stringify([t.ad, c.ad]), table: t.ad, column: c.ad, type: c.tip })));
  const selected = options.find(o => o.key === field);
  const numeric = selected && ["int32", "int64", "decimal", "double"].includes(selected.type);
  const value = numeric ? Number(text) : selected?.type === "bool" ? text === "true" : text;
  return <details className="pad"><summary>Görsel filtreleri ({visual.filters.length})</summary>
    {visual.filters.map((f, i) => <div key={i}>{f.table}[{f.column}] {f.op} {f.values.join(", ")}
      <button aria-label="Filtreyi kaldır" onClick={() => onChange({ ...visual, filters: visual.filters.filter((_, n) => n !== i) })}>×</button></div>)}
    <label>Filtre alanı<select value={field} onChange={e => { setField(e.target.value); setText(""); }}>
      <option value="">Alan seçin</option>{options.map(o => <option key={o.key} value={o.key}>{o.table}[{o.column}]</option>)}</select></label>
    <label>Eşit olduğu değer{selected?.type === "bool" ? <select value={text} onChange={e => setText(e.target.value)}>
      <option value="">Seçin</option><option value="true">Doğru</option><option value="false">Yanlış</option></select> :
      <input value={text} type={numeric ? "number" : selected?.type === "date" ? "date" : "text"} onChange={e => setText(e.target.value)} />}</label>
    <button disabled={!selected || !text.trim() || (numeric && !Number.isFinite(value))} onClick={() => {
      if (selected) onChange({ ...visual, filters: [...visual.filters, { table: selected.table, column: selected.column, op: "eq", values: [value] }] });
      setText("");
    }}>Filtre ekle</button>
  </details>;
}

const isValueWell = (k: WellKey) => k === "values" || k === "target";

function Well({
  def, visual, onDrop, onMove, onChange,
}: {
  def: WellDef;
  visual: Visual;
  onDrop: (well: WellDef, field: FieldPayload) => void;
  onMove: (from: WellDrag, to: WellDef, index: number) => void;
  onChange: (v: Visual) => void;
}) {
  const [over, setOver] = useState(false);
  const [dropIndex, setDropIndex] = useState<number | null>(null);
  const items = wellItems(visual, def);
  const remove = (i: number) => onChange(setWell(visual, def, items.filter((_, j) => j !== i)));
  const setAgg = (i: number, agg: Agg) =>
    onChange(setWell(visual, def, items.map((x, j) => (j === i && "agg" in x ? { ...x, agg } : x))));

  return (
    <div
      className={`well ${over ? "over" : ""}`}
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes(FIELD_MIME) && !e.dataTransfer.types.includes(WELL_MIME)) return;
        e.preventDefault();
        setOver(true);
        const rows = [...e.currentTarget.querySelectorAll<HTMLElement>(".well-item")];
        const at = rows.findIndex((row) => e.clientY < row.getBoundingClientRect().top + row.offsetHeight / 2);
        setDropIndex(at < 0 ? rows.length : at);
      }}
      onDragLeave={(e) => {
        if (e.currentTarget.contains(e.relatedTarget as Node)) return;
        setOver(false);
        setDropIndex(null);
      }}
      onDrop={(e) => {
        setOver(false);
        const rows = [...e.currentTarget.querySelectorAll<HTMLElement>(".well-item")];
        const before = rows.findIndex((row) => e.clientY < row.getBoundingClientRect().top + row.offsetHeight / 2);
        const at = before < 0 ? rows.length : before;
        setDropIndex(null);
        const from = readWellDrag(e.dataTransfer.getData(WELL_MIME));
        if (from && from.visualId === visual.id) {
          e.preventDefault();
          onMove(from, def, at);
          return;
        }
        const f = readField(e);
        if (f) {
          e.preventDefault();
          onDrop(def, f);
        }
      }}
    >
      <div className="well-label">
        {def.label}
        {def.optional && <span className="well-opt"> (isteğe bağlı)</span>}
      </div>
      {items.length === 0 && <div className="well-empty">Veri alanlarını buraya ekleyin</div>}
      {items.map((it, i) => (
        <div
          key={i}
          className={`well-item ${dropIndex === i ? "drop-before" : ""}`}
          draggable
          onDragStart={(e) => {
            e.dataTransfer.setData(WELL_MIME, JSON.stringify({ visualId: visual.id, key: def.key, slot: def.slot, index: i } satisfies WellDrag));
            e.dataTransfer.setData(FIELD_MIME, JSON.stringify("measure" in it ? { measure: it.measure } : { table: it.table, column: it.column }));
            e.dataTransfer.effectAllowed = "move";
          }}
        >
          <span className="well-name" title={"measure" in it ? it.measure : `${it.table}[${it.column}]`}>
            {isValueWell(def.key) ? valueLabel(it as ValueRef) : groupLabel(it as FieldRef)}
          </span>
          {isValueWell(def.key) && "agg" in it && (
            <select value={it.agg} onChange={(e) => setAgg(i, e.target.value as Agg)} aria-label="Toplama türü" title="Bu alanın nasıl özetleneceği">
              {(Object.keys(AGG_LABEL) as Agg[]).map((a) => (
                <option key={a} value={a}>
                  {AGG_LABEL[a]}
                </option>
              ))}
            </select>
          )}
          <button className="well-x" onClick={() => remove(i)} aria-label="Kaldır">
            ✕
          </button>
        </div>
      ))}
      {dropIndex === items.length && items.length > 0 && <div className="well-drop-end" aria-hidden="true" />}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="well">
      <div className="well-label">{title}</div>
      <div className="fmt-body">{children}</div>
    </div>
  );
}

function AppearancePanel({ visual, onChange }: { visual: Visual; onChange: (v: Visual) => void }) {
  const f = visual.format;
  const set = (patch: Partial<VisualFormat>) => onChange({ ...visual, format: { ...f, ...patch } });
  const color = (value: string | undefined, fallback: string) => /^#[0-9a-f]{6}$/i.test(value ?? "") ? value! : fallback;
  const presets: { label: string; format: Partial<VisualFormat> }[] = [
    { label: "Sade", format: { backgroundColor: "#ffffff", borderColor: "#e4e9f1", borderWidth: 1, radius: 8, shadow: false } },
    { label: "Yumuşak", format: { backgroundColor: "#f4f8ff", borderColor: "#c9dcf6", borderWidth: 1, radius: 16, shadow: true } },
    { label: "Gece", format: { backgroundColor: "#10284c", borderColor: "#27496f", borderWidth: 1, radius: 14, shadow: true, titleColor: "#ffffff" } },
  ];
  return (
    <>
      <Section title="Hazır stiller">
        <div className="fmt-presets">
          {presets.map((preset) => <button key={preset.label} type="button" onClick={() => set(preset.format)}>{preset.label}</button>)}
        </div>
      </Section>
      <Section title="Görünüm">
        <button type="button" onClick={() => {
          const format = { ...f };
          for (const key of ["backgroundColor", "borderColor", "titleColor", "color", "fontFamily", "fontSize", "titleSize", "colors", "buttonColor", "buttonTextColor", "radius", "padding", "shadow", "animationDuration"])
            delete format[key];
          onChange({ ...visual, format });
        }}>Temadan al</button>
        <div className="fmt-row">
          <label>Arka plan<input type="color" value={color(f.backgroundColor, "#ffffff")} onChange={(e) => set({ backgroundColor: e.target.value })} /></label>
          <label>Kenarlık<input type="color" value={color(f.borderColor, "#d6e0eb")} onChange={(e) => set({ borderColor: e.target.value })} /></label>
        </div>
        <div className="fmt-row">
          <label>Köşe yarıçapı<input type="number" min="0" max="40" value={f.radius ?? 8} onChange={(e) => set({ radius: Number(e.target.value) })} /></label>
          <label>İç boşluk<input type="number" min="0" max="32" value={f.padding ?? 8} onChange={(e) => set({ padding: Number(e.target.value) })} /></label>
        </div>
        <label className="inline"><input type="checkbox" checked={!!f.shadow} onChange={(e) => set({ shadow: e.target.checked })} /> Gölge</label>
        <label className="inline"><input type="checkbox" checked={!!f.initiallyHidden} onChange={(e) => set({ initiallyHidden: e.target.checked })} /> Başlangıçta gizle</label>
        <label>Başlık rengi<input type="color" value={color(f.titleColor, "#201f1e")} onChange={(e) => set({ titleColor: e.target.value })} /></label>
        <label>Başlık boyutu<input type="number" min="10" max="28" value={f.titleSize ?? 12} onChange={(e) => set({ titleSize: Number(e.target.value) })} /></label>
      </Section>
      <Section title="Hareket">
        <label>Animasyon
          <select value={f.animation ?? (visual.type === "ticker" ? "count" : "none")} onChange={(e) => set({ animation: e.target.value as VisualFormat["animation"] })}>
            <option value="none">Kapalı</option>
            <option value="fade">Yumuşak görün</option>
            <option value="rise">Yukarıdan gel</option>
            <option value="pulse">Değer değişince vurgu</option>
            {["card", "ticker"].includes(visual.type) && <option value="count">Sayıyı canlandır</option>}
          </select>
        </label>
        <label>Süre (ms)<input type="number" min="150" max="3000" step="50" value={f.animationDuration ?? (visual.type === "ticker" ? 800 : 500)} onChange={(e) => set({ animationDuration: Number(e.target.value) })} /></label>
        <p className="hint">Hareketler süreyle sınırlıdır. Sistem/tema hareket azaltmayı seçtiyse veya sekme arka plandaysa sayı doğrudan son değere geçer.</p>
      </Section>
    </>
  );
}

const ACTION_ICONS: { value: ActionIcon; label: string }[] = [
  { value: "none", label: "Yok" }, { value: "arrow", label: "İleri" }, { value: "back", label: "Geri" },
  { value: "refresh", label: "Yenile" }, { value: "eye", label: "Göz" }, { value: "link", label: "Bağlantı" },
  { value: "play", label: "Çalıştır" }, { value: "file", label: "Dosya" }, { value: "menu", label: "Menü" },
  { value: "check", label: "Onay" }, { value: "warning", label: "Uyarı" }, { value: "trendUp", label: "Yükseliş" }, { value: "trendDown", label: "Düşüş" }, { value: "clock", label: "Saat" }, { value: "user", label: "Kişi" }, { value: "box", label: "Kutu" },
];

function ActionOptions({ action, onChange, visual, page, pages, measures, allowMenu = false, row = false }: {
  action: VisualAction; onChange: (action: VisualAction) => void; visual: Visual; page: ReportPage;
  pages: ReportPage[]; measures: string[]; allowMenu?: boolean; row?: boolean;
}) {
  const targets = page.visuals.filter((item) => item.id !== visual.id);
  return <>
    <label>Eylem
      <select value={action.type} onChange={(e) => {
        const type = e.target.value as VisualAction["type"];
        onChange({ type,
          pageId: type === "page" ? pages.find((item) => item.id !== page.id)?.id ?? pages[0]?.id : undefined,
          visualId: type === "toggle" ? targets[0]?.id : undefined,
          functionName: type === "function" ? (row ? "filterByValue" : "refresh") : undefined,
          url: type === "url" ? "" : undefined,
          items: type === "menu" ? [] : undefined });
      }}>
        <option value="none">Yok</option>
        <option value="page">Sayfaya git</option>
        <option value="next">Sonraki sayfa</option>
        <option value="previous">Önceki sayfa</option>
        <option value="back">Geçmişte geri dön</option>
        <option value="reset">Filtreleri sıfırla</option>
        <option value="toggle">Nesneyi göster / gizle</option>
        <option value="url">Web adresini aç</option>
        <option value="function">Fonksiyon çalıştır</option>
        {allowMenu && <option value="menu">Menü aç</option>}
      </select>
    </label>
    {action.type === "page" && <label>Hedef sayfa
      <select value={action.pageId ?? ""} onChange={(e) => onChange({ ...action, pageId: e.target.value })}>
        <option value="">Sayfa seçin</option>
        {pages.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </label>}
    {action.type === "page" && <label className="check"><input type="checkbox" checked={!!action.keepContext} onChange={(e) => onChange({ ...action, keepContext: e.target.checked })} />Firma, dönem ve seçim filtrelerini koru</label>}
    {action.type === "toggle" && <label>Hedef nesne
      <select value={action.visualId ?? ""} onChange={(e) => onChange({ ...action, visualId: e.target.value })}>
        <option value="">Nesne seçin</option>
        {targets.map((item) => <option key={item.id} value={item.id}>{item.title || (typeof item.format.text === "string" ? item.format.text : "") || `${VISUAL_DEFS[item.type].label} · ${item.id}`}</option>)}
      </select>
    </label>}
    {action.type === "url" && <><label>Web adresi
      <input type="text" value={action.url ?? ""} placeholder="https://..." onChange={(e) => onChange({ ...action, url: e.target.value })} />
    </label>{row && <p className="hint">Satır değerini adrese eklemek için <code>{"{value}"}</code> yazın. Değer URL için güvenli biçimde kodlanır.</p>}</>}
    {action.type === "function" && <label>Fonksiyon
      <select value={action.functionName ?? "refresh"} onChange={(e) => onChange({ ...action, functionName: e.target.value as VisualAction["functionName"] })}>
        <option value="refresh">Görünümü yeniden sorgula</option>
        <option value="clearSelection">Seçimi temizle</option>
        {row && <option value="filterByValue">Satır değeriyle filtrele</option>}
        <option value="measure">FDX ölçüsünü hesapla</option>
      </select>
    </label>}
    {action.type === "function" && action.functionName === "measure" && <label>FDX ölçüsü
      <select value={action.measure ?? ""} onChange={(e) => onChange({ ...action, measure: e.target.value })}>
        <option value="">Ölçü seçin</option>
        {measures.map((name) => <option key={name} value={name}>{name}</option>)}
      </select>
      {!measures.length && <span className="hint">Önce Desktop'ta Yeni ölçü ile FDX ölçüsü oluşturun.</span>}
    </label>}
    {row && action.type === "page" && <p className="hint">Seçilen satır alanı hedef sayfaya filtre değeri olarak taşınır.</p>}
  </>;
}

function ActionPanel({ visual, page, pages, measures, onChange }: {
  visual: Visual; page: ReportPage; pages: ReportPage[]; measures: string[]; onChange: (v: Visual) => void;
}) {
  const action = visual.format.action ?? { type: "none" as const };
  const setAction = (next: VisualAction) => onChange({ ...visual, format: { ...visual.format, action: next } });
  const items = action.items ?? [];
  const updateItem = (index: number, patch: Partial<(typeof items)[number]>) =>
    setAction({ ...action, items: items.map((item, i) => i === index ? { ...item, ...patch } : item) });
  return <Section title="Tıklama olayı">
    <ActionOptions action={action} onChange={setAction} visual={visual} page={page} pages={pages} measures={measures} allowMenu={visual.type === "button"} />
    {action.type === "menu" && <div className="action-menu-editor">
      <div className="well-label">Menü öğeleri</div>
      {items.map((item, index) => <div className="action-menu-item" key={item.id}>
        <div className="action-menu-item-head"><strong>{index + 1}. öğe</strong>
          <div className="action-menu-item-controls">
            <button type="button" aria-label="Menü öğesini yukarı taşı" disabled={index === 0} onClick={() => {
              const next = [...items]; [next[index - 1], next[index]] = [next[index], next[index - 1]];
              setAction({ ...action, items: next });
            }}>↑</button>
            <button type="button" aria-label="Menü öğesini aşağı taşı" disabled={index === items.length - 1} onClick={() => {
              const next = [...items]; [next[index + 1], next[index]] = [next[index], next[index + 1]];
              setAction({ ...action, items: next });
            }}>↓</button>
            <button type="button" aria-label="Menü öğesini kaldır" onClick={() => setAction({ ...action, items: items.filter((_, i) => i !== index) })}>✕</button>
          </div>
        </div>
        <label>Yazı<input type="text" value={item.label} onChange={(e) => updateItem(index, { label: e.target.value })} /></label>
        <label>Simge<select value={item.icon ?? "arrow"} onChange={(e) => updateItem(index, { icon: e.target.value as ActionIcon })}>
          {ACTION_ICONS.map((icon) => <option key={icon.value} value={icon.value}>{icon.label}</option>)}
        </select></label>
        <ActionOptions action={item.action} onChange={(next) => updateItem(index, { action: next })}
          visual={visual} page={page} pages={pages} measures={measures} />
      </div>)}
      <button type="button" className="action-add" onClick={() => setAction({ ...action, items: [...items, {
        id: `m${Date.now()}${Math.floor(Math.random() * 1000)}`, label: `Öğe ${items.length + 1}`, icon: "arrow",
        action: { type: "page", pageId: pages.find((item) => item.id !== page.id)?.id ?? pages[0]?.id },
      }] })}>+ Menü öğesi ekle</button>
    </div>}
    <p className="hint">Soldaki etkileşim ikonunu açarak sınayın. Web raporunda tıklama doğrudan çalışır.</p>
  </Section>;
}

function RowActionPanel({ visual, page, pages, measures, onChange }: {
  visual: Visual; page: ReportPage; pages: ReportPage[]; measures: string[]; onChange: (v: Visual) => void;
}) {
  const [iconError, setIconError] = useState<string | null>(null);
  const rowAction = visual.format.rowAction;
  const sources = [...visual.group.map((f) => `${f.table}[${f.column}]`),
    ...(visual.type === "table" || visual.type === "treegrid" ? visual.values.map(valueLabel) : [])];
  const setRowAction = (patch: Partial<NonNullable<VisualFormat["rowAction"]>>) => {
    if (!rowAction) return;
    onChange({ ...visual, format: { ...visual.format, rowAction: { ...rowAction, ...patch } } });
  };
  return <Section title="Satır eylemi (ikonlu öğe)">
    <label className="inline"><input type="checkbox" checked={!!rowAction} onChange={(e) => onChange({ ...visual,
      format: { ...visual.format, rowAction: e.target.checked ? { label: "Aç", icon: "link", sourceIndex: 0,
        action: { type: "url", url: "" } } : undefined } })} /> Her satıra eylem ekle</label>
    {rowAction && <>
      <label>İpucu<input type="text" value={rowAction.label} onChange={(e) => setRowAction({ label: e.target.value })} /></label>
      <label>Simge<select value={rowAction.icon} onChange={(e) => setRowAction({ icon: e.target.value as ActionIcon })}>
        {ACTION_ICONS.map((icon) => <option key={icon.value} value={icon.value}>{icon.label}</option>)}
      </select></label>
      <label>Özel ikon (isteğe bağlı)<input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        if (!["image/png", "image/jpeg", "image/webp"].includes(file.type) || file.size > 256 * 1024) {
          setIconError("PNG, JPG veya WebP dosyası seçin; en fazla 256 KB.");
          return;
        }
        const reader = new FileReader();
        reader.onload = () => { if (typeof reader.result === "string") { setRowAction({ iconData: reader.result }); setIconError(null); } };
        reader.onerror = () => setIconError("İkon okunamadı.");
        reader.readAsDataURL(file);
      }} /></label>
      {iconError && <p className="hint" role="alert">{iconError}</p>}
      {safeActionIcon(rowAction.iconData) && <div className="row-icon-preview"><img src={safeActionIcon(rowAction.iconData)} alt="Yüklenen ikon" />
        <button type="button" onClick={() => setRowAction({ iconData: undefined })}>Özel ikonu kaldır</button></div>}
      <label>Taşınacak satır alanı<select value={rowAction.sourceIndex} onChange={(e) => setRowAction({ sourceIndex: Number(e.target.value) })}>
        {sources.map((source, index) => <option key={index} value={index}>{source}</option>)}
      </select></label>
      {!sources.length && <p className="hint">Önce tabloya veya matrise alan ekleyin.</p>}
      <ActionOptions action={rowAction.action} onChange={(next) => setRowAction({ action: next })}
        visual={visual} page={page} pages={pages} measures={measures} row />
    </>}
  </Section>;
}

/** Power BI "Görseli biçimlendir": türün desteklediği seçenekler. */
function FormatPanel({ visual, page, pages, tables, onChange }: { visual: Visual; page: ReportPage; pages: ReportPage[]; tables: ModelTable[]; onChange: (v: Visual) => void }) {
  const f = visual.format;
  const measures = tables.flatMap((table) => table.olculer.map((measure) => measure.ad));
  const def = VISUAL_DEFS[visual.type];
  const set = (patch: Partial<VisualFormat>) => onChange({ ...visual, format: { ...f, ...patch } });
  const gridOption = (option: GridOption, label: string) => {
    const active = f[option] ?? (option === "gridSorting" && visual.type === "table" && !!visual.state?.sort);
    return <GridOptionButton option={option} label={label} active={active} onToggle={() => set({ [option]: !active })} />;
  };
  const isPie = visual.type === "pie" || visual.type === "donut";
  const isChart = !!def.category || isPie || ["scatter", "treemap", "waterfall", "funnel"].includes(visual.type);
  const canPositionLegend = !!def.category || isPie || visual.type === "scatter";
  const labelsOnByDefault = isPie || visual.type === "treemap" || visual.type === "funnel";
  const colors = Array.isArray(f.colors) ? (f.colors as string[]) : [];
  const swatches = labelsOnByDefault || visual.legend?.length ? 8 : visual.type === "waterfall" ? 2 :
    Math.max(1, Math.min(8, visual.values.length + (visual.type === "combo" ? visual.target?.length ?? 0 : 0)));

  if (visual.type === "container") return <><AppearancePanel visual={visual} onChange={onChange} /><ActionPanel visual={visual} pages={pages} page={page} measures={measures} onChange={onChange} /></>;

  if (visual.type === "text") {
    const labels = visual.values.map(valueLabel);
    return (
      <>
      <AppearancePanel visual={visual} onChange={onChange} />
      <Section title="Metin">
        <RichTextEditor key={visual.id} format={f} update={set} />
        <p className="hint">
          "# " ile başlayan satır başlık, "## " ara başlık olur.
          {labels.length > 0 ? (
            <>
              {" "}Dinamik değerler: {labels.map((l) => <code key={l}>[{l}]</code>).reduce<ReactNode[]>((a, c, i) => (i ? [...a, ", ", c] : [c]), [])}
            </>
          ) : (
            " Ölçü değeri göstermek için Alanlar sekmesinde Dinamik değerler kutusuna ölçü ekleyip metne [Ölçü adı] yazın."
          )}
        </p>
        <label>
          Yazı boyutu
          <input type="number" min={8} max={144} value={Number(f.fontSize) || 14} onChange={(e) => set({ fontSize: Number(e.target.value) })} />
        </label>
        <label>Metin yerleşimi
          <select value={f.textOverflow ?? "wrap"} onChange={(e) => set({ textOverflow: e.target.value as VisualFormat["textOverflow"] })}>
            <option value="wrap">Satıra böl</option><option value="grow">İçeriğe göre yüksekliği büyüt</option>
            <option value="ellipsis">Tek satır · üç nokta</option><option value="scroll">Kutuda kaydır</option>
          </select>
        </label>
        <label>Satır aralığı<input type="number" min={1} max={2.5} step={0.1} value={f.lineHeight ?? 1.4}
          onChange={(e) => set({ lineHeight: Number(e.target.value) })} /></label>
        {f.textOverflow === "grow" && <p className="hint">Yükseklik içerikle büyür; diğer nesnelerin konumu korunur.</p>}
        <label>
          Hizalama
          <select value={(f.align as string) || "left"} onChange={(e) => set({ align: e.target.value })}>
            <option value="left">Sola</option>
            <option value="center">Ortaya</option>
            <option value="right">Sağa</option>
          </select>
        </label>
        <label className="inline">
          <input type="checkbox" checked={!!f.bold} onChange={(e) => set({ bold: e.target.checked })} />
          Kalın
        </label>
        <label className="inline">
          Renk
          <input type="color" value={typeof f.color === "string" ? f.color : "#201f1e"} onChange={(e) => set({ color: e.target.value })} />
        </label>
      </Section>
      <ActionPanel visual={visual} page={page} pages={pages} measures={measures} onChange={onChange} />
      </>
    );
  }

  if (visual.type === "shape") return (
    <>
      <AppearancePanel visual={visual} onChange={onChange} />
      <Section title="Şekil">
        <label>Tür
          <select value={f.shapeStyle ?? "rectangle"} onChange={(e) => set({ shapeStyle: e.target.value as VisualFormat["shapeStyle"] })}>
            <option value="rectangle">Dikdörtgen</option>
            <option value="pill">Kapsül</option>
            <option value="line">Ayırıcı çizgi</option>
          </select>
        </label>
        <label>Metin<input type="text" value={typeof f.text === "string" ? f.text : ""} onChange={(e) => set({ text: e.target.value })} /></label>
      </Section>
      <ActionPanel visual={visual} page={page} pages={pages} measures={measures} onChange={onChange} />
    </>
  );

  if (visual.type === "image") return (
    <>
      <AppearancePanel visual={visual} onChange={onChange} />
      <Section title="Görsel dosyası">
        <input type="file" accept="image/png,image/jpeg,image/webp,image/svg+xml" onChange={(e) => {
          const file = e.target.files?.[0];
          if (!file) return;
          if (file.size > 2_000_000) { window.alert("Görsel dosyası en fazla 2 MB olabilir."); return; }
          const reader = new FileReader();
          reader.onload = () => { if (typeof reader.result === "string") set({ imageData: reader.result }); };
          reader.readAsDataURL(file);
        }} />
        <label>Yerleşim
          <select value={f.imageFit ?? "contain"} onChange={(e) => set({ imageFit: e.target.value as VisualFormat["imageFit"] })}>
            <option value="contain">Tamamını göster</option><option value="cover">Alanı doldur</option>
          </select>
        </label>
        <label>Alternatif metin<input type="text" value={f.altText ?? ""} onChange={(e) => set({ altText: e.target.value })} /></label>
      </Section>
      <ActionPanel visual={visual} page={page} pages={pages} measures={measures} onChange={onChange} />
    </>
  );

  if (visual.type === "button") return (
    <>
      <AppearancePanel visual={visual} onChange={onChange} />
      <Section title="Düğme">
        <label>Yazı<input type="text" value={typeof f.text === "string" ? f.text : ""} onChange={(e) => set({ text: e.target.value })} /></label>
        <label>Stil<select value={f.buttonStyle ?? "solid"} onChange={(e) => {
          const buttonStyle = e.target.value as VisualFormat["buttonStyle"];
          set({ buttonStyle, buttonTextColor: buttonStyle === "solid" ? "#ffffff" : f.buttonColor || "#2563eb" });
        }}>
          <option value="solid">Dolu</option><option value="outline">Çerçeveli</option><option value="ghost">Sade</option>
        </select></label>
        <label>Simge<select value={f.buttonIcon ?? "arrow"} onChange={(e) => set({ buttonIcon: e.target.value as VisualFormat["buttonIcon"] })}>
          {ACTION_ICONS.map((icon) => <option key={icon.value} value={icon.value}>{icon.label}</option>)}
        </select></label>
        <div className="fmt-row">
          <label>Düğme rengi<input type="color" value={/^#[0-9a-f]{6}$/i.test(f.buttonColor ?? "") ? f.buttonColor : "#2563eb"} onChange={(e) => set({ buttonColor: e.target.value })} /></label>
          <label>Yazı rengi<input type="color" value={/^#[0-9a-f]{6}$/i.test(f.buttonTextColor ?? "") ? f.buttonTextColor : "#ffffff"} onChange={(e) => set({ buttonTextColor: e.target.value })} /></label>
        </div>
      </Section>
      <ActionPanel visual={visual} page={page} pages={pages} measures={measures} onChange={onChange} />
    </>
  );

  return (
    <>
      <AppearancePanel visual={visual} onChange={onChange} />
      {visual.type === "lineage" && <Section title="Parti inceleme kapsamı">
        <label>Yön<select value={String(f.traceDirection ?? "both")} onChange={(e) => set({ traceDirection: e.target.value })}>
          <option value="both">İleri ve geri</option><option value="upstream">Girdilere doğru</option><option value="downstream">Çıktılara doğru</option></select></label>
        <label>Adım sınırı<input type="number" min="1" max="4" value={Number(f.traceDepth ?? 2)} onChange={(e) => set({ traceDepth: Number(e.target.value) })} /></label>
        <label>Düğüm sınırı<input type="number" min="5" max="100" value={Number(f.traceNodes ?? 40)} onChange={(e) => set({ traceNodes: Number(e.target.value) })} /></label>
        <label>Bağlantı sınırı<input type="number" min="5" max="200" value={Number(f.traceEdges ?? 80)} onChange={(e) => set({ traceEdges: Number(e.target.value) })} /></label>
        <p className="hint">Satırlar: kaynak/hedef anahtarı, kaynak/hedef adı, birim, ilişki. Gösterge: tek seçilecek kök parti alanı. Düğüme tıklamak bu nesnedeki komşuluğu değiştirir; diğer görsellerin parti seçimini değiştirmez. Bağlantı miktarı üretim toplamı değildir.</p>
      </Section>}
      {visual.type === "tolerance" && <Section title="Kalite yorumu"><p className="hint">Değer sırası: ölçüm, alt kabul sınırı, üst kabul sınırı, isteğe bağlı hedef. Her gruplama satırı tek ölçüm kimliğini ve birimini içermeli. Kabul sınırları dahildir; eksik veya ters sınırlar kararsız gösterilir.</p></Section>}
      <Section title="Başlık">
        <label className="inline">
          <input type="checkbox" checked={f.showTitle !== false} onChange={(e) => set({ showTitle: e.target.checked })} />
          Başlığı göster
        </label>
        <input
          type="text"
          value={visual.title ?? ""}
          placeholder="Otomatik"
          onChange={(e) => onChange({ ...visual, title: e.target.value || undefined })}
        />
      </Section>
      {isChart && (
        <Section title="Grafik">
          {visual.type === "combo" && <label className="inline">
            <input type="checkbox" checked={!!f.comboSecondaryAxis} onChange={e => set({ comboSecondaryAxis: e.target.checked })} />
            Çizgiyi sağ eksende göster
          </label>}
          {["bar", "column", "stackedbar", "stackedcolumn", "combo"].includes(visual.type) && <label>
            Kategori sırası
            <select value={f.categoryOrder ?? (visual.type === "combo" ? "axis" : "value")} onChange={e => set({ categoryOrder: e.target.value === "axis" ? "axis" : "value" })}>
              <option value="value">Değere göre azalan</option><option value="axis">Eksen sırası</option>
            </select>
          </label>}
          {["bar", "column", "stackedbar", "stackedcolumn"].includes(visual.type) && !visual.legend?.length && f.categoryOrder !== "axis" && <label>
            En yüksek kaç kategori
            <input type="number" min={1} max={50} value={f.categoryLimit ?? 50}
              onChange={e => set({ categoryLimit: Math.max(1, Math.min(50, Math.trunc(Number(e.target.value) || 50))) })} />
          </label>}
          <label className="inline">
            <input
              type="checkbox"
              checked={labelsOnByDefault ? f.dataLabels !== false : !!f.dataLabels}
              onChange={(e) => set({ dataLabels: e.target.checked })}
            />
            Veri etiketleri
          </label>
          {canPositionLegend && <label>
            Gösterge
            <select value={f.legend ?? (isPie ? "right" : "top")} onChange={(e) => set({ legend: e.target.value as VisualFormat["legend"] })}>
              <option value="top">Üstte</option>
              <option value="bottom">Altta</option>
              <option value="right">Sağda</option>
              <option value="none">Gizli</option>
            </select>
          </label>}
          {def.category && (
            <>
              <label className="inline">
                <input type="checkbox" checked={f.xAxisTitle !== false} onChange={(e) => set({ xAxisTitle: e.target.checked })} />
                Kategori ekseni başlığı
              </label>
              <label className="inline">
                <input type="checkbox" checked={!!f.yAxisTitle} onChange={(e) => set({ yAxisTitle: e.target.checked })} />
                Değer ekseni başlığı
              </label>
            </>
          )}
        </Section>
      )}
      {isChart && (
        <Section title="Renkler">
          <p className="hint">Seriler sabit sırayla renklenir; sırayı buradan değiştirebilirsiniz.</p>
          <div className="fmt-colors">
            {Array.from({ length: swatches }, (_, i) => (
              <label key={i} className="fmt-color" title={`${i + 1}. renk`}>
                <input
                  type="color"
                  value={colors[i] || SERIES[i]}
                  onChange={(e) => {
                    const next = SERIES.map((c, j) => colors[j] || c);
                    next[i] = e.target.value;
                    set({ colors: next });
                  }}
                />
              </label>
            ))}
            {colors.length > 0 && (
              <button className="link" onClick={() => set({ colors: undefined })}>
                Varsayılana dön
              </button>
            )}
          </div>
        </Section>
      )}
      {(visual.type === "table" || visual.type === "matrix" || visual.type === "treegrid") && (
        <><Section title={visual.type === "matrix" ? "Matris" : visual.type === "treegrid" ? "Ağaç tablo" : "AG Grid tablo"}>
          <label className="inline">
            <input type="checkbox" checked={f.banded !== false} onChange={(e) => set({ banded: e.target.checked })} />
            Satırları dönüşümlü renklendir
          </label>
          {visual.type !== "table" && !(visual.type === "treegrid" && f.gridDataMode === "server") && <>
            <label>Başlangıç hiyerarşi düzeyi
              <input type="number" min={1} max={Math.max(1, visual.group.length)} value={f.matrixInitialDepth ?? 1}
                onChange={e => set({ matrixInitialDepth: Math.max(1, Math.min(visual.group.length, Math.trunc(Number(e.target.value) || 1))) })} />
            </label>
            <label>Satır hiyerarşisi
              <select value={f.matrixRowLayout ?? (visual.type === "matrix" ? "columns" : "compact")}
                onChange={(e) => set({ matrixRowLayout: e.target.value as "columns" | "compact" })}>
                <option value="columns">Her düzey ayrı sütun</option>
                <option value="compact">Girintili tek sütun</option>
              </select>
            </label>
            <p className="hint">Tek oklu düğmeler hiyerarşiyi bir basamak açar veya kapatır. Excel çıktısında düzeyler ayrı sütunlarda, kapalı detaylar açılabilir satır gruplarındadır.</p>
          </>}
          {visual.type === "treegrid" && <div className="grid-option-group" role="group" aria-label="Ağaç tablo araçları">
            {gridOption("gridSearch", f.gridDataMode === "server" ? "Dal gruplarında ara" : "Ağaçta ara")}
            {f.gridDataMode === "server" ? gridOption("showTotals", "Dal toplamını göster") : gridOption("gridSorting", "Ağaç sıralaması")}
          </div>}
          {(visual.type === "table" || visual.type === "treegrid") && <>
            <label>Veri kapsamı<select aria-label="Tablo veri kapsamı" value={f.gridDataMode ?? "loaded"} onChange={(e) => set({ gridDataMode: e.target.value as "loaded" | "server" })}>
              <option value="loaded">Getirilen sonuçlar · mevcut davranış</option><option value="server">Sunucuda arama ve sayfalama</option>
            </select></label>
            {f.gridDataMode === "server" && <>
              <label>Sunucu sayfa boyutu<select aria-label="Sunucu sayfa boyutu" value={Number(f.gridPageSize) || 100} onChange={(e) => set({ gridPageSize: Number(e.target.value) })}>
                {[25,50,100,250,500].map((n) => <option key={n} value={n}>{n}</option>)}
              </select></label>
              <p className="hint">Arama tüm sonuç gruplarını kapsar. Genel toplam rapor filtreleriyle hesaplanır; sonuç araması ve sütun filtrelerinden bağımsızdır. Excel/CSV en fazla 100.000, PDF 2.000 grup aktarır. Ağaçta her dal ayrı yüklenir; indirme o dalın bu düzeyini kapsar.</p>
            </>}
          </>}
          {visual.type === "table" && <>
            <div className="grid-option-group" role="group" aria-label="Tablo araçları">
              {gridOption("gridFilters", "Sütun filtreleri")}
              {gridOption("gridSorting", "Sütun başlığından sıralama")}
              {gridOption("gridSearch", "Tabloda ara")}
              {gridOption("gridColumnChooser", "Sütun seçici")}
              {gridOption("gridFitColumns", "Sütunları nesneye sığdır")}
              {gridOption("gridPinFirstColumn", "İlk sütunu sabitle")}
              {gridOption("gridRowCount", "Satır sayısını göster")}
              {gridOption("showTotals", "Genel toplamı göster")}
              {f.gridDataMode !== "server" && gridOption("gridPagination", "Sayfalama")}
            </div>
            {f.gridDataMode !== "server" && f.gridPagination === true && <label>Sayfa başına satır
              <select value={Number(f.gridPageSize) || 100} onChange={(e) => set({ gridPageSize: Number(e.target.value) })}>
                {[25, 50, 100, 250].map((n) => <option key={n} value={n}>{n}</option>)}
              </select></label>}
          </>}
          {visual.type === "table" && (
            <>
              <label className="inline">
                <input type="checkbox" checked={!!f.detailOnly} onChange={(e) => set({ detailOnly: e.target.checked })} />
                Ayrıntı tablosu: yalnızca seçim yapılınca göster
              </label>
              <p className="hint">
                Ana-ayrıntı: ana tablodaki bir satıra tıklamak, o satırın tüm alanlarıyla diğer görselleri filtreler
                (ör. fatura satırı → fatura kalemleri).
              </p>
            </>
          )}
        </Section>
        <RowActionPanel visual={visual} page={page} pages={pages} measures={measures} onChange={onChange} /></>
      )}
        {(visual.type === "card" || visual.type === "ticker" || visual.type === "multicard") && (
        <Section title="Kart">
          <label className="inline">
            <input type="checkbox" checked={f.categoryLabel !== false} onChange={(e) => set({ categoryLabel: e.target.checked })} />
            Kategori etiketi
          </label>
            {visual.type !== "ticker" && <>
              <label className="inline"><input type="checkbox" checked={!!f.cardLabelAbove} onChange={e => set({cardLabelAbove:e.target.checked})} />Etiket değerin üstünde</label>
              <label>Etiket boyutu<input type="number" min={8} max={144} value={f.cardLabelSize ?? 12} onChange={e => set({cardLabelSize:Math.min(144,Math.max(8,Number(e.target.value)))})}/></label>
              <label>Etiket rengi<input type="color" value={f.cardLabelColor ?? "#526277"} onChange={e => set({cardLabelColor:e.target.value})}/></label>
              {visual.type === "multicard" && <label>Kart sütunları<input type="number" min={1} max={12} value={f.cardColumns ?? 1} onChange={e => set({cardColumns:Math.max(1,Math.min(12,Number(e.target.value)))})}/></label>}
            </>}
          {visual.group.length > 0 && (
            <label>
              Trend yönü
              <select value={f.higherIsBetter === false ? "low" : "high"} onChange={(e) => set({ higherIsBetter: e.target.value === "high" })}>
                <option value="high">Artış iyi (yeşil)</option>
                <option value="low">Azalış iyi (yeşil)</option>
              </select>
            </label>
          )}
          <p className="hint">Trend ekseni (ör. Tarih[Ay]) eklenirse değerin altında eğilim çizgisi ve önceki döneme göre değişim görünür.</p>
        </Section>
      )}
      {visual.type === "kpi" && (
        <Section title="KPI">
          <label>
            Yön
            <select value={f.higherIsBetter === false ? "low" : "high"} onChange={(e) => set({ higherIsBetter: e.target.value === "high" })}>
              <option value="high">Yüksek olması iyi</option>
              <option value="low">Düşük olması iyi</option>
            </select>
          </label>
        </Section>
      )}
      {visual.type === "slicer" && (
        <Section title="Dilimleyici">
          <label>
            Stil
            <select
              value={f.slicerStyle ?? "list"}
              onChange={(e) => onChange({ ...visual, format: { ...f, slicerStyle: e.target.value as VisualFormat["slicerStyle"] }, state: {} })}
            >
              <option value="list">Liste</option>
              <option value="dropdown">Açılır liste</option>
              <option value="range">Aralık (tarih / sayı / metin)</option>
            </select>
          </label>
        </Section>
      )}
      {(["card", "multicard", "kpi", "icon"].includes(visual.type)) &&
        <ActionPanel visual={visual} page={page} pages={pages} measures={measures} onChange={onChange} />}
    </>
  );
}

/** Seçili görsel yokken: sayfa ayarları ve Detaya git (drill-through) alanları (Power BI'daki gibi). */
function PageSettings({ page, onChange }: { page: ReportPage; onChange: (p: ReportPage) => void }) {
  const [over, setOver] = useState(false);
  const fields = page.drillthrough ?? [];
  return (
    <>
      <div className="viz-selected">Sayfa: {page.name}</div>
      <Section title="Tuval">
        <label>Başlangıç görünümü<select aria-label="Sayfanın başlangıç görünümü" value={page.displayOption ?? "FitToPage"} onChange={(e) => onChange({ ...page, displayOption: e.target.value as ReportPage["displayOption"] })}>
          <option value="FitToPage">Sayfaya sığdır</option><option value="FitToWidth">Genişliğe sığdır</option><option value="ActualSize">Gerçek boyut · %100</option>
        </select></label>
        <label>Sayfa rengi<input type="color" value={page.backgroundColor && /^#[0-9a-f]{6}$/i.test(page.backgroundColor) ? page.backgroundColor : "#ffffff"}
          onChange={(e) => onChange({ ...page, backgroundColor: e.target.value })} /></label>
        <label>Tuval saydamlığı (%)<input aria-label="Tuval saydamlığı" type="number" min={0} max={100} value={page.backgroundTransparency ?? 0} onChange={(e) => { const n = e.currentTarget.valueAsNumber; if (Number.isFinite(n) && n >= 0 && n <= 100) onChange({ ...page, backgroundTransparency: n }); }} /></label>
        <button type="button" onClick={() => { const next = { ...page }; delete next.backgroundColor; delete next.backgroundTransparency; onChange(next); }}>Tuval rengini temadan al</button>
        <label>Tuval dışı alan<input aria-label="Tuval dışı alan rengi" type="color" value={page.outspaceColor?.slice(0,7) ?? "#e9e8e6"} onChange={(e) => onChange({ ...page, outspaceColor: e.target.value })} /></label>
        <label>Dış alan saydamlığı (%)<input aria-label="Dış alan saydamlığı" type="number" min={0} max={100} value={page.outspaceTransparency ?? 0} onChange={(e) => { const n = e.currentTarget.valueAsNumber; if (Number.isFinite(n) && n >= 0 && n <= 100) onChange({ ...page, outspaceTransparency: n }); }} /></label>
        <button type="button" onClick={() => { const next = { ...page }; delete next.outspaceColor; delete next.outspaceTransparency; onChange(next); }}>Dış alanı uygulamadan al</button>
      </Section>
      <div
        className={`well ${over ? "over" : ""}`}
        onDragOver={(e) => {
          if (!e.dataTransfer.types.includes(FIELD_MIME)) return;
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          setOver(false);
          const f = readField(e);
          if (!f || isMeasure(f)) return;
          e.preventDefault();
          if (!fields.some((x) => x.table === f.table && x.column === f.column)) {
            onChange({ ...page, drillthrough: [...fields, { table: f.table, column: f.column }] });
          }
        }}
      >
        <div className="well-label">Detaya git (drill-through)</div>
        {fields.length === 0 && <div className="well-empty">Detay alanlarını buraya sürükleyin</div>}
        {fields.map((f, i) => (
          <div key={`${f.table}.${f.column}`} className="well-item">
            <span className="well-name" title={`${f.table}[${f.column}]`}>
              {f.column}
            </span>
            <button
              className="well-x"
              onClick={() => onChange({ ...page, drillthrough: fields.filter((_, j) => j !== i) })}
              aria-label="Kaldır"
            >
              ✕
            </button>
          </div>
        ))}
      </div>
      <p className="hint pad">
        Bu sayfayı bir detay sayfası yapar. Başka bir sayfadaki görselde bu alanın bir değerine tıklayınca görsel
        başlığında <strong>↪ Detaya git</strong> çıkar; bu sayfa o değere filtrelenmiş açılır, üstte <strong>← Geri</strong> düğmesi olur.
      </p>
    </>
  );
}

/** Power BI "Görselleştirmeler" bölmesi: görsel türleri + seçili görselin alanları ve biçimi. */
export function VisualizationsPane({
  page, pages, tables, onPageChange, visual, onDuplicate, onShiftLayer, onPickType, onChange, onDropToWell, onMoveWell, formatRequest = 0, themeControls, layoutControls, components,
}: {
  themeControls?: ReactNode;
  components?: import("@floem/client").ComponentDefinition[];
  layoutControls?: ReactNode;
  page: ReportPage;
  pages: ReportPage[];
  tables: ModelTable[];
  onPageChange: (p: ReportPage) => void;
  visual: Visual | null;
  formatRequest?: number;
  onDuplicate: () => void;
  onShiftLayer: (step: -1 | 1) => void;
  onPickType: (t: VisualType) => void;
  onChange: (v: Visual) => void;
  onDropToWell: (well: WellDef, field: FieldPayload) => void;
  onMoveWell: (from: WellDrag, to: WellDef, index: number) => void;
}) {
  const [tab, setTab] = useState<"fields" | "format">("fields");
  useEffect(() => { if (formatRequest) setTab("format"); }, [formatRequest]);
  return (
    <aside className="viz-pane">
      <h3>Görselleştirmeler</h3>
      {VISUAL_GROUPS.map((g) => (
        <div key={g} className="viz-group">
          <div className="viz-group-label">{g}</div>
          <div className="viz-types">
            {(Object.keys(VISUAL_DEFS) as VisualType[])
              .filter((t) => VISUAL_DEFS[t].group === g)
              .map((t) => (
                <button
                  key={t}
                  className={`viz-type ${visual?.type === t ? "active" : ""}`}
                  title={visual && visual.type !== "container" && t !== "container" ? `${VISUAL_DEFS[t].label} olarak değiştir` : `Yeni ${VISUAL_DEFS[t].label.toLowerCase()}`}
                  aria-label={VISUAL_DEFS[t].label} aria-pressed={visual?.type === t}
                  onClick={() => onPickType(t)}
                >
                  <VisualTypeIcon type={t} />
                </button>
              ))}
          </div>
        </div>
      ))}
      <div className="viz-tabs" role="tablist" aria-label="Seçili nesnenin ayarları">
        <button role="tab" disabled={!visual} aria-selected={!!visual && tab === "fields"}
          onClick={() => setTab("fields")}>Alanlar</button>
        <button role="tab" disabled={!visual} aria-selected={!!visual && tab === "format"}
          onClick={() => setTab("format")}>Biçim</button>
      </div>
      {visual ? (
        <>
          <div className="viz-selected">{VISUAL_DEFS[visual.type].label}</div>
          {tab === "fields" && <VisualFilters key={visual.id} tables={tables} visual={visual} onChange={onChange} />}
          {tab === "fields" ? (
            VISUAL_DEFS[visual.type].wells.map((w) => (
              <Well key={`${w.key}-${w.slot ?? ""}`} def={w} visual={visual} onDrop={onDropToWell} onMove={onMoveWell} onChange={onChange} />
            ))
          ) : (
            <>
              <Section title="Nesne düzeni">
                <div className="fmt-actions">
                  <button type="button" onClick={onDuplicate}>Çoğalt</button>
                  <button type="button" onClick={() => onShiftLayer(-1)} disabled={page.visuals[0]?.id === visual.id}>Geriye</button>
                  <button type="button" onClick={() => onShiftLayer(1)} disabled={page.visuals.at(-1)?.id === visual.id}>Öne</button>
                </div>
                <label className="inline"><input type="checkbox" checked={!!visual.format.locked}
                  onChange={(e) => onChange({ ...visual, format: { ...visual.format, locked: e.target.checked } })} /> Nesneyi kilitle</label>
                <label>Opaklık ({Math.round((visual.format.opacity ?? 1) * 100)}%)<input type="range" min="0" max="100"
                  value={Math.round((visual.format.opacity ?? 1) * 100)}
                  onChange={(e) => onChange({ ...visual, format: { ...visual.format, opacity: Number(e.target.value) / 100 } })} /></label>
              </Section>
              <Section title="Sağ tık ve indirme">
                <label className="inline"><input type="checkbox" checked={visual.format.contextMenu ?? visual.format.gridContextMenu ?? true}
                  onChange={(e) => onChange({ ...visual, format: { ...visual.format, contextMenu: e.target.checked } })} />Sağ tık menüsü</label>
                {!["container", "shape", "image", "button"].includes(visual.type) && <>
                  <label className="inline"><input type="checkbox" checked={visual.format.exportData ?? visual.format.gridExport ?? true}
                    onChange={(e) => onChange({ ...visual, format: { ...visual.format, exportData: e.target.checked } })} />Veri indirmeye izin ver</label>
                  {([ ["exportPdf", "gridExportPdf", "PDF"], ["exportExcel", "gridExportExcel", "Excel"], ["exportCsv", "gridExportCsv", "CSV"] ] as const).map(([key, legacy, label]) =>
                    <label className="inline" key={key}><input type="checkbox" checked={visual.format[key] ?? visual.format[legacy] ?? true}
                      disabled={!(visual.format.exportData ?? visual.format.gridExport ?? true)}
                      onChange={(e) => onChange({ ...visual, format: { ...visual.format, [key]: e.target.checked } })} />{label} indirme</label>)}
                  <p className="hint">İndirme, nesnenin gösterdiği veriyi aktarır. PDF bir veri dökümüdür.</p>
                </>}
              </Section>
              <RuntimePanel key={visual.id} visual={visual} tables={tables} components={components} page={page} pages={pages} onChange={onChange} />
              <FormatPanel visual={visual} page={page} pages={pages} tables={tables} onChange={onChange} />
            </>
          )}
        </>
      ) : (
        <>
          <p className="hint pad">Alanlarını görmek için sayfada bir görsel seçin ya da yukarıdan yeni görsel ekleyin.</p>
          <PageSettings page={page} onChange={onPageChange} />
        </>
      )}
      {themeControls}
      {layoutControls}
    </aside>
  );
}

/** Rapor görünümündeki "Veri" bölmesi: alanı işaretle ya da sürükle. Gizli alanlar görünmez (Power BI). */
export function FieldsPane({
  tables, visual, onToggle, onEditMeasure,
}: {
  tables: ModelTable[];
  visual: Visual | null;
  onToggle: (field: FieldPayload, checked: boolean) => void;
  onEditMeasure?: (name: string) => void;
}) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [q, setQ] = useState("");
  const needle = q.trim().toLocaleLowerCase("tr");
  const visible = tables.filter((t) => !t.gizli).sort((a, b) => a.ad.localeCompare(b.ad, "tr"));
  return (
    <aside className="data-pane">
      <h3>Veri</h3>
      <input className="search" type="search" aria-label="Tablo, sütun veya ölçü ara" placeholder="Tablo, sütun veya ölçü ara" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="tree-scroll">
        {visible.map((t) => {
          const tableMatch = t.ad.toLocaleLowerCase("tr").includes(needle);
          const cols = t.sutunlar.filter((c) => !c.gizli && (tableMatch || c.ad.toLocaleLowerCase("tr").includes(needle)));
          const measures = t.olculer.filter((m) => tableMatch || m.ad.toLocaleLowerCase("tr").includes(needle));
          if (needle && !cols.length && !measures.length && !t.ad.toLocaleLowerCase("tr").includes(needle)) return null;
          const bound = !!visual && (cols.some(c => usesField(visual, {table:t.ad, column:c.ad})) || measures.some(m => usesField(visual, {measure:m.ad})));
          const expanded = !!needle || (open[t.ad] ?? bound);
          return (
            <div key={t.ad}>
              <div className="dp-table">
                <button className="chev-btn" onClick={() => setOpen((o) => ({ ...o, [t.ad]: !expanded }))} aria-expanded={expanded} aria-label={`${t.ad} alanlarını aç/kapat`}>
                  {expanded ? "▾" : "▸"}
                </button>
                <button className="dp-label" aria-expanded={expanded} onClick={() => setOpen((o) => ({ ...o, [t.ad]: !expanded }))}>
                  {t.tarih_tablosu ? <DateTableIcon /> : <TableIcon />}
                  <span>{t.ad}</span>{bound && <small> · Bağlı</small>}
                </button>
              </div>
              {expanded &&
                measures.map((m) => {
                  const field: FieldPayload = { measure: m.ad };
                  const checked = !!visual && usesField(visual, field);
                  return (
                    <label
                      key={`m:${m.ad}`}
                      className="dp-col field measure"
                      draggable
                      onDragStart={(e) => {
                        e.dataTransfer.setData(FIELD_MIME, JSON.stringify(field));
                        e.dataTransfer.effectAllowed = "copy";
                      }}
                      title={`${m.ifade}\n\nGörsele eklemek için işaretleyin ya da sürükleyin; düzenlemek için ✎`}
                    >
                      <input type="checkbox" checked={checked} onChange={(e) => onToggle(field, e.target.checked)} />
                      <CalcIcon />
                      <span>{m.ad}</span>
                      {onEditMeasure && (
                        <button
                          className="dp-edit"
                          onClick={(e) => {
                            e.preventDefault();
                            onEditMeasure(m.ad);
                          }}
                          aria-label={`${m.ad} ölçüsünü düzenle`}
                          title="Formül çubuğunda düzenle"
                        >
                          ✎
                        </button>
                      )}
                    </label>
                  );
                })}
              {expanded &&
                cols.map((c) => {
                  const checked = !!visual && usesField(visual, { table: t.ad, column: c.ad });
                  return (
                    <label
                      key={c.ad}
                      className="dp-col field"
                      draggable
                      onDragStart={(e) => {
                        e.dataTransfer.setData(FIELD_MIME, JSON.stringify({ table: t.ad, column: c.ad }));
                        e.dataTransfer.effectAllowed = "copy";
                      }}
                      title="Görsele eklemek için işaretleyin ya da sürükleyin"
                    >
                      <input type="checkbox" checked={checked} onChange={(e) => onToggle({ table: t.ad, column: c.ad }, e.target.checked)} />
                      <ColumnTypeIcon c={c} />
                      <span>{c.ad}</span>
                    </label>
                  );
                })}
            </div>
          );
        })}
      </div>
    </aside>
  );
}
