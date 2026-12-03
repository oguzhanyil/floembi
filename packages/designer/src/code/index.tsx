import { lazy, Suspense, type Ref } from "react";
import type { ModelTable, PythonCapability } from "@floem/client";

const Monaco = lazy(() => import("./Monaco"));
export type Dialect = "source" | "prepare" | "expert" | "fdx" | "rls" | "python";
export interface SchemaTable { name: string; columns: string[]; measures?: string[] }
export function modelSchema(tables: ModelTable[]): SchemaTable[] {
  return tables.map(t => ({name:t.ad, columns:t.sutunlar.map(c => c.ad), measures:t.olculer.map(m => m.ad)}));
}
export interface EditorHandle { getRunnableText(): string; focus(): void }
export interface Diagnostic { message: string; start?: number | null; end?: number | null; line?: number; column?: number }
export function messageDiagnostics(message: string): Diagnostic[] {
  const location = /satır\s+(\d+),?\s*sütun\s+(\d+)/i.exec(message);
  return location ? [{message, line:Number(location[1]), column:Number(location[2])}] : [];
}
export interface EditorProps {
  dialect: Dialect;
  operations?: PythonCapability["operations"];
  schema?: SchemaTable[];
  table?: string;
  scope: string;
  label: string;
  value: string;
  onChange(value: string): void;
  onPreview(): void;
  diagnostics?: Diagnostic[];
  readOnly?: boolean;
  compact?: boolean;
  autoFocus?: boolean;
  height?: number | string;
  onSave?(): void;
  onCancel?(): void;
  handle?: Ref<EditorHandle>;
}
export function CodeEditor(props: EditorProps) {
  return <Suspense fallback={<div role="status" style={{height:props.height}}>Editör yükleniyor…</div>}>
    <Monaco key={JSON.stringify([props.scope, props.dialect])} {...props} />
  </Suspense>;
}
