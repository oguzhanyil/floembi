import type { AnalyticsConfig, MetricEvidence, MetricReceipt } from "./analytics";
import type { FormKind, PrintChoices, PrintRecord, PrintTemplate } from "./printForms";
import type { PagedLibrary, PrintOutput } from "./paginated";
export * from "./paginated";
export * from "./printForms";
export * from "./printLayout";
export * from "./freeText";
import type { ScenarioDefinition, ScenarioQuery, ScenarioReceipt, ScenarioWorkflow } from "./scenarios";
export type { ScenarioDefinition, ScenarioParameter, ScenarioOutput, ScenarioQuery, ScenarioReceipt, ScenarioProposal, ScenarioScope, ScenarioProposalInput, ScenarioHistory, ScenarioWorkflow } from "./scenarios";
export type { AnalyticsConfig, AnalyticsMetric, AnalyticsRule, MetricEvidence, MetricReceipt } from "./analytics";
/**
 * Floem istemci sözleşmesi.
 *
 * Arayüz bileşenleri (model görünümü, rapor, görseller) yalnızca bu tiplerle
 * konuşur. Desktop'ta yerel servise, web'de floembi.app sunucusuna bağlanan
 * iki ayrı implementasyon olacak; böylece web'de düzenleme ileride eklenebilir.
 */

export interface ApiErrorBody {
  code: string;
  message: string;
  detail?: string;
}

export class FloemApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly detail?: string,
  ) {
    super(message);
  }
}

export type AuthKind = "sql" | "windows" | "none" | "bearer" | "api_key";

export type ConnectionKind = string;

export type ConnectionSettings = Record<string, string | boolean>;
export interface ConnectorType {
  kind: ConnectionKind;
  label: string;
  family: "database" | "api" | "file";
  auth_methods: AuthKind[];
  default_mode: "snapshot";
  capabilities: {
    list_sources: boolean; preview: boolean; import_snapshot: boolean;
    sql_import: boolean; gateway_refresh: boolean; live_query: boolean;
  };
  fields: { key: string; label: string; type: "text" | "boolean"; required: boolean;
    default: string | boolean | null; placeholder: string | null; choices?: string[] }[];
}

export interface ConnectionInput {
  kind: ConnectionKind;
  settings?: ConnectionSettings;
  server?: string;
  database?: string | null;
  auth: AuthKind;
  user?: string | null;
  password?: string | null;
  trust_server_certificate?: boolean;
  remember_password: boolean;
}

export interface Connection {
  id: string;
  kind: ConnectionKind;
  server: string;
  database: string | null;
  auth: AuthKind;
  user: string | null;
  trust_server_certificate: boolean;
  settings?: ConnectionSettings;
}

export interface ServerInfo {
  version: string;
  edition: string;
  database: string;
  login: string;
}

export interface ConnectResult extends Connection {
  server_info: ServerInfo;
  databases: string[];
}

export interface DbObject {
  schema: string;
  name: string;
  type: "TABLE" | "VIEW";
  row_count: number | null;
}

export interface ColumnInfo {
  name: string;
  data_type: string;
  nullable: boolean;
  is_primary_key: boolean;
}

export interface ResultColumn {
  name: string;
  type: string;
}

export interface QueryResult {
  warnings?: string[];
  columns: ResultColumn[];
  rows: unknown[][];
  truncated: boolean;
  elapsed_ms: number;
  row_count: number;
}

/** Desktop'a özgü kaynak işlemleri (web'de gateway üzerinden ayrı bir arayüz olacak). */
export interface SourceClient {
  listConnectorTypes(): Promise<ConnectorType[]>;
  listConnections(): Promise<Connection[]>;
  connect(input: ConnectionInput): Promise<ConnectResult>;
  removeConnection(id: string): Promise<void>;
  databases(connectionId: string): Promise<string[]>;
  objects(connectionId: string, database: string): Promise<DbObject[]>;
  columns(connectionId: string, database: string, schema: string, table: string, headerRow?: number): Promise<ColumnInfo[]>;
  preview(connectionId: string, database: string, schema: string, table: string, limit?: number, headerRow?: number): Promise<QueryResult>;
  runSql(connectionId: string, database: string | null, sql: string, limit?: number): Promise<QueryResult>;
}

export interface HttpConfig {
  baseUrl: string;
  headers: Record<string, string>;
  /** Ağ hatasında (sunucu kapalı, bağlantı yok) gösterilecek açıklama */
  unreachableMessage?: string;
}

export class HttpClient {
  constructor(private readonly config: HttpConfig) {}

