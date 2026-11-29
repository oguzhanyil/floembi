import { useEffect, useId, useRef, useState } from "react";

type Design = { id: string; name: string };
const searchable = (s: string) => s.toLocaleLowerCase("tr").normalize("NFD").replace(/\p{M}/gu, "").replaceAll("ı", "i");

export function DesignPicker({ designs, value, onChange }: {
  designs: Design[]; value: string; onChange(id: string): void;
}) {
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState("");
  const activeRow = useRef<HTMLLIElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const current = designs.find(d => d.id === value);
  const matches = designs.filter(d => searchable(d.name).includes(searchable(query.trim())));
  const index = Math.max(0, matches.findIndex(d => d.id === cursor));
  function show() {
    setQuery("");
    setCursor(value);
    setOpen(true);
  }
  function pick(d: Design) {
    setOpen(false);
    onChange(d.id);
    requestAnimationFrame(() => {
      if (document.activeElement === input.current) input.current?.select();
    });
  }
  useEffect(() => {
    if (open) activeRow.current?.scrollIntoView({ block: "nearest" });
  }, [open, index, query]);
  return <div className="design-picker">
    <input ref={input} role="combobox" aria-label="Belge tasarımı" aria-expanded={open} aria-controls={listId}
      aria-autocomplete="list" aria-activedescendant={open && matches.length ? listId + "-" + index : undefined}
      title={current?.name} placeholder="Tasarım ara…" value={open ? query : current?.name ?? ""}
      onClick={() => { if (!open) show(); }} onBlur={() => setOpen(false)}
      onChange={e => { setQuery(e.target.value); setCursor(""); setOpen(true); }}
      onFocus={e => e.currentTarget.select()}
      onKeyDown={e => {
        if (e.nativeEvent.isComposing) return;
        if (e.key === "Escape") { setOpen(false); e.currentTarget.select(); }
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          if (!open) show();
          else if (matches.length) setCursor(matches[Math.min(matches.length - 1, Math.max(0, index + (e.key === "ArrowDown" ? 1 : -1)))].id);
        }
        if (e.key === "Enter") {
          e.preventDefault();
          if (!open) show();
          else if (matches[index]) pick(matches[index]);
        }
      }} />
    <span aria-hidden="true" className="design-picker-arrow">▾</span>
    <div className="design-picker-popup" hidden={!open}>
      <ul role="listbox" id={listId} aria-label="Belge tasarımları">
        {matches.map((d, i) => <li role="option" key={d.id} data-design={d.id}
          id={listId + "-" + i} ref={i === index ? activeRow : undefined}
          aria-selected={d.id === value} className={i === index ? "highlighted" : undefined}
          onMouseDown={e => e.preventDefault()} onClick={() => pick(d)}>{d.name}</li>)}
      </ul>
      {!matches.length && <span role="status">Eşleşen tasarım yok.</span>}
    </div>
  </div>;
}
