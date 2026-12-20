import type {
  ExpressionCheck, FieldRef, FilterRef, ForecastExperiment, ForecastSettings, ModelOp, ReportPage, ScenarioDefinition, ValueRef, Visual,
  VisualQuery, VisualResult,
} from "./index";

/** Floem.ai yerel model durumu. unconfigured: bu sunucuda/bilgisayarda model kurulu değil. */
export interface AiStatus {
  state: "unconfigured" | "off" | "starting" | "ready" | "failed";
  model: string; device: string; message: string;
}

export interface AiPlanInput {
  text: string;
  /** auto: soru → yanıt, uygulama isteği → uygulama, boş sayfa veya "yeni sayfa" isteği sayfa üretir, diğerleri
   *  açık sayfayı düzenler · ask: modelden soru (sayılar motordan) · suggest: seçili görsel için seçenekler ·
   *  app: giriş sayfası, menü kartları ve bölüm sayfalarıyla uygulama · scenario: varsayım senaryosu (öneri ve onaylı) */
  mode: "auto" | "ask" | "new" | "edit" | "suggest" | "app" | "scenario";
  page: ReportPage;
  /** Rapordaki uygulamanın giriş sayfası ve menü kartlarının açtığı bölüm sayfaları (uygulama varsa) */
  app_page?: ReportPage | null;
  pages?: ReportPage[];
  page_ids: string[];
  /** Rapordaki bütün görsel kimlikleri; yeni kimlikler bunlarla çakışmaz */
  ids: string[];
  selected?: string | null;
  /** Rapordaki senaryo kimlikleri; yeni senaryonun kimliği bunlarla çakışmaz */
  scenario_ids?: string[];
}

/** Seçili görsel için bir tür ve alan seçeneği; page açık sayfanın bu seçenek uygulanmış hâlidir. */
export interface AiVisualOption {
  label: string; type: string; reason: string; changes: string[];
  page: { id: string; name: string; height: number; width?: number; visuals: Visual[] };
}

/** Soru yanıtındaki tek değer: değer, önceki dönem ve değişim (KPI). Metinler Türkçe biçimlenmiş gelir. */
export interface AiAnswerKpi {
  label: string; value: string;
  previous?: string; previous_label?: string | null; change?: string; direction?: "up" | "down" | "flat" | null;
}

/** A4 soru yanıtı. Sayılar semantik motordan gelir; metni Floem şablonla yazar, model sayı yazmaz. */
export interface AiAnswer {
  title: string;
  period: string;
  previous: string | null;
  comparison: "yok" | "onceki_donem" | "gecen_yil";
  filters: string[];
  kpis: AiAnswerKpi[];
  table: { columns: string[]; rows: string[][]; total: string[]; group_count: number; truncated: boolean } | null;
  notes: string[];
}

/** A5 uygulama taslağının özeti: bölümler, ölçüleri ve kırılımları; status bölümün bu öneride ne olacağıdır. */
export interface AiAppSection {
  title: string; description: string; measures: string[]; breakdowns: string[]; page_id: string;
  status: "yeni" | "aynı" | "yeniden adlandırıldı";
}
export interface AiApp {
  name: string; description: string; sections: AiAppSection[]; removed: { title: string; page_id: string }[];
}

/** A6 senaryo taslağının özeti: varsayımlar (istekteki değer ve aralık) ve çıktı ölçülerinin formülleri. */
export interface AiScenario {
  name: string; description: string; company: string; table: string; folder: string;
  assumptions: { label: string; measure: string; unit: "%" | "sayı"; value: number; minimum: number; maximum: number; step: number }[];
  outputs: { label: string; measure: string; expression: string }[];
  submit_roles: ("admin" | "member" | "contributor" | "viewer")[];
}

type AiPage = { id: string; name: string; height: number; width?: number; backgroundColor?: string; visuals: Visual[] };