  async request<T>(method: string, path: string, body?: unknown, params?: Record<string, string | string[]>, signal?: AbortSignal): Promise<T> {
    const url = new URL(path, this.config.baseUrl);
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        if (Array.isArray(v)) v.forEach((x) => url.searchParams.append(k, x));
        else url.searchParams.set(k, v);
      }
    }
    let res: Response;
    try {
      res = await fetch(url, {
        method,
        signal, headers: { ...this.config.headers, ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
    } catch (e) {
      if (signal?.aborted) throw e;
      throw new FloemApiError(0, "service_unreachable", this.config.unreachableMessage ?? "Sunucuya ulaşılamadı", String(e));
    }
    const text = await res.text();
    const data = text ? JSON.parse(text) : null;
    if (!res.ok) {
      const err: ApiErrorBody | undefined = data?.error;
      if (err) throw new FloemApiError(res.status, err.code, err.message, err.detail);
      const detail = typeof data?.detail === "string" ? data.detail : JSON.stringify(data?.detail ?? data);
      throw new FloemApiError(res.status, `http_${res.status}`, res.status === 401 ? "Oturum geçersiz" : "İstek başarısız", detail);
    }
    return data as T;
  }
}

const DESKTOP_UNREACHABLE =
  "Floem BI arka plan servisine ulaşılamadı. Floem BI'ı kapatıp yeniden açın; sorun sürerse 'npm run desktop' terminalini kontrol edin.";

/** Desktop yerel servisine bağlanan implementasyon. */
export class DesktopSourceClient implements SourceClient {
  private http: HttpClient;
  private catalog?: Promise<ConnectorType[]>;

  constructor(baseUrl: string, token: string) {
    this.http = new HttpClient({ baseUrl, headers: { "X-Floem-Token": token }, unreachableMessage: DESKTOP_UNREACHABLE });
  }

  listConnectorTypes() {
    this.catalog ??= this.http.request<ConnectorType[]>("GET", "/connector-types").catch(error => {
      this.catalog = undefined;
      throw error;
    });
    return this.catalog;
  }
  listConnections() {
    return this.http.request<Connection[]>("GET", "/connections");
  }
  connect(input: ConnectionInput) {
    return this.http.request<ConnectResult>("POST", "/connections", input);
  }
  async removeConnection(id: string) {
    await this.http.request("DELETE", `/connections/${encodeURIComponent(id)}`);
  }
  databases(id: string) {
    return this.http.request<string[]>("GET", `/connections/${encodeURIComponent(id)}/databases`);
  }
  objects(id: string, database: string) {
    return this.http.request<DbObject[]>("GET", `/connections/${encodeURIComponent(id)}/objects`, undefined, { database });
  }
  columns(id: string, database: string, schema: string, table: string, headerRow?: number) {
    return this.http.request<ColumnInfo[]>("GET", `/connections/${encodeURIComponent(id)}/columns`, undefined, {
      database, schema, table, ...(headerRow !== undefined && { header_row: String(headerRow) }),
    });
  }
  preview(id: string, database: string, schema: string, table: string, limit = 200, headerRow?: number) {
    return this.http.request<QueryResult>("GET", `/connections/${encodeURIComponent(id)}/preview`, undefined, {
      database, schema, table, limit: String(limit), ...(headerRow !== undefined && { header_row: String(headerRow) }),
    });
  }
  runSql(id: string, database: string | null, sql: string, limit = 1000) {
    return this.http.request<QueryResult>("POST", `/connections/${encodeURIComponent(id)}/sql`, { database, sql, limit });
  }
}

// ------------------------------------------------------------------ semantik model
export type ColumnType = "int32" | "int64" | "decimal" | "double" | "string" | "date" | "datetime" | "bool";
export type Summarize = "sum" | "avg" | "min" | "max" | "count" | "none";

export interface ModelColumn {
  ad: string;
  kaynak?: string;
  ifade?: string;
  tip: ColumnType;
  gizli: boolean;
  anahtar: boolean;
  ozet?: Summarize;
  bicim?: string;
  siralama_sutunu?: string;
  veri_kategorisi?: string;
}

export interface ModelMeasure {
  ad: string;
  ifade: string;
  bicim?: string;
  klasor?: string;
  aciklama?: string;
}

export interface TableQuery {
  baslik_satiri?: number;
  kaynak: string;
  veritabani?: string;
  sema?: string;
  tablo?: string;
  sql?: string;
  /** Power Query "Uygulanan adımlar" karşılığı */
  adimlar?: TransformStep[];
}

// ---- Tablo görünümü (Power BI "Veri görünümü")
export interface DataViewColumn {
  name: string;
  type: ColumnType;
  calculated: boolean;
  hidden: boolean;
  /** Gösterilemeyen hesaplanmış sütunun nedeni */
  warning: string | null;
}
export interface DataViewRows {
  columns: DataViewColumn[];
  rows: unknown[][];
  offset: number;
  total: number;
}
export interface DataViewRequest {
  offset?: number;
  limit?: number;
  sort?: { column: string; desc: boolean } | null;
  filters?: { column: string; values: unknown[] }[];
}

// ---- Veri dönüştürme (Power Query) adımları; floem_bi.transform.steps ile aynı şema
export type StepType = "int64" | "decimal" | "double" | "string" | "date" | "datetime" | "bool";
export type FilterOp =
  | "esit" | "esit_degil" | "buyuk" | "buyuk_esit" | "kucuk" | "kucuk_esit" | "icinde" | "icinde_degil"
  | "icerir" | "icermez" | "ile_baslar" | "ile_biter" | "bos" | "bos_degil" | "arasinda";
export type Scalar = string | number | boolean | null;
export type AggOp = "toplam" | "ortalama" | "en_kucuk" | "en_buyuk" | "say" | "farkli_say";

export interface ArrowField { name: string; type: string }
export interface PythonStep {
  tur: "python_donusumu"; surum: 1; code: string; sha256: string;
  runtime: { image: string; python: string; pyarrow: string };
  input_schema: ArrowField[]; output_schema: ArrowField[];
}
export type TransformStep =
  | PythonStep
  | { tur: "sql_donusumu"; surum?: 1; sql: string }
  | { tur: "yeniden_adlandir"; sutun: string; yeni_ad: string }
  | { tur: "sutun_kaldir"; sutunlar: string[] }
  | { tur: "sutun_sec"; sutunlar: string[] }
  | { tur: "tip_degistir"; sutun: string; tip: StepType }
  | { tur: "satir_filtrele"; sutun: string; islem: FilterOp; degerler: Scalar[] }
  | { tur: "deger_degistir"; sutun: string; bul: Scalar; yerine: Scalar }
  | { tur: "metin"; sutun: string; islem: "kirp" | "buyuk" | "kucuk" }
  | { tur: "sutun_bol"; sutun: string; ayirici: string; adet: number }
  | { tur: "sutun_birlestir"; sutunlar: string[]; ayirici: string; yeni_ad: string }
  | { tur: "ozel_sutun"; ad: string; ifade: string }
  | { tur: "yinelenenleri_kaldir"; sutunlar: string[] }
  | { tur: "grupla"; gruplar: string[]; toplamalar: { sutun: string | null; islem: AggOp; ad: string }[] }
  | { tur: "ters_ozet"; sutunlar: string[]; nitelik_adi: string; deger_adi: string }
  | {
      tur: "sorgu_birlestir"; tablo: string; sol: string[]; sag: string[]; birlesim: "sol" | "ic";
      sutunlar: string[]; onek: string;
    }
  | { tur: "sorgu_ekle"; tablolar: string[] };

export interface TransformPreview {
  columns: ResultColumn[];
  rows: unknown[][];
  truncated: boolean;
  /** önizlemede uygulanan adım sayısı (hata varsa hatalı adımın sırası) */
  applied: number;
  error: { step: number; message: string; detail: string } | null;
}

export interface ModelTable {
  ad: string;
  kaynak: { katman: string; tablo: string };
  sorgu?: TableQuery;
  mod: "import" | "directquery" | "dual";
  gizli: boolean;
  aciklama?: string;
  sutunlar: ModelColumn[];
  olculer: ModelMeasure[];
  hiyerarsiler: { ad: string; seviyeler: string[] }[];
  tarih_tablosu?: { anahtar_sutun: string };
}

export interface Relationship {
  kimden: string; // çok tarafı: Tablo[Sütun]
  kime: string; // bir tarafı
  kardinalite: "*:1" | "1:1";
  filtre_yonu: "tek" | "cift";
  aktif: boolean;
  referans_butunlugu: boolean;
}

export interface DataSource {
  id: string;
  tur: ConnectionKind;
  sunucu: string;
  veritabani?: string;
  kimlik: AuthKind;
  kullanici?: string;
  ayarlar?: ConnectionSettings;
}

/** Satır düzeyi güvenlik (RLS) rolü: tablo başına FDX filtresi (Power BI "Rolleri yönet") */
export interface ModelRole {
  ad: string;
  tablo_izinleri?: { tablo: string; filtre: string }[];
}

/** Desktop "Farklı görüntüle": raporu bu rollerin (ve isteğe bağlı kullanıcı adının) gözünden sorgula */
export interface ViewAs {
  roles: string[];
  upn?: string;
}

export interface ModelDefinition {
  model: { ad: string; surum: number; kultur: string };
  veri_kaynaklari: DataSource[];
  tablolar: ModelTable[];
  iliskiler: Relationship[];
  roller?: ModelRole[];
}

export interface DiagramPosition {
  x: number;
  y: number;
  collapsed?: boolean;
}

// ------------------------------------------------------------------ rapor
export type VisualType =
  | "table"
  | "card" | "multicard" | "kpi"
  | "column" | "bar" | "stackedcolumn" | "stackedbar" | "line" | "area" | "combo" | "funnel"
  | "pie" | "donut"
  | "matrix" | "treegrid"
  | "scatter" | "treemap" | "heatmap" | "waterfall" | "gauge" | "progress"
  | "slicer"
  | "text" | "shape" | "image" | "button" | "ticker" | "container" | "icon" | "repeater" | "lineage" | "tolerance" | "signal" | "scenario";
export type Agg = "sum" | "avg" | "min" | "max" | "count" | "distinctcount";

export interface FieldRef {
  table: string;
  column: string;
  granularity?: "month";
}

export type DataScalar = string | number | boolean | null;
export type BindingTarget = "text" | "value" | "backgroundColor" | "color" | "icon" | "visible";
export type BindingSource = { kind: "value"; value: ValueRef; field?: never } | { kind: "field"; field: FieldRef; value?: never }
  | { kind: "row"; field?: FieldRef; value?: ValueRef };
export interface DataBinding {
  source: BindingSource;
  template?: string;
  fallback?: DataScalar;
  rules?: { op: "eq" | "ne" | "gt" | "ge" | "lt" | "le" | "blank" | "notBlank"; value?: DataScalar; output: DataScalar }[];
}
export type DesignState = "normal" | "hover" | "selected" | "loading" | "empty" | "error";
export interface StateAppearance { text?: string; color?: string; backgroundColor?: string; borderColor?: string; opacity?: number; icon?: ActionIcon }
export interface RepeaterDefinition {
  definitionId: string; version: number; bindings: Record<string, ComponentBinding>;
  itemHeight: number; actionSourceIndex?: number;
}

/** Değer alanı: modeldeki ölçü ya da sütunun örtük toplaması */
export type ValueRef = { measure: string } | { table: string; column: string; agg: Agg };

export interface FilterRef extends FieldRef {
  op?: "in" | "not_in" | "eq" | "ne" | "lt" | "le" | "gt" | "ge" | "between";
  values: (string | number | boolean | null)[];
}

export interface Visual {
  bindings?: Partial<Record<BindingTarget, DataBinding>>;
  states?: Partial<Record<DesignState, StateAppearance>>;
  repeater?: RepeaterDefinition;
  id: string;
  type: VisualType;
  x: number;
  y: number;
  w: number;
  h: number;
  title?: string;
  /** Konum, üst kapsayıcının sol üst köşesine göredir; yoksa sayfaya göredir. */
  parentId?: string | null;
  container?: ContainerLayout;
  layoutItem?: LayoutItem;
  component?: ComponentInstance;
  group: FieldRef[];
  /** Grafik: Gösterge (seriyi böler) */
  legend?: FieldRef[];
  values: ValueRef[];
  /** KPI: Hedef */
  target?: ValueRef[];
  filters: FilterRef[];
  format: VisualFormat;
  /** Etkileşim durumu: dilimleyici seçimi, tablo sıralaması */
  state?: VisualState;
}

export interface LayoutItem {
  grow?: number;
  minWidth?: number;
  maxWidth?: number;
  minHeight?: number;
  maxHeight?: number;
}

export interface ContainerLayout {
  kind?: "group" | "frame";
  mode?: "free" | "horizontal" | "vertical" | "grid";
  gap?: number;
  padding?: number;
  columns?: number;
  align?: "start" | "center" | "end" | "stretch";
  justify?: "start" | "center" | "end" | "space-between";
  wrap?: boolean;
  autoHeight?: boolean;
  overflow?: "visible" | "clip";
}

export interface VisualFormat {
  paragraphs?: { align?: "left" | "center" | "right"; runs: { text: string; color?: string; fontFamily?: string; fontSize?: number; bold?: boolean; italic?: boolean; underline?: boolean }[] }[];
  cardLabelAbove?: boolean;
  cardLabelBold?: boolean;
  cardLabelColor?: string;
  cardLabelSize?: number;
  cardLabelFamily?: string;
  cardValueBold?: boolean;
  cardValueVisible?: boolean;
  cardAlignment?: "left" | "center" | "right";
  cardColumns?: number;
  cardDisplayUnits?: number;
  cardPrecision?: number;
  cardBlankText?: string;
  color?: string;
  /** Metin davranışı; kaydırma yalnız kullanıcı seçerse açılır. */
  textOverflow?: "wrap" | "ellipsis" | "scroll" | "grow";
  lineHeight?: number;
  fontFamily?: string;
  fontSize?: number;
  showTotals?: boolean;
  /** Matris varsayılanı ayrı sütunlar, ağaç tablo varsayılanı girintili tek sütundur. */
  matrixRowLayout?: "columns" | "compact";
  matrixInitialDepth?: number;
  /** Tablo araçları: belirtilmemiş seçenekler eski raporlarda açık kalır. */
  gridSorting?: boolean;
  gridPinFirstColumn?: boolean;
  gridPagination?: boolean;
  gridFilters?: boolean;
  gridSearch?: boolean;
  gridColumnChooser?: boolean;
  /** Okunabilir en küçük genişliği koruyarak sütunları nesneye dağıtır; başlıklar sarılır. */
  gridFitColumns?: boolean;
  gridDataMode?: "loaded" | "server";
  gridPageSize?: number;
  gridExport?: boolean;
  gridExportPdf?: boolean;
  gridExportExcel?: boolean;
  gridExportCsv?: boolean;
  gridContextMenu?: boolean;
  /** Ortak nesne ayarları; eski grid seçenekleri geriye uyumluluk için okunur. */
  contextMenu?: boolean;
  exportData?: boolean;
  exportPdf?: boolean;
  exportExcel?: boolean;
  exportCsv?: boolean;
  gridRowCount?: boolean;
  showTitle?: boolean;
  backgroundColor?: string;
  borderColor?: string;
  borderWidth?: number;
  radius?: number;
  shadow?: boolean;
  padding?: number;
  titleColor?: string;
  titleSize?: number;
  animation?: "none" | "fade" | "rise" | "pulse" | "count";
  animationDuration?: number;
  shapeStyle?: "rectangle" | "pill" | "line";
  imageData?: string;
  imageFit?: "contain" | "cover";
  altText?: string;
  /** Düğme/nesne tıklama olayı. Yalnızca tanımlı işlevler çalıştırılır. */
  action?: VisualAction;
  /** Tablo ve matris satırlarının sağındaki ikonlu eylem. */
  rowAction?: { label: string; icon: ActionIcon; iconData?: string; sourceIndex: number; action: VisualAction };
  buttonStyle?: "solid" | "outline" | "ghost";
  buttonColor?: string;
  buttonTextColor?: string;
  buttonIcon?: ActionIcon;
  buttonIconData?: string;
  buttonIconPosition?: "left" | "top";
  buttonIconSize?: number;
  buttonInvisible?: boolean;
  /** Başka bir düğmenin göstereceği nesne başlangıçta saklanır. */
  initiallyHidden?: boolean;
  /** Kaynakta gizli katmanı, Katmanlar listesinden seçilene kadar tasarımda da sakla. */
  hideInDesign?: boolean;
  /** Serbest tasarım: yarı saydamlık ve düzenleme kilidi. */
  opacity?: number;
  locked?: boolean;
  /** PBIP gibi boş verili taslaklarda örnek görünüm göster. */
  templatePreview?: boolean;
  dataLabels?: boolean;
  categoryLimit?: number;
  categoryOrder?: "axis" | "value";
  comboSecondaryAxis?: boolean;
  legend?: "top" | "bottom" | "right" | "none";
  xAxisTitle?: boolean;
  yAxisTitle?: boolean;
  colors?: string[];
  /** Dilimleyici görünümü */
  slicerStyle?: "list" | "dropdown" | "range";
  /** Satır renklendirme, yazı boyutu vb. */
  [k: string]: unknown;
}

export type ActionIcon = "none" | "arrow" | "back" | "refresh" | "eye" | "link" | "play" | "file" | "menu" | "check" | "warning" | "trendUp" | "trendDown" | "clock" | "user" | "box";

export interface VisualAction {
  type: "none" | "page" | "next" | "previous" | "back" | "reset" | "toggle" | "url" | "function" | "menu";
  /** Kaynak sayfanın firma/dönem/seçim filtrelerini detay sayfasına taşır. */
  keepContext?: boolean;
  visibility?: Record<string, boolean>;
  pageId?: string;
  visualId?: string;
  url?: string;
  functionName?: "refresh" | "clearSelection" | "filterByValue" | "measure";
  /** Modelde kayıtlı FDX ölçüsü. */
  measure?: string;
  items?: { id: string; label: string; icon?: ActionIcon; action: VisualAction }[];
}

export interface VisualState {
  /** Dilimleyici: seçili değerler (liste/açılır) ya da [başlangıç, bitiş] (aralık) */
  selected?: (string | number | boolean | null)[];
  range?: [string | number | null, string | number | null];
  /** Tablo: sıralama (sonuç sütun sırası) */
  sort?: { index: number; desc: boolean };
  /** Drill-down: hangi eksen düzeyinde, hangi üst değerlerin içindeyiz */
  drill?: { level: number; path: (string | number | boolean | null)[] };
  /** Matris: açık satır düğümleri (yol anahtarları) */
  expanded?: string[];
  [k: string]: unknown;
}

export interface ReportPage {
  id: string;
  name: string;
  width: number;
  height: number;
  backgroundColor?: string;
  displayOption?: "FitToPage" | "FitToWidth" | "ActualSize";
  backgroundImageData?: string;
  backgroundImageFit?: "contain" | "cover";
  backgroundTransparency?: number;
  outspaceColor?: string;
  outspaceTransparency?: number;
  /** Aynı nesneler için ekran genişliğine göre seçilen yerleşimler. */
  layouts?: PageLayoutVariant[];
  rootLayout?: ContainerLayout;
  visuals: Visual[];
  /** Detaya git (drill-through) alanları: başka sayfadan bu alanın değeriyle filtrelenerek açılır */
  drillthrough?: FieldRef[];
}

export interface LayoutVisualOverride {
  x?: number; y?: number; w?: number; h?: number;
  container?: ContainerLayout;
  layoutItem?: LayoutItem;
  format?: Pick<VisualFormat, "fontSize" | "titleSize" | "padding" | "textOverflow" | "gridFitColumns" | "legend">;
}
export interface PageLayoutVariant {
  id: string;
  name: string;
  maxWidth: number;
  width: number;
  height: number;
  displayOption?: "FitToPage" | "FitToWidth" | "ActualSize";
  rootLayout?: ContainerLayout;
  order?: string[];
  overrides: Record<string, LayoutVisualOverride>;
}

export interface ThemeSnapshot {
  id: string;
  version: 1;
  mode: "light" | "dark";
  colors: Record<string, string>;
  series: string[];
  density: "compact" | "comfortable";
  reducedMotion: boolean;
}

export interface ImportFinding { code: string; severity: "info" | "warning" | "error"; message: string; detail: string }
export interface ImportVisualAudit {
  sourceId: string; sourceType: string; targetIds: string[]; targetType: string;
  status: "mapped" | "partial" | "unsupported" | "skipped";
  fields: { role: string; table: string; name: string; kind: string; status: string }[];
  issues: ImportFinding[];
}
export interface ImportAudit {
  version: 1; source: string; scope: "layout_only" | "model_only" | "model_and_data"; summary: Record<string, number>;
  sourceFormat?: "pbip" | "pbix";
  data?: { rows: number; tables: Record<string, number>; status: "loaded" | "unavailable" | "partial" | "synthetic" };
  model?: { tables: number; measures: number; relationships: number; roles: number; unsupportedMeasures: number };
  issues: ImportFinding[];
  pages: { id: string; name: string; issues: ImportFinding[]; visuals: ImportVisualAudit[] }[];
}
export interface ReportDefinition {
  paginated?: PagedLibrary | null;
  scenarios?: ScenarioDefinition[];
  analytics?: AnalyticsConfig | null;
  version: number;
  theme?: ThemeSnapshot | null;
  importAudit?: ImportAudit | null;
  components?: ComponentDefinition[];
  pages: ReportPage[];
}

export type ComponentBinding = { table?: string; column?: string; measure?: string; agg?: Agg; pageId?: string; visualId?: string };
export interface ComponentSlot {
  id: string; label: string; kind: "field" | "value" | "measure" | "page" | "visual";
  sites: { visualId: string; path: string[] }[];
  defaultBinding?: ComponentBinding;
}
export interface ComponentDefinition {
  id: string; name: string; description: string; version: number; rootId: string;
  visuals: Visual[]; slots: ComponentSlot[];
}
export interface ComponentInstance {
  definitionId: string; version: number; nodeMap: Record<string, string>; bindings: Record<string, ComponentBinding>;
}
export interface ComponentLibrary { version: 1; revision: number; components: ComponentDefinition[] }
export interface ComponentLibraryStore {
  load(): Promise<ComponentLibrary>;
  save(components: ComponentDefinition[], revision: number): Promise<ComponentLibrary>;
}

export interface VisualQuery {
  scenario?: ScenarioQuery;
  analytics?: { metricId: string; evidence?: MetricEvidence; snapshot?: string };
  group: FieldRef[];
  values: ValueRef[];
  filters?: FilterRef[];
  order_by?: { index: number; desc?: boolean }[];
  limit?: number;
  totals?: boolean;
  page?: GridPageRequest;
}

export interface GridColumnFilter {
  index: number; kind: "text" | "number";
  op: "contains" | "notContains" | "equals" | "notEqual" | "startsWith" | "endsWith" | "blank" | "notBlank" | "lessThan" | "lessThanOrEqual" | "greaterThan" | "greaterThanOrEqual" | "inRange";
  value?: string | number | null; value2?: number | null;
}
export interface GridPageRequest { offset: number; size: number; search?: string; column_filters?: GridColumnFilter[]; revision?: string; snapshot?: string }
export interface GridPageResult { offset: number; size: number; totalRows: number; hasMore: boolean; revision: string; snapshot: string; totalScope: "report_filters" }

export interface VisualResultColumn {
  name: string;
  kind: "group" | "value";
  type: ColumnType;
  format?: string | null;
  ref?: string;
}

export interface VisualResult {
  scenario?: ScenarioReceipt;
  analytics?: MetricReceipt;
  columns: VisualResultColumn[];
  rows: (string | number | boolean | null)[][];
  truncated: boolean;
  total: (number | null)[] | null;
  page?: GridPageResult;
}

export interface DocumentState {
  paginated?: PagedLibrary;
  documentTemplates?: PrintTemplate[];
  id: string;
  name: string;
  path: string | null;
  dirty: boolean;
  revision: number;
  model: ModelDefinition;
  diagram: { version?: number; tables: Record<string, DiagramPosition> };
  report: ReportDefinition;
  stats: Record<string, { rows: number | null }>;
  warnings: string[];
  /** Açılışta komut satırından verilen dosya açılamadıysa (bir kez gelir) */
  startup_error?: ApiErrorBody;
}

/** Model düzenleme işlemleri (servisteki document/ops.py ile birebir). */
export type ModelOp =
  | { op: "rename_table"; table: string; new_name: string }
  | { op: "update_table"; table: string; gizli?: boolean; aciklama?: string | null }
  | { op: "delete_table"; table: string }
  | { op: "rename_column"; table: string; column: string; new_name: string }
  | {
      op: "update_column";
      table: string;
      column: string;
      gizli?: boolean;
      tip?: ColumnType;
      bicim?: string | null;
      ozet?: Summarize | null;
      siralama_sutunu?: string | null;
      veri_kategorisi?: string | null;
    }
  | ({ op: "add_relationship"; kimden: string; kime: string } & Partial<Omit<Relationship, "kimden" | "kime">>)
  | ({
      op: "update_relationship";
      kimden: string;
      kime: string;
      yeni_kimden?: string;
      yeni_kime?: string;
    } & Partial<Omit<Relationship, "kimden" | "kime">>)
  | { op: "delete_relationship"; kimden: string; kime: string }
  | { op: "mark_date_table"; table: string; column: string | null }
  | { op: "add_measure"; table: string; name: string; expression: string; bicim?: string | null; klasor?: string | null; aciklama?: string | null }
  | {
      op: "update_measure";
      name: string;
      new_name?: string;
      expression?: string;
      table?: string;
      bicim?: string | null;
      klasor?: string | null;
      aciklama?: string | null;
    }
  | { op: "delete_measure"; name: string }
  | { op: "create_date_table"; name?: string; start?: string | null; end?: string | null; relate?: string[] }
  | { op: "set_role"; name: string; new_name?: string; filters: { table: string; filtre: string }[] }
  | { op: "delete_role"; name: string };

export interface PythonCapability {available:boolean; reason:string; operations?:{pc:string[]; batch:string[]}}
export interface ExpressionCheck { ok: boolean; errors: DaxDiagnostic[]; value?: unknown }
export interface DaxDiagnostic {
  message: string;
  start: number | null;
  end: number | null;
}

export interface ColumnProfile {
  rows: number;
  distinct: number;
  nulls: number;
  unique: boolean;
}

export interface RelationshipProfile {
  from: ColumnProfile;
  to: ColumnProfile;
  matched: number | null;
  suggested: "*:1" | "1:1" | "1:*" | "*:*";
}

// ------------------------------------------------------------------ işler
export type ImportItem =
  | { database?: string; schema: string; procedure: string; arguments: Scalar[]; name?: string }
  | { database?: string; schema: string; table: string; name?: string; header_row?: number }
  | { database?: string; sql: string; name?: string };

export interface JobTable {
  name: string;
  label: string;
  status: "pending" | "running" | "done" | "failed" | "cancelled";
  rows: number;
  error: ApiErrorBody | null;
}

export interface Job {
  id: string;
  kind: "import" | "refresh";
  status: "running" | "succeeded" | "failed" | "cancelled";
  elapsed_ms: number;
  tables: JobTable[];
  error: ApiErrorBody | null;
  result: {
    tables?: string[];
    relationships?: { kimden: string; kime: string; aktif: boolean; neden: string }[];
    warnings?: string[];
  };
}

export interface DocumentDiskState {
  id: string;
  path: string | null;
  dirty: boolean;
  /** Dosya açılıştan ya da son kayıttan sonra başka bir uygulamada değişti */
  changed: boolean;
  /** Diskteki sürümün damgası; dosya yoksa null */
  stamp: string | null;
}

/** Açık belge (rapor) işlemleri. Web'de düzenleme geldiğinde sunucu da bu arayüzü sağlayacak. */
export interface DocumentClient {
  getDocument(): Promise<DocumentState>;
  newDocument(): Promise<DocumentState>;
  openDocument(path: string): Promise<DocumentState>;
  /** overwrite: kullanıcının üzerine yazmayı onayladığı dış sürümün damgası (documentDisk().stamp) */
  saveDocument(path?: string, overwrite?: string): Promise<DocumentState>;
  /** Açık dosya diskte başka bir uygulamada (ör. Floem MCP) değişti mi */
  documentDisk(): Promise<DocumentDiskState>;
  applyOps(ops: ModelOp[]): Promise<DocumentState>;
  /** auto=true: otomatik yerleşim, belgeyi "değişti" saymaz */
  setDiagram(tables: Record<string, DiagramPosition>, auto?: boolean): Promise<{ ok: boolean; dirty: boolean }>;
  tablePreview(table: string, limit?: number): Promise<QueryResult>;
  setReport(report: ReportDefinition): Promise<{ ok: boolean; dirty: boolean }>;
  query(q: VisualQuery, viewAs?: ViewAs | null): Promise<VisualResult>;
  detectRelationships(documentId: string, tables: string[]): Promise<{ added: number; warnings: string[] }>;
  relationshipProfile(kimden: string, kime: string): Promise<RelationshipProfile>;
  validateDax(expression: string, rowTable?: string, preview?: boolean): Promise<ExpressionCheck>;
  /** Floem.ai: bu bilgisayardaki yerel model */
  aiStatus(): Promise<AiStatus>;
  aiWarm(): Promise<AiStatus>;
  aiPlan(input: AiPlanInput, signal?: AbortSignal): Promise<AiPlanResult>;
  aiMeasure(input: AiMeasureInput, signal?: AbortSignal): Promise<AiMeasureResult>;
  transformPreview(table: string, steps: TransformStep[], upto?: number | null, limit?: number, operationId?: string): Promise<TransformPreview>;
  pythonCapability(): Promise<PythonCapability>;
  pythonDraft(table: string, steps: TransformStep[], code: string, output: ArrowField[] | null, id: string): Promise<PythonStep>;
  cancelTransform(operationId: string): Promise<{ cancelled: boolean }>;
  applyStepBatch(id: string, changes: { table: string; adimlar: TransformStep[] }[], operationId?: string): Promise<{ warnings: string[]; document: DocumentState }>;
  tableRows(table: string, req: DataViewRequest): Promise<DataViewRows>;
  columnValues(table: string, column: string): Promise<{ values: unknown[]; truncated: boolean }>;
  applySteps(table: string, steps: TransformStep[]): Promise<{ warnings: string[]; document: DocumentState }>;
  startImport(connectionId: string, database: string | null, items: ImportItem[]): Promise<Job>;
  startRefresh(tables?: string[]): Promise<Job>;
  job(id: string): Promise<Job>;
  cancelJob(id: string): Promise<Job>;
}

export interface PublishSession {
  server_url: string;
  email: string;
  logged_in: boolean;
  user: WebUser | null;
}

export interface PublishResult {
  dataset_id: number;
  report_id: number;
  name: string;
  version: number;
  report_version: number;
  replaced: boolean;
  url: string;
  gateway_sync: { status: "ready" | "partial" | "pending" | "not_needed"; gateway_name: string | null;
    synced: number; total: number; message: string };
}

/** Desktop yayınında çalışma alanının uygulaması; suggested, açık rapordaki Floem.ai uygulamasının adıdır. */
export interface PublishAppView {
  app: { id: number; name: string; description: string | null; color: string; version: number; outdated: boolean } | null;
  items: { report_id: number; title: string; section: string | null; report_version: number; current_version: number | null }[];
  url: string | null;
  suggested?: { name: string; description: string; sections: number } | null;
}

/** Hazır analiz paketi (ör. SAP Business One): kurulumda model, veri kümeleri ve rapor sayfaları oluşur. */
export interface PackageModule {
  id: string;
  ad: string;
  aciklama: string;
  zorunlu: boolean;
  tablolar: string[];
  sayfalar: string[];
}

export interface AnalyticsPackage {
  id: string;
  ad: string;
  surum: string;
  aciklama: string;
  kaynakTuru: string;
  belgeAdi: string;
  moduller: PackageModule[];
}

export interface PackageCheck {
  ok: boolean;
  modules: { id: string; ad: string; zorunlu: boolean; ok: boolean; tables: number;
    errors: { table: string; error: string }[] }[];
}

export interface PackageInstall {
  document: DocumentState;
  job: Job;
  check: PackageCheck;
  installed: string[];
  skipped: string[];
}

/** Desktop yerel servisinin tamamı: kaynak + belge işlemleri. */
export class DesktopClient extends DesktopSourceClient implements DocumentClient {
  private doc: HttpClient;

  constructor(baseUrl: string, token: string) {
    super(baseUrl, token);
    this.doc = new HttpClient({ baseUrl, headers: { "X-Floem-Token": token }, unreachableMessage: DESKTOP_UNREACHABLE });
  }

  loadComponents() { return this.doc.request<ComponentLibrary>("GET", "/library/components"); }
  saveComponents(components: ComponentDefinition[], revision: number) {
    return this.doc.request<ComponentLibrary>("PUT", "/library/components", { components, revision });
  }

  getDocument() {
    return this.doc.request<DocumentState>("GET", "/document");
  }
  setPagedLibrary(id: string, library: PagedLibrary) {
    return this.doc.request<{ok: boolean}>("PUT", `/document/${encodeURIComponent(id)}/paginated`, library);
  }
  pagedRunner(id: string) { return pagedRunner(this.doc, `/document/${encodeURIComponent(id)}/paginated/run`); }
  printChoices(id: string, kind: FormKind, search: string) {
    return this.doc.request<PrintChoices>("GET", `/document/${encodeURIComponent(id)}/print-data/${kind}`, undefined, { search });
  }
  printRecord(id: string, kind: FormKind, record: string) {
    return this.doc.request<PrintRecord>("GET", `/document/${encodeURIComponent(id)}/print-data/${kind}`, undefined, { record });
  }
  setPrintTemplate(id: string, template: PrintTemplate) {
    return this.doc.request<{ ok: boolean }>("PUT", `/document/${encodeURIComponent(id)}/print-template`, template);
  }
  newDocument() {
    return this.doc.request<DocumentState>("POST", "/document/new", {});
  }
  openDocument(path: string) {
    return this.doc.request<DocumentState>("POST", "/document/open", { path });
  }
  saveDocument(path?: string, overwrite?: string) {
    return this.doc.request<DocumentState>("POST", "/document/save", { path: path ?? null, overwrite: overwrite ?? null });
  }
  documentDisk() {
    return this.doc.request<DocumentDiskState>("GET", "/document/disk");
  }
  applyOps(ops: ModelOp[]) {
    return this.doc.request<DocumentState>("POST", "/document/ops", { ops });
  }
  setDiagram(tables: Record<string, DiagramPosition>, auto = false) {
    return this.doc.request<{ ok: boolean; dirty: boolean }>("PUT", "/document/diagram", { tables, auto });
  }
  tablePreview(table: string, limit = 100) {
    return this.doc.request<QueryResult>("GET", `/document/tables/${encodeURIComponent(table)}/preview`, undefined, {
      limit: String(limit),
    });
  }
  setReport(report: ReportDefinition) {
    return this.doc.request<{ ok: boolean; dirty: boolean }>("PUT", "/document/report", report);
  }
  query(q: VisualQuery, viewAs?: ViewAs | null) {
    const params: Record<string, string | string[]> | undefined = viewAs?.roles.length
      ? { view_as: viewAs.roles, ...(viewAs.upn ? { upn: viewAs.upn } : {}) }
      : undefined;
    return this.doc.request<VisualResult>("POST", "/document/query", q, params);
  }
  validateDax(expression: string, rowTable?: string, preview = false) {
    return this.doc.request<ExpressionCheck>("POST", "/document/dax/validate", {expression, row_table:rowTable, preview});
  }
  aiStatus() {
    return this.doc.request<AiStatus>("GET", "/ai/status");
  }
  aiWarm() {
    return this.doc.request<AiStatus>("POST", "/ai/warm", {});
  }
  aiPlan(input: AiPlanInput, signal?: AbortSignal) {
    return this.doc.request<AiPlanResult>("POST", "/ai/plan", input, undefined, signal);
  }
  aiMeasure(input: AiMeasureInput, signal?: AbortSignal) {
    return this.doc.request<AiMeasureResult>("POST", "/ai/measure", input, undefined, signal);
  }
  tableRows(table: string, req: DataViewRequest) {
    return this.doc.request<DataViewRows>("POST", `/document/tables/${encodeURIComponent(table)}/rows`, req);
  }
  columnValues(table: string, column: string) {
    return this.doc.request<{ values: unknown[]; truncated: boolean }>(
      "GET", `/document/tables/${encodeURIComponent(table)}/values`, undefined, { column },
    );
  }
  transformPreview(table: string, steps: TransformStep[], upto: number | null = null, limit = 1000, operation_id?: string) {
    return this.doc.request<TransformPreview>("POST", "/document/transform/preview", { table, adimlar: steps, upto, limit, operation_id });
  }
  pythonCapability() {
    return this.doc.request<PythonCapability>("GET", "/document/transform/python");
  }
  pythonDraft(table: string, steps: TransformStep[], code: string, output: ArrowField[] | null, operation_id: string) {
    return this.doc.request<PythonStep>("POST", "/document/transform/python/draft", {table, adimlar: steps, code, output_schema: output, operation_id});
  }
  cancelTransform(operation: string) {
    return this.doc.request<{ cancelled: boolean }>("DELETE", `/document/transform/operations/${operation}`);
  }
  applySteps(table: string, steps: TransformStep[]) {
    return this.doc.request<{ warnings: string[]; document: DocumentState }>("POST", "/document/transform/apply", {
      table, adimlar: steps,
    });
  }
  applyStepBatch(id: string, changes: { table: string; adimlar: TransformStep[] }[], operation_id?: string) {
    return this.doc.request<{ warnings: string[]; document: DocumentState }>("POST",
      `/document/${encodeURIComponent(id)}/transform/apply-batch`, { changes, operation_id });
  }
  detectRelationships(documentId: string, tables: string[]) {
    return this.doc.request<{ added: number; warnings: string[] }>("POST", `/document/${documentId}/relationships/detect`, { tables });
  }
  relationshipProfile(kimden: string, kime: string) {
    return this.doc.request<RelationshipProfile>("POST", "/document/relationship-profile", { kimden, kime });
  }
  startImport(connectionId: string, database: string | null, items: ImportItem[]) {
    return this.doc.request<Job>("POST", "/document/import", { connection_id: connectionId, database, items, detect_on_import: false });
  }
  listPackages() {
    return this.doc.request<AnalyticsPackage[]>("GET", "/packages");
  }
  checkPackage(id: string, connectionId: string, database: string) {
    return this.doc.request<PackageCheck>("POST", `/packages/${encodeURIComponent(id)}/check`, {
      connection_id: connectionId, database,
    });
  }
  installPackage(id: string, connectionId: string, database: string, modules: string[]) {
    return this.doc.request<PackageInstall>("POST", `/packages/${encodeURIComponent(id)}/install`, {
      connection_id: connectionId, database, modules,
    });
  }
  refreshSource(sourceId: string, connectionId: string, database: string | null) {
    return this.doc.request<Job>("POST", "/document/refresh/source", {
      source_id: sourceId, connection_id: connectionId, database,
    });
  }
  changeTableSource(documentId: string, source: {
    model_table: string; connection_id: string | null; database: string | null;
    schema_name: string | null; table: string | null; sql: string | null; header_row?: number;
  }) {
    return this.doc.request<Job>("POST", `/document/${encodeURIComponent(documentId)}/table-source`, source);
  }
  startRefresh(tables?: string[]) {
    return this.doc.request<Job>("POST", "/document/refresh", { tables: tables ?? null });
  }
  job(id: string) {
    return this.doc.request<Job>("GET", `/jobs/${encodeURIComponent(id)}`);
  }
  cancelJob(id: string) {
    return this.doc.request<Job>("POST", `/jobs/${encodeURIComponent(id)}/cancel`);
  }

  // ---- floembi.app'e yayımlama (yükleme yerel servis üzerinden yapılır)
  publishSession() {
    return this.doc.request<PublishSession>("GET", "/publish/session");
  }
  publishLogin(serverUrl: string, email: string, password: string) {
    return this.doc.request<PublishSession & { workspaces: WorkspaceInfo[] }>("POST", "/publish/login", {
      server_url: serverUrl, email, password,
    });
  }
  publishLogout() {
    return this.doc.request<PublishSession>("POST", "/publish/logout");
  }
  publishWorkspaces() {
    return this.doc.request<WorkspaceInfo[]>("GET", "/publish/workspaces");
  }
  publishCreateWorkspace(name: string) {
    return this.doc.request<WorkspaceInfo>("POST", "/publish/workspaces", { name });
  }
  publishGateways(workspaceId: number) {
    return this.doc.request<GatewayInfo[]>("GET", `/publish/gateways/${workspaceId}`);
  }
  createGateway(workspaceId: number, name: string) {
    return this.doc.request<GatewayEnrollment>("POST", "/publish/gateways", { workspace_id: workspaceId, name });
  }
  renameGateway(workspaceId: number, id: number, name: string) {
    return this.doc.request<{ id: number; name: string }>("PUT", `/publish/workspaces/${workspaceId}/gateways/${id}`, { name });
  }
  gatewaySources(workspaceId: number) {
    return this.doc.request<GatewaySource[]>("GET", `/publish/workspaces/${workspaceId}/gateway-sources`);
  }
  sourceStatus(workspaceId: number) {
    return this.doc.request<GatewaySourceStatus[]>("GET", `/publish/workspaces/${workspaceId}/source-status`);
  }
  saveGatewaySource(workspaceId: number, sourceId: number | null, source: GatewaySourceSettings) {
    if (sourceId === null) return this.doc.request<{ id: number }>("POST", "/publish/gateway-sources", source);
    return this.doc.request<{ id: number }>("PUT", `/publish/workspaces/${workspaceId}/gateway-sources/${sourceId}`, source);
  }
  reportTargets(wid: number) {
    return this.doc.request<{ id: number; name: string; version: number }[]>("GET", `/publish/workspaces/${wid}/report-targets`);
  }
  publish(workspaceId: number, gatewayId?: number | null, expected?: number) {
    return this.doc.request<PublishResult>("POST", "/publish", { workspace_id: workspaceId, gateway_id: gatewayId ?? null, expected_report_version: expected });
  }
  publishApp(workspaceId: number) {
    return this.doc.request<PublishAppView>("GET", `/publish/workspaces/${workspaceId}/app`);
  }
  savePublishApp(workspaceId: number, body: { report_id: number; name: string; description: string | null }) {
    return this.doc.request<PublishAppView>("PUT", `/publish/workspaces/${workspaceId}/app`, body);
  }
  preparedTargets(workspaceId: number) {
    return this.doc.request<PreparedDataset[]>("GET", `/publish/workspaces/${workspaceId}/prepared`);
  }
  semanticSources(wid: number) {
    return this.doc.request<{ sources: PreparedDataset[]; models: LinkedModel[] }>("GET", `/publish/workspaces/${wid}/semantic-sources`);
  }
  sourceVersions(id: string) {
    return this.doc.request<{ version: number }[]>("GET", `/publish/prepared/${id}/versions`);
  }
  validateSemantic(wid: number, target: SemanticTarget) {
    return this.doc.request<SemanticMatch>("POST", `/publish/workspaces/${wid}/semantic-publications?validate_only=true`, target);
  }
  publishSemantic(wid: number, target: SemanticTarget) {
    return this.doc.request<SemanticMatch & { url: string; report_version: number }>("POST", `/publish/workspaces/${wid}/semantic-publications`, target);
  }
  publishPrepared(workspaceId: number, target: { dataset_id: string | null; name: string; description: string }) {
    return this.doc.request<PreparedPublishResult>("POST", `/publish/workspaces/${workspaceId}/prepared`, target);
  }
}

// ------------------------------------------------------------------ yardımcılar
/** "Tablo[Sütun]" → ["Tablo", "Sütun"] */
export function parseRef(ref: string): [string, string] {
  const m = /^\s*'?([^'[]+?)'?\s*\[([^\]]+)\]\s*$/.exec(ref);
  if (!m) throw new Error(`Geçersiz sütun referansı: ${ref}`);
  return [m[1].trim(), m[2].trim()];
}

