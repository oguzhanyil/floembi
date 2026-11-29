import type { Visual, VisualFormat, VisualResult, VisualResultColumn, VisualState } from "@floem/client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { SERIES, formatCompact, formatValue, isNumericType, valueLabel } from "./reportUtils";

import type { CrossSelect } from "./charts";

type Raw = string | number | boolean | null;

function useSize<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, size] as const;
}

const fmt = (v: Raw | undefined, c: VisualResultColumn) => formatValue(v ?? null, c.type, c.format);

function useAnimatedScalar(target: Raw, format: VisualFormat, defaultCount = false): Raw {
  const [shown, setShown] = useState<Raw>(target);
  const last = useRef<Raw>(target);
  useEffect(() => {
    let frame = 0;
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const finish = () => { cancelAnimationFrame(frame); last.current = target; setShown(target); };
    const stop = () => { if (document.hidden || media.matches) finish(); };
    document.addEventListener("visibilitychange", stop); media.addEventListener("change", stop);
    const enabled = format.animation === "count" || defaultCount && format.animation == null;
    if (!enabled || typeof target !== "number" || typeof last.current !== "number" || media.matches || document.hidden) finish();
    else {
      const from = last.current, start = performance.now();
      const duration = Math.max(150, Math.min(3000, Number(format.animationDuration) || 800));
      const tick = (now: number) => {
        const progress = Math.min(1, (now-start)/duration), value = from+(target-from)*(1-(1-progress)**3);
        last.current = progress === 1 ? target : value; setShown(last.current);
        if (progress < 1) frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    }
    return () => { cancelAnimationFrame(frame); document.removeEventListener("visibilitychange", stop); media.removeEventListener("change", stop); };
  }, [target, format.animation, format.animationDuration, defaultCount]);
  return shown;
}

// ------------------------------------------------------------------ Kartlar
function bigNumber(v: Raw, c: VisualResultColumn): string {
  if (v === null) return "(Boş)";
  return typeof v === "number" && !c.format ? formatCompact(v) : fmt(v, c);
}

function cardNumber(value: Raw, column: VisualResultColumn, format: VisualFormat) {
  if (value === null && typeof format.cardBlankText === "string") return format.cardBlankText;
  if (typeof value !== "number" || (format.cardPrecision == null && !format.cardDisplayUnits)) return bigNumber(value, column);
  const units = format.cardDisplayUnits || 1;
  const digits = Math.max(0, Math.min(12, format.cardPrecision ?? 2));
  if (units === 1 && format.cardPrecision == null && column.format) return fmt(value, column);
  const percent = column.format?.split(";")[0].includes("%");
  const number = new Intl.NumberFormat("tr-TR", { minimumFractionDigits: format.cardPrecision != null ? digits : 0, maximumFractionDigits: digits }).format(value * (percent ? 100 : 1) / units);
  const suffix = ({ 1000: " B", 1000000: " Mn", 1000000000: " Mr" } as Record<number, string>)[units] ?? "";
  return (percent ? "%" : "") + number + suffix;
}

function CardLabel({ format, text }: { format: VisualFormat; text: string }) {
  return <div className="v-card-label" style={{ color: format.cardLabelColor, fontSize: format.cardLabelSize,
    fontFamily: format.cardLabelFamily, fontWeight: format.cardLabelBold ? 700 : undefined,
    order: format.cardLabelAbove ? -1 : undefined, textAlign: format.cardAlignment }}>{text}</div>;
}

export function CardVisual({ result, format, trend }: { result: VisualResult; format: VisualFormat; trend?: VisualResult }) {
  const c = result.columns[0];
  const v = result.rows[0]?.[0] ?? null;
  const shown = useAnimatedScalar(v, format);
  const [ref, size] = useSize<HTMLDivElement>();
  const text = cardNumber(shown, c, format);
  // Trend şeridi (~42 px) ve etiket için yer bırak
  const avail = size.h - (trend ? 26 : 0) - (format.categoryLabel !== false ? 18 : 0);
  const autoFont = Math.max(16, Math.min(avail * 0.7, size.h * 0.42, (size.w / Math.max(text.length, 3)) * 1.6));
  const font = format.fontSize ? Math.max(8, Math.min(autoFont, format.fontSize)) : autoFont;
  return (
    <div className="v-card" ref={ref} style={{ fontFamily: format.fontFamily, alignItems: format.cardAlignment === "left" ? "flex-start" : format.cardAlignment === "right" ? "flex-end" : undefined }}>
      {format.cardValueVisible !== false && <div className="v-card-value" style={{ fontSize: font, color: format.color, fontWeight: format.cardValueBold === false ? 400 : format.cardValueBold ? 700 : undefined }} title={fmt(v, c)} aria-label={fmt(v, c)}>
        {text}
      </div>}
      {format.categoryLabel !== false && <CardLabel format={format} text={typeof format.text === "string" ? format.text : c.name} />}
      {trend && <TrendStrip result={trend} higherIsBetter={format.higherIsBetter !== false} />}
    </div>
  );
}

/** Veriye bağlı sayı değişimini kısa bir sayma hareketiyle gösterir. */
export function TickerVisual({ result, format }: { result: VisualResult; format: VisualFormat }) {
  const column = result.columns[0];
  const target = result.rows[0]?.[0] ?? null;
  const shown = useAnimatedScalar(target, format, true);
  return (
    <div className="v-ticker" aria-label={`${column?.name ?? "Değer"}: ${column ? bigNumber(target, column) : ""}`}>
      <span className="v-ticker-value">{column ? bigNumber(shown, column) : ""}</span>
      {format.categoryLabel !== false && <span className="v-card-label">{typeof format.text === "string" ? format.text : column?.name}</span>}
    </div>
  );
}

/** Rapor yerleşimi için dikdörtgen, kapsül veya ayırıcı çizgi. */
export function ShapeVisual({ format }: { format: VisualFormat }) {
  const style = format.shapeStyle ?? "rectangle";
  return (
    <div className={`v-shape v-shape-${style}`} style={{ color: format.color, fontFamily: format.fontFamily, fontSize: format.fontSize }}>
      {typeof format.text === "string" && <span>{format.text}</span>}
    </div>
  );
}

export function ImageVisual({ format }: { format: VisualFormat }) {
  const src = typeof format.imageData === "string" && /^data:image\/(png|jpeg|webp|svg\+xml);base64,/i.test(format.imageData)
    ? format.imageData : null;
  return src ? <img className="v-image" src={src} alt={typeof format.altText === "string" ? format.altText : "Rapor görseli"}
    style={{ objectFit: format.imageFit ?? "contain" }} /> :
    <div className="v-image-empty">Görsel eklemek için Biçim bölmesini açın</div>;
}

/** Çok satırlı kart: kategori başına bir satır, her satırda değerler. */
export function MultiCard({ result, format, selected, onSelect }: { result: VisualResult; format: VisualFormat; selected?: unknown; onSelect?: CrossSelect }) {
  const groupCount = result.columns.filter((c) => c.kind === "group").length;
  const values = result.columns.slice(groupCount);
  const hasSel = selected !== undefined;
  const selectable = groupCount > 0 && !!onSelect;
  return (
    <div className="v-multicard">
      {result.rows.map((r, ri) => (
        <div
          key={ri}
          className={`v-mc-row ${hasSel ? (r[0] === selected ? "sel" : "dim") : ""}`}
          role={selectable ? "button" : undefined}
          tabIndex={selectable ? 0 : undefined}
          aria-pressed={selectable ? hasSel && r[0] === selected : undefined}
          onClick={selectable ? () => onSelect(r[0]) : undefined}
          onKeyDown={selectable ? (e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              e.stopPropagation();
              e.currentTarget.click();
            }
          } : undefined}
        >
          {groupCount > 0 && <div className="v-mc-title">{fmt(r[0], result.columns[0])}</div>}
          <div className="v-mc-values" style={format.cardColumns ? { display: "grid", gridTemplateColumns: `repeat(${Math.min(12, Math.max(1,format.cardColumns))}, minmax(0, 1fr))` } : undefined}>
            {values.map((c, ci) => (
              <div key={ci} style={{ display: "flex", flexDirection: "column", textAlign: format.cardAlignment }}>
                {format.cardValueVisible !== false && <div className="v-mc-value" style={{ fontSize: format.fontSize, fontFamily: format.fontFamily, color: format.color, fontWeight: format.cardValueBold === false ? 400 : undefined }}>{cardNumber(r[groupCount + ci], c, format)}</div>}
                {format.categoryLabel !== false && <CardLabel format={format} text={c.name} />}
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

/** KPI: değer, hedef ve fark. Durum renk + simge + metinle gösterilir (yalnızca renk değil). */
export function KpiVisual({ result, format, trend }: { result: VisualResult; format: VisualFormat; trend?: VisualResult }) {
  const [vc, tc] = result.columns;
  const row = result.rows[0] ?? [];
  const value = row[0] ?? null;
  const target = tc ? row[1] ?? null : null;
  const [ref, size] = useSize<HTMLDivElement>();
  const higherIsBetter = format.higherIsBetter !== false;
  let status: "good" | "bad" | null = null;
  let diffText = "";
  let relation = "";
  let marker = "";
  if (typeof value === "number" && typeof target === "number") {
    status = (higherIsBetter ? value >= target : value <= target) ? "good" : "bad";
    relation = value === target ? "Hedefe eşit" : value > target ? "Hedefin üstünde" : "Hedefin altında";
    marker = value === target ? "=" : value > target ? "▲" : "▼";
    if (target !== 0) {
      const diff = (value - target) / Math.abs(target);
      diffText = `${diff >= 0 ? "+" : "-"}%${pct.format(Math.abs(diff) * 100)}`;
    }
  }
  const text = bigNumber(value, vc);
  const avail = size.h - (trend ? 26 : 0) - (tc ? 38 : 18);
  const font = Math.max(16, Math.min(avail * 0.7, size.h * 0.36, (size.w / Math.max(text.length, 3)) * 1.5));
  return (
    <div className="v-kpi" ref={ref}>
      <div className="v-kpi-main">
        <span className="v-card-value" style={{ fontSize: font }}>{text}</span>
        {status && (
          <span className={`v-kpi-status ${status}`} title={relation}>
            {marker} {status === "good" ? "İyi" : "Kötü"}
          </span>
        )}
      </div>
      <div className="v-card-label">{vc.name}</div>
      {tc && (
        <div className="v-kpi-target">
          Hedef: {bigNumber(target, tc)} {diffText && <strong className={status ?? ""}>({diffText})</strong>}
        </div>
      )}
      {trend && <TrendStrip result={trend} higherIsBetter={higherIsBetter} />}
    </div>
  );
}

const pct = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1 });

/**
 * Trend göstergesi: değerin dönemlere göre küçük çizgisi ve son dönemin bir öncekine göre
 * değişimi. Yön renk + ok + metinle gösterilir (yalnızca renge dayanmaz).
 */
export function TrendStrip({ result, higherIsBetter = true }: { result: VisualResult; higherIsBetter?: boolean }) {
  const [axis, val] = result.columns;
  const pts = result.rows.filter((r) => typeof r[1] === "number") as [Raw, number][];
  if (!val || pts.length < 2) return null;
  const ys = pts.map((p) => p[1]);
  const min = Math.min(...ys);
  const max = Math.max(...ys);
  const W = 100;
  const H = 24;
  const xy = ys.map((y, i) => [(i / (ys.length - 1)) * W, H - 2 - ((y - min) / (max - min || 1)) * (H - 4)]);
  const line = xy.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(2)},${y.toFixed(2)}`).join(" ");
  const [lastLabel, last] = pts[pts.length - 1];
  const prev = pts[pts.length - 2][1];
  const change = prev !== 0 ? (last - prev) / Math.abs(prev) : null;
  const up = last >= prev;
  const status = last === prev ? "flat" : up === higherIsBetter ? "good" : "bad";
  const title = pts.map(([a, y]) => `${formatValue(a, axis.type, axis.format)}: ${formatValue(y, val.type, val.format)}`).join("\n");
  return (
    <div className="v-trend" title={`${formatValue(lastLabel, axis.type, axis.format)}, önceki döneme göre

${title}`}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
        <path d={`${line} L${W},${H} L0,${H} Z`} fill={SERIES[0]} opacity={0.12} />
        <path d={line} fill="none" stroke={SERIES[0]} strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
      </svg>
      <div className={`v-trend-text ${status}`}>
        <strong>
          {status === "flat" ? "▬" : up ? "▲" : "▼"}{" "}
          {change === null ? "" : `${change >= 0 ? "+" : "-"}%${pct.format(Math.abs(change) * 100)}`}
        </strong>{" "}
        <span>önceki döneme göre</span>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Metin kutusu
/**
 * Metin kutusu: Biçim bölmesinde yazılan metin. "[Toplam Satış]" gibi köşeli parantez
 * içindeki adlar, Dinamik değerler kutusundaki alanın o anki (filtrelenmiş) değeriyle değişir.
 * "# " ile başlayan satır başlık, "## " ara başlık olur.
 */
export function TextVisual({ v, result, loading }: { v: Visual; result?: VisualResult; loading?: boolean }) {
  const f = v.format;
  const text = typeof f.text === "string" ? f.text : "";
  const values = new Map<string, string>();
  v.values.forEach((ref, i) => {
    const col = result?.columns[i];
    const raw = result?.rows[0]?.[i] ?? null;
    const shown = !col ? (loading ? "…" : "") : formatValue(raw, col.type, col.format) || "(Boş)";
    values.set(valueLabel(ref).toLocaleLowerCase("tr"), shown);
    if (col) values.set(col.name.toLocaleLowerCase("tr"), shown);
  });
  const fill = (line: string) =>
    line.replace(/\[([^\]]+)\]/g, (m, name: string) => values.get(name.trim().toLocaleLowerCase("tr")) || m);
  const content = fill(text);
  const paragraphs = Array.isArray(f.paragraphs) && f.paragraphs.every(p => p && Array.isArray(p.runs) && p.runs.every(r => r && typeof r.text === "string")) &&
    f.paragraphs.map(p => p.runs.map(r => r.text).join("")).join("\n") === text ? f.paragraphs : undefined;
  const ref = useRef<HTMLDivElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [overflows, setOverflows] = useState(false);
  const policy = f.textOverflow ?? "wrap";
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const check = () => setOverflows(el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1 ||
      Array.from(el.children).some((child) => child.scrollWidth > child.clientWidth + 1));
    check();
    const observer = new ResizeObserver(check);
    observer.observe(el);
    let active = true;
    void document.fonts.ready.then(() => { if (active) check(); });
    return () => { active = false; observer.disconnect(); };
  }, [content, paragraphs, f.fontSize, f.fontFamily, f.bold, f.lineHeight, policy]);
  if (!text.trim()) {
    return <div className="v-text v-text-empty">Metni Biçim bölmesindeki "Metin" alanına yazın</div>;
  }
  return (
    <><div ref={ref}
      className={`v-text v-text-${policy}`}
      style={{
        fontSize: Number(f.fontSize) || 14,
        fontFamily: f.fontFamily || undefined,
        lineHeight: Math.max(1, Math.min(2.5, f.lineHeight ?? 1.4)),
        textAlign: (f.align as "left" | "center" | "right") || "left",
        color: typeof f.color === "string" ? f.color : undefined,
        fontWeight: f.bold ? 600 : undefined,
      }}
    >
      {paragraphs && policy !== "ellipsis" ? paragraphs.map((p,i) => <div key={i} style={{ textAlign: p.align }}>
        {p.runs.length ? p.runs.map((r,j) => <span key={j} style={{ color: r.color, fontFamily: r.fontFamily, fontSize: r.fontSize,
          fontWeight: r.bold == null ? undefined : r.bold ? 700 : 400, fontStyle: r.italic ? "italic" : undefined,
          textDecoration: r.underline ? "underline" : undefined }}>{fill(r.text)}</span>) : "\u00a0"}
      </div>) : (policy === "ellipsis" ? [text.replace(/\n/g, " ")] : text.split("\n")).map((line, i) =>
        line.startsWith("# ") ? (
          <div key={i} className="v-text-h1">{fill(line.slice(2))}</div>
        ) : line.startsWith("## ") ? (
          <div key={i} className="v-text-h2">{fill(line.slice(3))}</div>
        ) : (
          <div key={i}>{fill(line) || "\u00a0"}</div>
        ),
      )}
    </div>
    {overflows && policy !== "scroll" && policy !== "grow" && <button type="button" className="v-text-more"
      onPointerDown={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); dialog.current?.showModal(); }}>Metni oku</button>}
    <dialog ref={dialog} className="v-text-dialog" aria-label="Metnin tamamı" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <p>{content}</p><button type="button" onClick={() => dialog.current?.close()}>Kapat</button>
    </dialog></>
  );
}

// ------------------------------------------------------------------ Dilimleyici
export function Slicer({
  result, format, state, onState, fieldType,
}: {
  result: VisualResult;
  format: VisualFormat;
  state: VisualState;
  onState: (s: VisualState) => void;
  fieldType?: VisualResultColumn["type"];
}) {
  const style = format.slicerStyle ?? "list";
  if (style === "range") return <RangeSlicer result={result} state={state} onState={onState} fieldType={fieldType} />;
  return <ListSlicer result={result} state={state} onState={onState} dropdown={style === "dropdown"} />;
}

function ListSlicer({
  result, state, onState, dropdown,
}: {
  result: VisualResult;
  state: VisualState;
  onState: (s: VisualState) => void;
  dropdown: boolean;
}) {
  const col = result.columns[0];
  const items = result.rows.map((r) => r[0]);
  const selected = new Set(state.selected ?? []);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const needle = q.trim().toLocaleLowerCase("tr");
  const shown = needle ? items.filter((it) => fmt(it, col).toLocaleLowerCase("tr").includes(needle)) : items;
  const toggle = (it: Raw) => {
    const next = new Set(selected);
    if (next.has(it)) next.delete(it);
    else next.add(it);
    onState({ ...state, selected: [...next] });
  };
  const summary = selected.size === 0 ? "Tümü" : selected.size === 1 ? fmt([...selected][0], col) : `${selected.size} seçili`;

  const list = (
    <div className="v-slicer-list">
      {items.length > 8 && <input className="v-slicer-search" type="search" aria-label="Dilimleyici değerlerinde ara" placeholder="Ara" value={q} onChange={(e) => setQ(e.target.value)} />}
      <label className="v-slicer-item all">
        <input type="checkbox" checked={selected.size === 0} onChange={() => onState({ ...state, selected: [] })} />
        Tümünü seç
      </label>
      {shown.map((it, i) => (
        <label key={i} className="v-slicer-item">
          <input type="checkbox" checked={selected.has(it)} onChange={() => toggle(it)} />
          {fmt(it, col) || "(Boş)"}
        </label>
      ))}
      {needle && !shown.length && <span role="status">Eşleşen değer yok.</span>}
    </div>
  );

  if (!dropdown) return list;
  return (
    <div className="v-slicer-dd">
      <button className="v-slicer-dd-btn" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span>{summary}</span>
        <span>▾</span>
      </button>
      {open && <div className="v-slicer-dd-pop">{list}</div>}
    </div>
  );
}

function RangeSlicer({
  result, state, onState, fieldType,
}: {
  result: VisualResult;
  state: VisualState;
  onState: (s: VisualState) => void;
  fieldType?: VisualResultColumn["type"];
}) {
  const [minCol] = result.columns;
  const type = fieldType ?? minCol.type;
  const isDateField = type === "date" || type === "datetime";
  const [lo, hi] = [result.rows[0]?.[0] ?? null, result.rows[0]?.[1] ?? null];
  const range = state.range ?? [null, null];
  const norm = (v: Raw) => (v === null ? "" : isDateField ? String(v).slice(0, 10) : String(v));
  const set = (i: 0 | 1, raw: string) => {
    const val = raw === "" ? null : isNumericType(type) ? Number(raw) : raw;
    if (typeof val === "number" && !Number.isFinite(val)) return;
    const next: [string | number | null, string | number | null] = [range[0], range[1]];
    next[i] = val;
    onState({ ...state, range: next });
  };
  const inputType = isDateField ? "date" : isNumericType(type) ? "number" : "text";
  return (
    <div className="v-slicer-range">
      <label>
        Başlangıç
        <input type={inputType} value={norm(range[0] ?? lo)} min={norm(lo)} max={norm(range[1] ?? hi)} placeholder={norm(lo)} onChange={(e) => set(0, e.target.value)} />
      </label>
      <label>
        Bitiş
        <input type={inputType} value={norm(range[1] ?? hi)} min={norm(range[0] ?? lo)} max={norm(hi)} placeholder={norm(hi)} onChange={(e) => set(1, e.target.value)} />
      </label>
      <div className="v-slicer-hint">
        Veri aralığı: {fmt(lo, { ...minCol, type })} – {fmt(hi, { ...minCol, type })}
      </div>
      {(range[0] !== null || range[1] !== null) && (
        <button className="v-slicer-clear" onClick={() => onState({ ...state, range: [null, null] })}>
          Temizle
        </button>
      )}
    </div>
  );
}
