import type { ModelColumn } from "@floem/client";
import { FloemIcon } from "@floem/report/src/FloemIcon";

export const KeyIcon = () => <FloemIcon size={16} name="key" className="ico ico-key"/>;
export const SigmaIcon = () => <FloemIcon size={16} name="aggregate" className="ico ico-aggregate"/>;
export const CalendarIcon = () => <FloemIcon size={16} name="date" className="ico ico-date"/>;
export const TextIcon = () => <FloemIcon size={16} name="text-field" className="ico ico-text-field"/>;
export const NumberIcon = () => <FloemIcon size={16} name="numeric" className="ico ico-numeric"/>;
export const BoolIcon = () => <FloemIcon size={16} name="boolean" className="ico ico-boolean"/>;
export const CalcIcon = () => <FloemIcon size={16} name="measure" className="ico ico-measure"/>;
export const HiddenIcon = () => <FloemIcon size={16} name="hidden" className="ico ico-hidden"/>;
export const TableIcon = () => <FloemIcon size={16} name="table" className="ico ico-table"/>;
export const DateTableIcon = () => <FloemIcon size={16} name="date-table" className="ico ico-date-table"/>;

const isNumeric = (t: ModelColumn["tip"]) => t === "int32" || t === "int64" || t === "decimal" || t === "double";

/** Sütun tipi simgesi: Σ toplanabilen sayı, # özetlenmeyen sayı, takvim tarih, T metin. */
export function ColumnTypeIcon({ c }: { c: ModelColumn }) {
  if (isNumeric(c.tip) && (c.ozet ?? "sum") !== "none") return <SigmaIcon />;
  if (isNumeric(c.tip)) return <NumberIcon />;
  if (c.tip === "date" || c.tip === "datetime") return <CalendarIcon />;
  if (c.tip === "bool") return <BoolIcon />;
  return <TextIcon />;
}