export function colRef(table: string, column: string): string {
  return `${table}[${column}]`;
}

// ------------------------------------------------------------------ floembi.app (web)
export interface WebUser {
  id: number;
  email: string;
  name: string;
  /** Sistem yöneticisi (Power BI'daki Fabric yöneticisi): e-posta sunucusu ve kullanıcı yetkilendirme */
  is_admin?: boolean;
}

export interface WorkspaceInfo {
  id: number;
  name: string;
  role: "admin" | "member" | "contributor" | "viewer";
  role_label: string;
}

export interface PublishedItem {
  id: number;
  name: string;
  version: number;
  published_at: string;
  published_by: string;
}

export interface PreparedDataset {
  id: string;
  workspace_id: number;
  name: string;
  description: string;
  owner: string;
  owner_id: number;
  version: number;
  refreshed_at: string | null;
  last_status?: RunStatus | null;
  last_activity?: string | null;
}

export interface QualityRule {
  kind: "not_null" | "unique" | "range" | "allowed" | "min_rows";
  severity: "critical" | "warning"; description: string; table: string; column?: string;
  minimum?: string; maximum?: string; min_rows?: number; allowed?: string[];
}
export interface QualityRuleSet { version: number; rules: QualityRule[] }
export type RunStatus = "running" | "succeeded" | "warning" | "failed";
export type PreparedQualityStatus = "succeeded" | "warning" | "no_rules";
export interface PreparedRun {
  id: number; dataset_id: string; status: RunStatus; trigger: "publish" | "refresh"; user_id: number; user: string;
  started_at: string; finished_at: string | null; rule_version: number; data_version: number | null; error: string;
}
export interface PreparedRunDetail extends PreparedRun {
  tables: { table: string; rows: number | null; source: string | null; connection_id: string | null; selection: string | null; steps: string[];
    python_runs?: {sha256:string; runtime:PythonStep["runtime"]; duration_ms:number; input_rows:number; output_rows:number; error?:string}[] }[];
  results: { rule: QualityRule; violations: number | null; observed_rows?: number; passed: boolean;
    message: string; execution_error?: boolean; samples: { row: number; value: string | null }[] }[];
}

