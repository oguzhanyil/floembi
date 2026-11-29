const paths = {
  expand: "m5 9 7 7 7-7",
  collapse: "m5 15 7-7 7 7",
  expandAll: "m5 5 7 6 7-6M5 13l7 6 7-6",
  collapseAll: "m5 11 7-6 7 6M5 19l7-6 7 6",
  gridSearch: "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0zm-2 5 6 6",
  gridFilters: "M3 4h18l-7 8v7l-4 2v-9z",
  gridSorting: "M7 4v16m-4-4 4 4 4-4M17 20V4m-4 4 4-4 4 4",
  gridColumnChooser: "M3 5h18v14H3zM9 5v14m6-14v14",
  gridFitColumns: "M2 5v14m20-14v14M5 12h14m-10-4-4 4 4 4m6-8 4 4-4 4",
  gridRowCount: "M8 3 5 21M16 3l-3 18M3 9h17M2 15h17",
  gridPinFirstColumn: "M4 3v18m7-17h8l-2 5 3 4v1H9v-1l4-4zm4 10v7",
  gridPagination: "m7 8-4 4 4 4m10-8 4 4-4 4M12 7v10",
  showTotals: "M18 4H6l7 8-7 8h12",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
  refresh: "M20 5v6h-6m6 0a8 8 0 1 0-1 7",
} as const;

export function GridIcon({ name }: { name: keyof typeof paths }) {
  return <svg aria-hidden="true" focusable="false" width="16" height="16" viewBox="0 0 24 24"
    fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"
    style={{ verticalAlign: "middle" }}><path d={paths[name]} /></svg>;
}

export type GridOption = Extract<keyof typeof paths, `grid${string}` | "showTotals">;

export function GridOptionButton({ option, label, active, onToggle }: {
  option: GridOption; label: string; active: boolean; onToggle: () => void;
}) {
  return <button type="button" className="grid-option-button" aria-label={label} title={label}
    aria-pressed={active} onClick={onToggle}><GridIcon name={option} /></button>;
}