export interface AiPlanResult {
  kind: "page" | "edit" | "question" | "suggest" | "answer" | "app" | "scenario";
  mode: "new" | "edit" | "suggest" | "ask" | "app" | "scenario";
  options?: AiVisualOption[];
  /** kind=answer: yanıt; page varsa yanıt görselleri açık sayfaya eklenebilir (insert=update) */
  answer?: AiAnswer;
  message: string;
  warnings: string[];
  changes?: string[];
  page_id: string;
  /** replace: boş açık sayfayı doldurur · append: yeni sayfa ekler · update: açık sayfayı değiştirir ·
   *  app: pages eklenir veya değişir, remove_pages kaldırılır, app_order sırası giriş sayfasının yerinde blok olur */
  insert?: "replace" | "append" | "update" | "app";
  page?: AiPage;
  /** kind=app */
  app?: AiApp;
  pages?: AiPage[];
  remove_pages?: string[];
  app_order?: string[];
  /** kind=scenario: önce modele eklenecek ölçüler, sonra rapora eklenecek senaryo tanımı; undo_ops ölçüleri siler */
  model_ops?: ModelOp[];
  undo_ops?: ModelOp[];
  scenario?: ScenarioDefinition;
  scenario_view?: AiScenario;
  model: string;
  timing?: { seconds: number; output_tokens?: number; prompt_tokens?: number };
}

export interface AiMeasureInput {
  text: string;
  /** Ölçünün konacağı tablo (düzenleyicide seçili tablo) */
  table?: string | null;
  /** Düzenlenen ölçünün adı; yeni ölçüde boş */
  name?: string | null;
  /** Editördeki güncel ifade */
  expression?: string | null;
  /** Web: model taslağı revizyonu */
  revision?: number;
}

export interface AiMeasureResult {
  kind: "measure" | "question";
  message: string;
  warnings: string[];
  measure?: { name: string; table: string; expression: string; format: string | null; description: string | null };
  /** Derleyici denetimi; false ise ifade düzenleyicide düzeltilmeli */
  valid?: boolean;
  errors?: { message: string; start: number | null; end: number | null }[];
  /** 2: ilk ifade derlenmedi, model bir kez düzeltti */
  attempts?: number;
  model: string;
  timing?: { seconds: number; output_tokens?: number; prompt_tokens?: number; rounds?: number };
}

/** Tasarımcının Floem.ai bağdaştırıcısı: web'de taslak ucu, Desktop'ta yerel servis. */
export interface DesignerAssistant {
  status(): Promise<AiStatus>;
  warm(): Promise<AiStatus>;
  plan(input: AiPlanInput, signal?: AbortSignal): Promise<AiPlanResult>;
  /** Senaryo ölçülerini modele yazar (Desktop). Verilmezse senaryo önerisi uygulanamaz. */
  applyModel?(ops: ModelOp[]): Promise<void>;
}

export interface ReportSelection {
  pageId: string; visualId?: string; filters: FilterRef[]; group: FieldRef[]; values: ValueRef[];
}

export interface AssistantPlanInput {
  text: string;
  model_id?: number;
  report_id?: number;
  prepared_id?: string;
  version?: number;
  table?: string;
  filters?: FilterRef[];
  group?: FieldRef[];
  period?: FieldRef;
  values?: ValueRef[];
}

export type AssistantPlan = {title: string; message: string; provider: string} & (
  | {intent: "analyze"; query: VisualQuery; revision: string; kind: "column" | "table"; analysis?: "regional_change"}
  | {intent: "forecast"; settings: ForecastSettings}
  | {intent: "clarify"}
);

type DraftResult = {id: string; revision: number; page_id: string};
type VisualArgs = {draft_id: string; revision: number; page_id: string; model_id: number; expected_revision: string;
  visual_id?: string; kind: "table" | "column" | "line" | "bar" | "card"; title: string;
  group: FieldRef[]; values: ValueRef[]; filters: FilterRef[]};

export interface AssistantOperations {
  "semantic.query": [{model_id: number; report_id?: number; expected_revision: string; query: VisualQuery}, VisualResult & {revision: string; query: VisualQuery}];
  "draft.create": [{model_id: number; name: string}, DraftResult];
  "draft.open": [{report_id: number}, DraftResult];
  "draft.page": [{draft_id: string; revision: number; name: string}, DraftResult];
  "draft.visual": [VisualArgs, DraftResult & {visual_id: string}];
  "draft.publish": [{draft_id: string; revision: number}, {report_id: number; version: number}];
  "forecast.create": [ForecastSettings, {id: string}];
  "forecast.train": [{experiment_id: string}, {id: string}];
  "forecast.status": [{experiment_id: string}, ForecastExperiment];
  "forecast.cancel": [{experiment_id: string}, {id: string}];
  "forecast.publish": [{experiment_id: string; model: string; name: string}, {prepared_id: string; version: number}];
  "model.validate": [{draft_id: string; revision: number; expression: string; row_table?: string}, ExpressionCheck];
}