export interface SemanticBinding {
  prepared_id: string; policy: "latest_compatible" | "fixed"; data_version: number; checked_version: number; issue: string;
}
export type LinkedModel = PublishedItem & { binding: SemanticBinding };
export interface SemanticTarget {
  expected_report_version?: number;
  prepared_id: string; model_name: string; report_name: string;
  action: "create" | "reuse" | "update"; model_id: number | null; expected_version: number | null;
  policy: SemanticBinding["policy"]; fixed_version: number | null;
}
export interface SemanticMatch {
  model_diff?: string;
  report_version?: number;
  data_version: number; issue: string; tables: { table: string; source: string; columns: string[] }[];
}

export interface PreparedPublishResult {
  quality_status?: PreparedQualityStatus;
  run_id?: number;
  rule_version?: number;
  prepared_id: string;
  name: string;
  version: number;
  url: string;
}

export interface PreparedVersion {
  version: number;
  published_at: string;
  pins: string[];
  tables: {
    name: string;
    rows: number;
    columns: { name: string; type: string }[];
    source: { connection_id: string; kind: string; selection: "query" | "table"; table: string | null; schema_name: string | null } | null;
    steps: { tur: string; [key: string]: unknown }[];
    step_labels: string[];
  }[];
}

export interface ReportDraft {
  id: string; name: string; report_id: number | null; workspace_id: number; owner_id: number;
  revision: number; base_version: number; published_version: number; published: ReportDefinition | null;
  dataset: PublishedReport["dataset"]; tables: ModelTable[]; definition: ReportDefinition; issues: string[];
}

