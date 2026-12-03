import type {
  ExpressionCheck, FieldRef, FilterRef, ForecastExperiment, ForecastSettings, ValueRef, VisualQuery, VisualResult,
} from "./index";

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
