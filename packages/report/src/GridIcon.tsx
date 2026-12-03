import { FloemIcon, iconMap } from "./FloemIcon";
const paths = iconMap["Rapor · GridIcon"];
export function GridIcon({name}:{name:keyof typeof paths}) {return <FloemIcon name={paths[name]} size={16}/>;}

export type GridOption = Extract<keyof typeof paths, `grid${string}` | "showTotals">;

export function GridOptionButton({ option, label, active, onToggle }: {
  option: GridOption; label: string; active: boolean; onToggle: () => void;
}) {
  return <button type="button" className="grid-option-button" aria-label={label} title={label}
    aria-pressed={active} onClick={onToggle}><GridIcon name={option} /></button>;
}