export type WebModelOp = ModelOp | { op: "remove_column"; table: string; column: string };
export interface ModelDraft {
  id: string; workspace_id: number; model_id: number | null; name: string; model: ModelDefinition;
  data_version: number; base_version: number; published_version: number; revision: number; policy: string;
  can_secure: boolean; diff: string; published_diff: string;
}
export interface ModelImpact {
  reports: { id: number; name: string }[]; app_items: { id: number; name: string }[]; issues: string[];
  changed_roles: string[]; assigned_users: string[]; potential_viewers: number; pinned_reports: number[];
  review: string; data_version: number; issue: string; revision: number;
}
export interface WorkspaceContent {
  model_drafts?: (Pick<ModelDraft, "id" | "model_id" | "name" | "revision"> & {updated_at?:string|null;author?:string})[];
  can_secure_models?: boolean;
  can_forecast?: boolean;
  report_drafts?: (Pick<ReportDraft, "id" | "report_id" | "name" | "revision"> & {updated_at?:string|null;author?:string})[];
  workspace: WorkspaceInfo;
  prepared_datasets?: PreparedDataset[];
  datasets: (PublishedItem & { size_bytes: number; gateway_ready: boolean; gateway_source_count: number; binding?: SemanticBinding })[];
  reports: (PublishedItem & { dataset_id: number; pinned_model_version?: number })[];
  app: AppSummary | null;
}

export interface SharedReport {
  id: number;
  name: string;
  workspace: string;
  published_at: string;
  shared_by: string;
}

export interface EmbedIntegration {
  id: string; name: string; path: string; origins: string[]; revoked_at: string | null;
}

/** E-postayla açılan herkese açık demo bağlantısı; visits her girişi, people farklı adresleri sayar */
export interface DemoLink {
  slug: string; url: string; visits: number; people: number; last_visit: string | null;
  created_at: string; revoked_at: string | null;
}

/** Demo ziyaretçisinin bıraktığı adres; her giriş ayrı satırdır ve adres doğrulanmaz */
export interface DemoLead { email: string; created_at: string }

/** Demo bağlantısının tanıtım e-postası: konu ve metin (düz metin; boş satır paragraf, "- " madde) */
export interface DemoMailText { subject: string; body: string }

/** Tanıtım e-postasının gönderildiği adres; visited: bu adresle demoya giriş yapılmış */
export interface DemoInvite {
  email: string; status: "sent" | "outbox" | "failed"; error: string | null; created_at: string; by: string;
  visited: boolean;
}

export interface DemoMail extends DemoMailText {
  slug: string; saved: boolean; updated_at: string | null; defaults: DemoMailText;
  /** smtp: gerçekten gönderilir; outbox: e-posta sunucusu ayarlı değil, giden kutusuna yazılır */
  mail_mode: "smtp" | "outbox"; sender: string | null; reply_to: string; invites: DemoInvite[];
}

/** duplicate: daha önce başarıyla gönderildi (resend ile yeniden gönderilir) */
export interface DemoMailResult { email: string; status: "sent" | "outbox" | "failed" | "invalid" | "duplicate"; error?: string }

export interface PublishedReport {
  can_explore?: boolean;
  data_role_required?: boolean;
  id: number;
  name: string;
  version: number;
  published_at: string;
  published_by: string;
  role: string;
  role_label: string;
  workspace: { id: number; name: string };
  dataset: { id: number; name: string; version: number; data_version?: number };
  definition: ReportDefinition;
  /** Paylaş düğmesi: çalışma alanı Yöneticisi ve Üyesi */
  can_share?: boolean;
  /** Bu kullanıcıya uygulanan RLS rolleri; null = kısıtlama yok */
  rls_roles?: string[] | null;
}

/** Anlık güncelleme olayları (SSE) */
export type LiveEvent =
  | { type: "report"; report_id: number; version: number; dataset_id: number; dataset_version: number }
  | { type: "dataset"; dataset_id: number; version: number }
  | { type: "app"; app_id: number; version?: number; removed: boolean }
  | { type: "data-center"; file_id: string };

// ------------------------------------------------------------------ Veri Merkezi (sistem yöneticisi)
/** Floem SAP Aktarım'ın yüklediği dosyanın özeti: istemcinin bildirdikleri + sunucunun dosyadan okudukları */
export interface DataCenterFileInfo {
  company?: string; database?: string; server?: string; source_kind?: string; package?: string;
  modules?: string[]; rows?: number; machine?: string; app?: string; seconds?: number;
  model?: string; tables?: number; pages?: number; has_data?: boolean;
}

export interface DataCenterFile {
  id: string;
  file_name: string;
  size: number;
  received: number;
  status: "uploading" | "verifying" | "ready";
  key_id: string | null;
  key_name: string;
  info: DataCenterFileInfo;
  created_at: string;
  completed_at: string | null;
}

export interface DataCenterKey {
  id: string;
  name: string;
  status: "active" | "expired" | "revoked";
  created_by: string | null;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  last_used_at: string | null;
  files: number;
}

export interface DataCenterOverview { server_url: string; keys: DataCenterKey[]; files: DataCenterFile[] }
export interface DataCenterNewKey { id: string; name: string; token: string; expires_at: string; server_url: string }

// ------------------------------------------------------------------ App (uygulama)
export interface AppSummary {
  id: number;
  name: string;
  version: number;
  published_at: string;
  /** Çalışma alanındaki raporlardan biri App'teki dondurulmuş sürümden yeni */
  outdated: boolean;
}

export interface AppListItem {
  id: number;
  name: string;
  description: string | null;
  color: string;
  version: number;
  published_at: string;
  published_by: string;
  workspace: { id: number; name: string };
  items: number;
}

export interface AppInfo extends Omit<AppListItem, "items"> {
  role: string;
  role_label: string;
  can_manage: boolean;
  items: { id: number; title: string; section: string | null; report_id: number }[];
}

export interface AppItemView {
  id: number;
  title: string;
  report_version: number;
  rls_roles: string[] | null;
  dataset: PublishedReport["dataset"];
  definition: ReportDefinition;
}

export interface AppItemInput {
  report_id: number;
  title?: string | null;
  section?: string | null;
}

export interface AppInput {
  name: string;
  description?: string | null;
  color: string;
  items: AppItemInput[];
}

/** Çalışma alanı → App kurulumu (Yönetici/Üye) */
export interface AppAdminView {
  app: (AppInfo & AppSummary) | null;
  items: { report_id: number; title: string; section: string | null; report_version: number; current_version: number | null }[];
  reports: { id: number; name: string; version: number }[];
  access: { id: number; email: string; name: string; granted_by: string; granted_at: string }[];
  pending: { id: number; email: string; granted_by: string; granted_at: string }[];
}

export interface AppAccessResult extends AppAdminView {
  results: ShareResult[];
  mail_mode: MailMode;
}

export interface RoleMember {
  id: number;
  user_id: number;
  email: string;
  name: string;
}

/** Anlam modeli → Güvenlik: modeldeki RLS rolleri ve atanan kullanıcılar */
export interface DatasetSecurity {
  bound?: boolean;
  can_assign?: boolean;
  dataset: { id: number; name: string; version: number };
  workspace: { id: number; name: string };
  roles: { name: string; filters: { table: string; filtre: string }[]; members: RoleMember[] }[];
  /** Modelden kalkmış rollerin atamaları (etkisiz) */
  orphans: (RoleMember & { role: string })[];
}

export type MailMode = "smtp" | "outbox";

export interface ReportAccess {
  members: { id: number; email: string; name: string; role: string; role_label: string }[];
  shares: { id: number; email: string; name: string; shared_by: string; shared_at: string }[];
  /** Hesabı henüz açılmamış alıcılar (davet gönderildi) */
  pending: { id: number; email: string; shared_by: string; shared_at: string }[];
  mail_mode: MailMode;
}

export interface ShareResult {
  email: string;
  name?: string;
  /** shared: erişim verildi · already: zaten paylaşılmış · member: çalışma alanı üyesi ·
   *  invited: hesabı yok, davet gönderildi · unknown · invalid · self */
  status: "shared" | "already" | "member" | "invited" | "unknown" | "invalid" | "self";
  /** sent: gönderildi · outbox: giden kutusuna yazıldı · failed · skipped */
  mail: "sent" | "outbox" | "failed" | "skipped";
  message: string;
  mail_error?: string;
}

/** Yönetim → E-posta sunucusu */
export interface MailConfig {
  enabled: boolean;
  host: string;
  port: number;
  security: "starttls" | "ssl" | "none";
  username: string;
  has_password: boolean;
  from_address: string;
  from_name: string;
  updated_at: string | null;
  updated_by?: string;
}

export interface MailConfigView {
  /** screen: bu ekrandaki ayar · env: ortam değişkenleri · outbox: ayar yok (giden kutusu) */
  source: "screen" | "env" | "outbox";
  config: MailConfig;
  env: { host: string; port: number; security: string; username: string; sender: string } | null;
  public_url: string;
  /** Ayar değiştikten sonraki son SMTP gönderim denemesi (test ya da gerçek) */
  last_attempt: { kind: string; status: "sent" | "failed"; to: string; at: string; error: string | null } | null;
}

/** Kaydederken: password null → kayıtlı şifre korunur, "" → silinir */
export type MailConfigInput = Omit<MailConfig, "has_password" | "updated_at" | "updated_by"> & { password: string | null };

export interface MailSendResult {
  status: "sent" | "outbox" | "failed";
  error: string | null;
  detail: string | null;
  to?: string;
}

export type WorkspaceRole = "admin" | "member" | "contributor" | "viewer";

export interface AdminUser {
  id: number;
  email: string;
  name: string;
  is_admin: boolean;
  created_at: string;
  workspaces: { workspace_id: number; workspace: string; role: WorkspaceRole; role_label: string }[];
}

export interface AdminInvitation {
  id: number;
  email: string;
  created_at: string;
  expires_at: string;
  expired: boolean;
  invited_by: string;
  grants: string[];
}

export interface AdminUsers {
  users: AdminUser[];
  invitations: AdminInvitation[];
  workspaces: { id: number; name: string }[];
  roles: { value: WorkspaceRole; label: string }[];
  mail_mode: MailMode;
}

export interface GrantResult {
  email: string;
  name?: string;
  /** granted: eklendi · updated: rol değişti · unchanged · invited: davet gönderildi · invalid · last_admin */
  status: "granted" | "updated" | "unchanged" | "invited" | "invalid" | "last_admin";
  mail: "sent" | "outbox" | "failed" | "skipped";
  message: string;
  mail_error?: string;
}

export interface InvitationInfo {
  email: string;
  inviter: string;
  grants: string[];
  expires_at: string;
}

export interface MailItem {
  id: number;
  to: string;
  subject: string;
  status: "sent" | "outbox" | "failed";
  error: string | null;
  from: string;
  incoming: boolean;
  created_at: string;
  readable: boolean;
}

export interface MailMessage {
  id: number;
  subject: string;
  from: string;
  to: string;
  created_at: string;
  html: string | null;
  text: string;
}

export interface GatewayInfo { id: number; name: string; registered: boolean; online: boolean;
  public_key: string | null; last_seen: string | null }
export interface GatewayEnrollment { id: number; name: string; registration_token: string; expires_in: number }
export interface GatewaySourceSettings {
  gateway_id: number; server: string; database: string; username: string; password?: string;
}
export interface GatewaySource {
  id: number; gateway_id: number; gateway_name: string; server: string; database: string; username: string;
}
export interface GatewaySourceStatus {
  gateway_supported?: boolean;
  dataset_id: number; dataset_name: string; source_key: string; server: string; database: string;
  username: string; ready: boolean; gateway_id: number | null; gateway_name: string | null;
}
export interface DatasetSourceBinding {
  id: string; server: string; database: string; username: string; binding_id: number | null;
  kind?: string; gateway_binding?: "file_path" | "sql_password" | "rest_api" | null; file_binding?: DatasetFileBinding | null;
  auth?: AuthKind; rest_binding?: DatasetRestBinding | null;
}
export interface DatasetFileBinding { gateway_id: number; path: string }
export interface DatasetRestBinding { gateway_id: number; base_url: string }
export interface DatasetBindings { dataset_id: number; sources: DatasetSourceBinding[] }
export interface DatasetDetails {
  id: number; workspace_id: number; name: string; version: number; published_at: string;
  tables: { ad: string; sutunlar: number; gizli: boolean }[];
  relationships: unknown[]; sources: { sunucu: string; veritabani: string | null }[];
}
export interface RefreshSchedule {
  enabled: boolean;
  times: string[];
  timezone: string;
  notify_success: boolean;
  next_run: string | null;
}

export interface RefreshRun {
  trigger: "manual" | "scheduled";
  id: number; dataset_id: number; gateway_id: number | null;
  status: "queued" | "running" | "succeeded" | "failed";
  stage: string | null; table_name: string | null;
  error: { message: string; detail: string } | null;
  started_at: string; finished_at: string | null; elapsed_ms: number;
}

/** floembi.app sunucusu istemcisi (Bearer oturum belirteci). */
function pagedRunner(http: HttpClient, path: string) {
  return {
    preview: (report: string, values: Record<string,Scalar>, latest = false) =>
      http.request<PrintOutput>("POST", path, { report, values, ...(latest && { latest: true }) }),
    word: (report: string, values: Record<string,Scalar>) => http.request<{word: string}>("POST", path, { report, values, output: "word" }),
  };
}

export interface ExploreFields {
  revision: string; tables: { name: string; columns: { name: string; type: ColumnType }[]; measures: string[] }[];
}
export interface ExploreSqlVersion {
  version: number; versions: number[]; tables: { name: string; columns: string[] }[];
}
export interface ExploreSqlResult {
  version: number; request_id: string; columns: string[]; rows: VisualResult["rows"]; truncated: boolean;
}
export type ExploreSaved = { id: string; name: string; version: number; sql: string };
export type ExploreRun = { id: string; version: number; status: string; rows: number; message: string; started_at: string };

export type ForecastRights = {train:boolean; results:boolean; publish:boolean};
export interface ForecastSettings {
  dataset_id:string; version:number; table:string; date:string; target:string; filter_column:string; filter_value:string;
  series_by?:string[]; automatic?:boolean; filter_null?:boolean;
  frequency:"daily"|"weekly"|"monthly"; aggregation:"sum"|"mean"; missing:"reject"|"forward"; horizon:number;
}
export interface ForecastPreview {
  start:string; end:string; periods:number; missing_count:number; reason:string;
  samples:{date:string; actual:number|null; used:number|null}[];
  runtime:{model:string; python:string; pyarrow:string};
}
export interface ForecastScore {
  label:string; mae:number; wape:number|null; count:number; parameters:Record<string,number>; future:number[];
  folds:{train_end:string;start:string;end:string;mae:number;wape:number|null;count:number}[];
}
export type ForecastMetrics = {models:Record<string,ForecastScore>; winner:string; baseline:string;
  future_dates:string[]; runtime:ForecastPreview["runtime"]};
export type SeriesSummary = {keys:Record<string,string|null>; periods:number; missing_count:number;
  missing_ranges?:{start:string;end:string}[]; reason:string};
export interface ForecastExperiment {
  id:string; status:string; settings:Omit<ForecastSettings,"dataset_id"|"version">; source:string; version:number;
  quality:string; error:string; preview:ForecastPreview|null; choices:string[]; chosen:string|null; output:string|null;
  can_train:boolean; can_manage:boolean; current_source:number; automatic:boolean; output_version:number|null; output_name:string|null;
  history:{id:string;version:number;status:string;trigger:string}[];
  series_preview:SeriesSummary[]; series_results:(SeriesSummary & Partial<ForecastMetrics>)[];
  result:ForecastMetrics|null;
}

export type ServiceOperation = "metadata" | "schema" | "rows" | "forecast_results";
export interface ServiceDataRole {
  name: string; table: string; mode: "all" | "equals"; column?: string; value?: string; type?: string;
}
export interface ServiceIdentity {
  id: string; name: string; asset_id: string; role: ServiceDataRole | null;
}
export interface ServiceKeyInfo {
  id: string; identity_id: string; operations: ServiceOperation[]; created_at: string; expires_at: string; revoked_at: string | null;
}
export interface ServiceCatalog {
  organization_id: string; workspace_id: number; identities: ServiceIdentity[]; keys: ServiceKeyInfo[];
  assets: {id: string; name: string; version: number; forecast_version: number | null}[];
}

export type { AssistantPlanInput, AssistantPlan, AssistantOperations, ReportSelection, AiStatus, AiPlanInput, AiPlanResult, AiVisualOption, AiAnswer, AiAnswerKpi, AiApp, AiAppSection, AiScenario, AiMeasureInput, AiMeasureResult, DesignerAssistant } from "./assistant";
import type { AssistantPlanInput, AssistantPlan, AssistantOperations, AiStatus, AiPlanInput, AiPlanResult, AiMeasureInput, AiMeasureResult } from "./assistant";

export class WebClient {
  assistantPlan(wid: number, input: AssistantPlanInput, signal?: AbortSignal) {
    return this.http.request<AssistantPlan>("POST", `/api/workspaces/${wid}/assistant/plan`, input, undefined, signal);
  }
  assistantCommand<K extends keyof AssistantOperations>(wid: number, operation: K, request_id: string, args: AssistantOperations[K][0]) {
    return this.http.request<{request_id:string; operation:K; result:AssistantOperations[K][1]}>(
      "POST", `/api/workspaces/${wid}/assistant/commands`, {operation, request_id, arguments: args});
  }
  serviceCatalog(wid: number) {
    return this.http.request<ServiceCatalog>("GET", `/api/workspaces/${wid}/developer`);
  }
  createServiceIdentity(wid: number, name: string, asset_id: string, role: ServiceDataRole | null) {
    return this.http.request<{id:string}>("POST", `/api/workspaces/${wid}/developer/identities`, {name, asset_id, role});
  }
  issueServiceKey(wid: number, identity_id: string, operations: ServiceOperation[], expires_in_days: number) {
    return this.http.request<{id:string; token:string}>("POST", `/api/workspaces/${wid}/developer/keys`, {identity_id, operations, expires_in_days});
  }
  revokeServiceKey(wid: number, key: string) {
    return this.http.request<{ok:boolean}>("DELETE", `/api/workspaces/${wid}/developer/keys/${key}`);
  }
  forecasts(wid:number) {
    return this.http.request<{permissions:ForecastRights; manage:boolean; can_open_data?:boolean; sources:{id:string;name:string}[];
      published_sources:{id:number;name:string;version:number}[];
      experiments:{id:string;name:string;version:number;target:string;status:string;created_at:string}[]}>("GET", `/api/workspaces/${wid}/forecasts`);
  }
  forecastFilterValues(wid:number, body:{dataset_id:string;version:number;table:string;column:string;search:string;after:string|null}) {
    return this.http.request<{values:(string|null)[];next:string|null;overlong?:boolean}>("POST",`/api/workspaces/${wid}/forecasts/filter-values`,body);
  }
  discardDraft(type:"report"|"model", id:string, revision:number) {
    return this.http.request("DELETE",`/api/${type}-drafts/${id}?revision=${revision}`);
  }
  catalogRemoval(wid:number, kind:"report"|"prepared", id:number|string) {
    return this.http.request<{name:string;version:number;revision:string;dependencies:{kind:string;name:string;url:string|null}[];
      versions?:number[];shares?:number;embeds?:number;invitations?:number}>("GET", `/api/workspaces/${wid}/catalog/${kind}/${id}/removal`);
  }
  removeCatalogItem(wid:number, kind:"report"|"prepared", id:number|string, revision:string) {
    return this.http.request("DELETE", `/api/workspaces/${wid}/catalog/${kind}/${id}/removal?revision=${revision}`);
  }
  modelRemoval(id:number,wid?:number) {
    return this.http.request<{version:number;prepared_id:string|null;data_version:number;dependencies:{kind:string;name:string;url:string|null}[]}>("GET",`/api/datasets/${id}/removal${wid===undefined?"":"?wid="+wid}`);
  }
  removeModel(id:number,version:number,dataVersion:number,wid?:number) {
    return this.http.request("DELETE",`/api/datasets/${id}?version=${version}&data_version=${dataVersion}${wid===undefined?"":"&wid="+wid}`);
  }
  prepareForecastSource(wid:number, modelId:number, version:number) {
    return this.http.request<{id:string;version:number}>("POST",
      `/api/workspaces/${wid}/forecasts/published-sources/${modelId}/prepare`,{version});
  }
  forecastRights(wid:number, email:string, rights:ForecastRights) {
    return this.http.request("PUT",`/api/workspaces/${wid}/forecasts/permissions`,{email,...rights});
  }
  forecastSeriesAccess(wid:number, email:string, dataset_id:string, table:string, mode:"all"|"equals"|"none", column:string, values:string[]) {
    return this.http.request("PUT", `/api/workspaces/${wid}/forecasts/series-access`, {email,dataset_id,table,mode,column,values});
  }
  forecastPolicy(wid:number,id:string,automatic:boolean) {
    return this.http.request("PUT",`/api/workspaces/${wid}/forecasts/${id}/policy`,{automatic});
  }
  rerunForecast(wid:number,id:string,version:number) {
    return this.http.request<{id:string}>("POST",`/api/workspaces/${wid}/forecasts/${id}/runs`,{version});
  }
  createForecast(wid:number, settings:ForecastSettings) {
    return this.http.request<{id:string}>("POST",`/api/workspaces/${wid}/forecasts`,settings);
  }
  forecast(wid:number,id:string) {
    return this.http.request<ForecastExperiment>("GET",`/api/workspaces/${wid}/forecasts/${id}`);
  }
  forecastAction(wid:number,id:string,action:"train"|"cancel") {
    return this.http.request("POST",`/api/workspaces/${wid}/forecasts/${id}/${action}`);
  }
  publishForecast(wid:number,id:string,model:string,name:string) {
    return this.http.request<{prepared_id:string;version:number}>("POST",`/api/workspaces/${wid}/forecasts/${id}/publish`,{model,name});
  }
  createModelDraft(wid: number, prepared_id: string, version: number, name: string, policy: string) {
    return this.http.request<{id:string}>("POST", `/api/workspaces/${wid}/model-drafts`, {prepared_id, version, name, policy});
  }
  editModelDraft(mid: number) { return this.http.request<{id:string}>("POST", `/api/datasets/${mid}/model-draft`); }
  modelDraft(id: string, since?: number) {
    return this.http.request<ModelDraft>("GET", `/api/model-drafts/${id}` + (since ? "?since=" + since : ""));
  }
  saveModelOps(id: string, revision: number, ops: WebModelOp[]) {
    return this.http.request<{revision:number}>("PUT", `/api/model-drafts/${id}`, {revision,ops});
  }
  validateModelExpression(id:string, revision:number, expression:string, rowTable?:string) {
    return this.http.request<ExpressionCheck>("POST", "/api/model-drafts/"+id+"/validate-expression", {revision,expression,row_table:rowTable});
  }
  modelPreview(id: string, revision: number, ops: WebModelOp[], measure?: string, group?: string, role?: string, upn?: string) {
    return this.http.request<{result:VisualResult;data_version:number}>("POST", `/api/model-drafts/${id}/preview`,
      {revision, ops, measure, group, role, upn});
  }
  modelImpact(id: string, revision: number) {
    return this.http.request<ModelImpact>("POST", `/api/model-drafts/${id}/impact`, {revision});
  }
  publishModelDraft(id: string, revision: number, review: string) {
    return this.http.request<{model_id:number; version:number}>("POST", `/api/model-drafts/${id}/publish`, {revision, review});
  }
  reloadModelDraft(id: string, revision: number, published_version: number) {
    return this.http.request<{revision:number}>("POST", `/api/model-drafts/${id}/reload`, {revision, published_version});
  }
  reportModelPolicy(id: number, fixed: boolean, expected_version: number, expected_pin?: number) {
    return this.http.request("PUT", `/api/reports/${id}/model-policy`, {fixed, expected_version, expected_pin});
  }
  grantModelSecurity(wid: number, email: string, enabled: boolean) {
    return this.http.request("PUT", `/api/workspaces/${wid}/model-security-editors`, { email, enabled });
  }
  exploreCatalog(wid: number) {
    return this.http.request<{ models: { id: number; name: string }[]; sql_sources: { id: string; name: string }[];
      drafts: { id: string; name: string; dataset_id: number }[] }>("GET", `/api/workspaces/${wid}/explore`);
  }
  exploreFields(model: number, report?: number) {
    return this.http.request<ExploreFields>("GET", `/api/explore/models/${model}` + (report ? "?report_id=" + report : ""));
  }
  exploreModel(model: number, query: VisualQuery, action: "query" | "preview" | "export" = "query", report?: number) {
    return this.http.request<VisualResult & { revision: string }>("POST", `/api/explore/models/${model}/${action}` + (report ? "?report_id=" + report : ""), query);
  }
  appendExploreVisual(draft: string, revision: number, model_id: number, page_id: string, kind: "table" | "column", title: string, query: VisualQuery) {
    return this.http.request<{ revision: number; visual_id: string }>("POST", `/api/report-drafts/${draft}/explore-visual`,
      { revision, model_id, page_id, kind, title, group: query.group ?? [], values: query.values ?? [], filters: query.filters ?? [] });
  }
  exploreSqlPermission(key: string, email: string, enabled: boolean) {
    return this.http.request<{ enabled: boolean }>("PUT", `/api/explore/prepared/${key}/permission`, { email, enabled });
  }
  exploreSqlVersion(key: string, version?: number) {
    return this.http.request<ExploreSqlVersion>("GET", `/api/explore/prepared/${key}`, undefined, version ? { version: String(version) } : undefined);
  }
  exploreSql(key: string, version: number, sql: string, request_id: string, action: "query" | "preview" | "export") {
    return this.http.request<ExploreSqlResult>("POST", `/api/explore/prepared/${key}/${action}`, { version, sql, request_id });
  }
  stopExploreSql(key: string, job: string) {
    return this.http.request("DELETE", `/api/explore/prepared/${key}/jobs/${job}`);
  }
  exploreSqlHistory(key: string) {
    return this.http.request<ExploreRun[]>("GET", `/api/explore/prepared/${key}/history`);
  }
  savedExploreSql(key: string) {
    return this.http.request<ExploreSaved[]>("GET", `/api/explore/prepared/${key}/saved`);
  }
  saveExploreSql(key: string, version: number, name: string, sql: string) {
    return this.http.request<{ id: string }>("POST", `/api/explore/prepared/${key}/saved`, { version, name, sql });
  }
  appPagedRunner(app: number, item: number) { return pagedRunner(this.http, `/api/apps/${app}/items/${item}/paginated/run`); }
  pagedRunner(id: number) { return pagedRunner(this.http, `/api/reports/${id}/paginated/run`); }
  private http: HttpClient;

  constructor(baseUrl: string, token: string | null) {
    this.http = new HttpClient({
      baseUrl,
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      unreachableMessage: "floembi.app sunucusuna ulaşılamadı. İnternet bağlantınızı kontrol edip sayfayı yenileyin.",
    });
  }

  login(email: string, password: string) {
    return this.http.request<{ token: string; user: WebUser }>("POST", "/api/auth/login", { email, password });
  }
  me() {
    return this.http.request<WebUser & { is_admin: boolean; workspaces: WorkspaceInfo[]; mail_mode: MailMode }>(
      "GET", "/api/me");
  }
  createWorkspace(name: string) {
    return this.http.request<WorkspaceInfo>("POST", "/api/workspaces", { name });
  }
  deleteWorkspace(workspaceId: number) {
    return this.http.request<{ ok: boolean }>("DELETE", `/api/workspaces/${workspaceId}`);
  }
  content(workspaceId: number) {
    return this.http.request<WorkspaceContent>("GET", `/api/workspaces/${workspaceId}/content`);
  }
  preparedDataset(id: string) {
    return this.http.request<PreparedDataset & { quality_status?: PreparedQualityStatus | null; last_run?: Pick<PreparedRun, "id" | "status"> | null;
      versions: { version: number; published_at: string }[];
      models?: { id: number; name: string; version: number; binding: SemanticBinding; reports: { id: number; name: string }[] }[] }>(
      "GET", `/api/prepared-datasets/${id}`);
  }
  preparedRefreshSources(id: string) {
    return this.http.request<{ id: string; name: string }[]>("GET", `/api/prepared-datasets/${id}/refresh-sources`);
  }
  refreshPrepared(id: string, source: string, operation: string) {
    return this.http.request<Omit<PreparedPublishResult, "url">>("POST", `/api/prepared-datasets/${id}/refresh`, undefined, { source, operation });
  }
  stopPreparedRefresh(id: string, operation: string) {
    return this.http.request("DELETE", `/api/prepared-datasets/${id}/executions/${operation}`);
  }
  qualityRules(id: string) {
    return this.http.request<QualityRuleSet>("GET", `/api/prepared-datasets/${id}/quality-rules`);
  }
  saveQualityRules(id: string, version: number, rules: QualityRule[]) {
    return this.http.request<QualityRuleSet>("PUT", `/api/prepared-datasets/${id}/quality-rules`, { expected_version: version, rules });
  }
  preparedRuns(id: string, before?: number) {
    return this.http.request<{ items: PreparedRun[]; next_before: number | null }>("GET",
      `/api/prepared-datasets/${id}/runs${before ? `?before=${before}` : ""}`);
  }
  preparedRun(id: string, run: number) {
    return this.http.request<PreparedRunDetail>("GET", `/api/prepared-datasets/${id}/runs/${run}`);
  }
  preparedVersion(id: string, version: number) {
    return this.http.request<PreparedVersion>("GET", `/api/prepared-datasets/${id}/versions/${version}`);
  }
  previewPrepared(id: string, version: number, table: number) {
    return this.http.request<{ columns: string[]; rows: unknown[][] }>(
      "GET", `/api/prepared-datasets/${id}/versions/${version}/tables/${table}/preview`);
  }
  pinPrepared(id: string, version: number, pinned: boolean) {
    return this.http.request<{ pins: string[] }>(pinned ? "PUT" : "DELETE",
      `/api/prepared-datasets/${id}/versions/${version}/pins/manual`);
  }
  deletePreparedVersion(id: string, version: number) {
    return this.http.request<{ ok: boolean }>("DELETE", `/api/prepared-datasets/${id}/versions/${version}`);
  }
  gateways(workspaceId: number) {
    return this.http.request<GatewayInfo[]>("GET", `/api/workspaces/${workspaceId}/gateways`);
  }
  createGateway(workspaceId: number, name: string) {
    return this.http.request<GatewayEnrollment>("POST", "/api/gateways", { workspace_id: workspaceId, name });
  }
  gatewaySources(workspaceId: number) {
    return this.http.request<GatewaySource[]>("GET", `/api/workspaces/${workspaceId}/gateway-sources`);
  }
  sourceStatus(workspaceId: number) {
    return this.http.request<GatewaySourceStatus[]>("GET", `/api/workspaces/${workspaceId}/source-status`);
  }
  saveGatewaySource(source: { gateway_id: number; server: string; database: string; username: string; password: string }) {
    return this.http.request<{ id: number }>("POST", "/api/gateway-sources", source);
  }
  dataset(id: number) {
    return this.http.request<DatasetDetails>("GET", `/api/datasets/${id}`);
  }
  datasetBindings(id: number) {
    return this.http.request<DatasetBindings>("GET", `/api/datasets/${id}/source-bindings`);
  }
  saveDatasetBindings(id: number, sources: Record<string, number | DatasetFileBinding | (DatasetRestBinding & { secret?: string })>) {
    return this.http.request<DatasetBindings>("PUT", `/api/datasets/${id}/source-bindings`, { sources });
  }
  refreshDataset(id: number) {
    return this.http.request<RefreshRun>("POST", `/api/datasets/${id}/refresh`, {});
  }
  refreshHistory(id: number) {
    return this.http.request<RefreshRun[]>("GET", `/api/datasets/${id}/refreshes`);
  }
  refreshSchedule(id: number) {
    return this.http.request<RefreshSchedule>("GET", `/api/datasets/${id}/schedule`);
  }
  saveRefreshSchedule(id: number, schedule: Omit<RefreshSchedule, "next_run">) {
    return this.http.request<RefreshSchedule>("PUT", `/api/datasets/${id}/schedule`, schedule);
  }
  sharedWithMe() {
    return this.http.request<SharedReport[]>("GET", "/api/shared-with-me");
  }
  report(id: number) {
    return this.http.request<PublishedReport>("GET", `/api/reports/${id}`);
  }
  createReportDraft(wid: number, dataset_id: number, name: string) {
    return this.http.request<{ id: string }>("POST", `/api/workspaces/${wid}/report-drafts`, { dataset_id, name });
  }
  editReport(id: number) {
    return this.http.request<{ id: string }>("POST", `/api/reports/${id}/edit`);
  }
  reportDraft(id: string) {
    return this.http.request<ReportDraft>("GET", `/api/report-drafts/${id}`);
  }
  saveDraft(id: string, revision: number, definition: ReportDefinition) {
    return this.http.request<{ revision: number; issues: string[] }>("PUT", `/api/report-drafts/${id}`, { revision, definition });
  }
  reconcileDraft(id: string, revision: number, published_version: number, definition: ReportDefinition) {
    return this.http.request<{ revision: number }>("POST", `/api/report-drafts/${id}/reconcile`, { revision, published_version, definition });
  }
  resetDraft(id: string, revision: number, published_version: number) {
    return this.http.request<{ revision: number }>("POST", `/api/report-drafts/${id}/reset`, { revision, published_version });
  }
  publishDraft(id: string, revision: number) {
    return this.http.request<{ report_id: number; version: number }>("POST", `/api/report-drafts/${id}/publish`, { revision });
  }
  draftQuery(id: string, q: VisualQuery) {
    return this.http.request<VisualResult>("POST", `/api/report-drafts/${id}/query`, q);
  }
  aiStatus() {
    return this.http.request<AiStatus>("GET", "/api/ai/status");
  }
  aiWarm() {
    return this.http.request<AiStatus>("POST", "/api/ai/warm", {});
  }
  draftAiPlan(id: string, input: AiPlanInput, signal?: AbortSignal) {
    return this.http.request<AiPlanResult>("POST", `/api/report-drafts/${id}/ai/plan`, input, undefined, signal);
  }
  modelAiMeasure(id: string, input: AiMeasureInput, signal?: AbortSignal) {
    return this.http.request<AiMeasureResult>("POST", `/api/model-drafts/${id}/ai/measure`, input, undefined, signal);
  }
  reportQuery(id: number, q: VisualQuery) {
    return this.http.request<VisualResult>("POST", `/api/reports/${id}/query`, q);
  }
  scenarioWorkflow(reportId: number, appId?: number, itemId?: number): ScenarioWorkflow {
    const base = appId != null && itemId != null ? `/api/apps/${appId}/items/${itemId}` : `/api/reports/${reportId}`;
    return { scope: base,
      history: (input) => this.http.request("POST", `${base}/scenario-proposals/history`, input),
      create: (input) => this.http.request("POST", `${base}/scenario-proposals`, input),
      decide: (id, status, note) => this.http.request("POST", `${base}/scenario-proposals/${id}/decision`, { status, note }),
    };
  }
  /** Anlık güncelleme bağlantısı için tek kullanımlık bilet (EventSource başlık gönderemez) */
  eventsTicket() {
    return this.http.request<{ ticket: string }>("POST", "/api/events/ticket", {});
  }
  workspaceApp(workspaceId: number) {
    return this.http.request<AppAdminView>("GET", `/api/workspaces/${workspaceId}/app`);
  }
  publishApp(workspaceId: number, app: AppInput) {
    return this.http.request<AppAdminView>("PUT", `/api/workspaces/${workspaceId}/app`, app);
  }
  unpublishApp(workspaceId: number) {
    return this.http.request<AppAdminView>("DELETE", `/api/workspaces/${workspaceId}/app`);
  }
  grantApp(appId: number, emails: string[], message: string | null, notify = true) {
    return this.http.request<AppAccessResult>("POST", `/api/apps/${appId}/access`, { emails, message, notify });
  }
  revokeApp(appId: number, userId: number) {
    return this.http.request<AppAdminView>("DELETE", `/api/apps/${appId}/access/${userId}`);
  }
  cancelAppPending(appId: number, grantId: number) {
    return this.http.request<AppAdminView>("DELETE", `/api/apps/${appId}/pending/${grantId}`);
  }
  apps() {
    return this.http.request<AppListItem[]>("GET", "/api/apps");
  }
  app(appId: number) {
    return this.http.request<AppInfo>("GET", `/api/apps/${appId}`);
  }
  appItem(appId: number, itemId: number) {
    return this.http.request<AppItemView>("GET", `/api/apps/${appId}/items/${itemId}`);
  }
  appItemQuery(appId: number, itemId: number, q: VisualQuery) {
    return this.http.request<VisualResult>("POST", `/api/apps/${appId}/items/${itemId}/query`, q);
  }
  datasetSecurity(id: number) {
    return this.http.request<DatasetSecurity>("GET", `/api/datasets/${id}/security`);
  }
  addRoleMember(id: number, role: string, email: string) {
    return this.http.request<DatasetSecurity>("POST", `/api/datasets/${id}/security/members`, { role, email });
  }
  removeRoleMember(id: number, memberId: number) {
    return this.http.request<DatasetSecurity>("DELETE", `/api/datasets/${id}/security/members/${memberId}`);
  }
  integrations(id: number) {
    return this.http.request<EmbedIntegration[]>("GET", `/api/reports/${id}/integrations`);
  }
  createIntegration(id: number, name: string, origins: string[]) {
    return this.http.request<EmbedIntegration & {secret: string}>("POST", `/api/reports/${id}/integrations`, {name, origins});
  }
  configureIntegration(id: number, integration: string, origins: string[]) {
    return this.http.request("PUT", `/api/reports/${id}/integrations/${integration}`, {origins});
  }
  revokeIntegration(id: number, integration: string) {
    return this.http.request("DELETE", `/api/reports/${id}/integrations/${integration}`);
  }
  demoLinks(id: number) {
    return this.http.request<DemoLink[]>("GET", `/api/reports/${id}/demo-links`);
  }
  /** role: modelde tek rol varsa boş bırakılabilir */
  createDemoLink(id: number, slug: string, role: string | null) {
    return this.http.request<{ slug: string; url: string; origins: string[] }>("POST", `/api/reports/${id}/demo-links`,
      role ? { slug, role } : { slug });
  }
  revokeDemoLink(id: number, slug: string) {
    return this.http.request<{ ok: boolean }>("DELETE", `/api/reports/${id}/demo-links/${encodeURIComponent(slug)}`);
  }
  demoLeads(id: number, slug: string) {
    return this.http.request<DemoLead[]>("GET", `/api/reports/${id}/demo-links/${encodeURIComponent(slug)}/leads`);
  }
  demoMail(id: number, slug: string) {
    return this.http.request<DemoMail>("GET", `/api/reports/${id}/demo-links/${encodeURIComponent(slug)}/mail`);
  }
  saveDemoMail(id: number, slug: string, text: DemoMailText) {
    return this.http.request<DemoMail>("PUT", `/api/reports/${id}/demo-links/${encodeURIComponent(slug)}/mail`, text);
  }
  previewDemoMail(id: number, slug: string, text: DemoMailText) {
    return this.http.request<{ to: string; subject: string; html: string; text: string }>(
      "POST", `/api/reports/${id}/demo-links/${encodeURIComponent(slug)}/mail/preview`, text);
  }
  /** Gönderilen metin bağlantının şablonu olarak da kaydedilir. */
  sendDemoMail(id: number, slug: string, text: DemoMailText, emails: string[], resend = false) {
    return this.http.request<{ results: DemoMailResult[]; mail_mode: "smtp" | "outbox" }>(
      "POST", `/api/reports/${id}/demo-links/${encodeURIComponent(slug)}/mail/send`, { ...text, emails, resend });
  }
  reportAccess(id: number) {
    return this.http.request<ReportAccess>("GET", `/api/reports/${id}/access`);
  }
  /** Desktop'ta açılacak .floem için kısa ömürlü indirme bağlantısı (rapor ya da anlam modeli). */
  floemDownload(kind: "reports" | "datasets", id: number) {
    return this.http.request<{ url: string; filename: string }>("POST", `/api/${kind}/${id}/download`, {});
  }
  share(id: number, emails: string[], message: string | null, notify: boolean) {
    return this.http.request<{ results: ShareResult[]; mail_mode: MailMode }>("POST", `/api/reports/${id}/share`, {
      emails, message, notify,
    });
  }
  unshare(id: number, userId: number) {
    return this.http.request<{ ok: boolean }>("DELETE", `/api/reports/${id}/share/${userId}`);
  }
  inbox() {
    return this.http.request<{ mail_mode: MailMode; items: MailItem[] }>("GET", "/api/mail/inbox");
  }
  mailMessage(id: number) {
    return this.http.request<MailMessage>("GET", `/api/mail/inbox/${id}`);
  }
  cancelPendingShare(reportId: number, grantId: number) {
    return this.http.request<{ ok: boolean }>("DELETE", `/api/reports/${reportId}/pending/${grantId}`);
  }
  // ---- yönetim (sistem yöneticisi)
  mailConfig() {
    return this.http.request<MailConfigView>("GET", "/api/admin/mail");
  }
  saveMailConfig(cfg: MailConfigInput) {
    return this.http.request<MailConfigView>("PUT", "/api/admin/mail", cfg);
  }
  testMailConfig(cfg: MailConfigInput, to: string | null) {
    return this.http.request<MailSendResult>("POST", "/api/admin/mail/test", { ...cfg, to });
  }
  createUser(email: string, name: string, password: string) {
    return this.http.request<WebUser>("POST", "/api/admin/users", { email, name, password });
  }
  deleteUser(userId: number) {
    return this.http.request<{ ok: boolean }>("DELETE", `/api/admin/users/${userId}`);
  }
  adminUsers() {
    return this.http.request<AdminUsers>("GET", "/api/admin/users");
  }
  grant(emails: string[], workspaceId: number, role: WorkspaceRole, message: string | null, notify: boolean) {
    return this.http.request<{ results: GrantResult[]; mail_mode: MailMode }>("POST", "/api/admin/users/grant", {
      emails, workspace_id: workspaceId, role, message, notify,
    });
  }
  setMemberRole(userId: number, workspaceId: number, role: WorkspaceRole) {
    return this.http.request<{ ok: boolean }>("PUT", `/api/admin/users/${userId}/workspaces/${workspaceId}`, { role });
  }
  removeMember(userId: number, workspaceId: number) {
    return this.http.request<{ ok: boolean }>("DELETE", `/api/admin/users/${userId}/workspaces/${workspaceId}`);
  }
  setSystemAdmin(userId: number, isAdmin: boolean) {
    return this.http.request<{ ok: boolean }>("PUT", `/api/admin/users/${userId}/admin`, { is_admin: isAdmin });
  }
  resendInvitation(id: number) {
    return this.http.request<MailSendResult>("POST", `/api/admin/invitations/${id}/resend`);
  }
  revokeInvitation(id: number) {
    return this.http.request<{ ok: boolean }>("DELETE", `/api/admin/invitations/${id}`);
  }
  // ---- Veri Merkezi (sistem yöneticisi)
  dataCenter() {
    return this.http.request<DataCenterOverview>("GET", "/api/admin/data-center");
  }
  createCollectionKey(name: string, expiresInDays: number) {
    return this.http.request<DataCenterNewKey>("POST", "/api/admin/data-center/keys", { name, expires_in_days: expiresInDays });
  }
  revokeCollectionKey(id: string) {
    return this.http.request<{ ok: boolean }>("DELETE", `/api/admin/data-center/keys/${id}`);
  }
  /** Kısa ömürlü indirme bağlantısı; tarayıcı dosyayı belleğe almadan indirir */
  collectedFileDownload(id: string) {
    return this.http.request<{ url: string; filename: string }>("POST", `/api/admin/data-center/files/${id}/download`, {});
  }
  deleteCollectedFile(id: string) {
    return this.http.request<{ ok: boolean }>("DELETE", `/api/admin/data-center/files/${id}`);
  }
  // ---- davet (oturumsuz)
  invitation(token: string) {
    return this.http.request<InvitationInfo>("GET", `/api/invitations/${encodeURIComponent(token)}`);
  }
  acceptInvitation(token: string, name: string, password: string) {
    return this.http.request<{ token: string; user: WebUser }>(
      "POST", `/api/invitations/${encodeURIComponent(token)}/accept`, { name, password });
  }
}
