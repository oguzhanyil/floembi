import { useEffect, useId, useRef, useState, type MouseEvent } from "react";
import { FloemIcon } from "@floem/report/src/FloemIcon";
import "./studio-navigation.css";

const icons = {apps:"apps",report:"report",dataset:"dataset",document:"document",workspace:"workspace",home:"home",inbox:"inbox",model:"model",settings:"mail-settings",sql:"sql",table:"table",users:"users"};
export interface StudioNavItem {
  id: string;
  label: string;
  icon: keyof typeof icons;
  group?: string;
  href?: string;
  current: boolean;
}
interface Props {
  items: StudioNavItem[];
  label: string;
  storageKey: string;
  onSelect: (id: string) => void;
}
export function StudioNavigation({ items, label, storageKey, onSelect }: Props) {
  const [compact, setCompact] = useState(() => { try { return localStorage.getItem(storageKey) === "true"; } catch { return false; } });
  const [tip, setTip] = useState<{ text: string; x: number; y: number } | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const dialogId = useId();

  useEffect(() => {
    const wide = matchMedia("(min-width: 721px)");
    const resize = () => { if (wide.matches) dialog.current?.close(); setTip(null); };
    wide.addEventListener("change", resize);
    return () => wide.removeEventListener("change", resize);
  }, []);

  function toggle() {
    setTip(null);
    setCompact(!compact);
    try { localStorage.setItem(storageKey, String(!compact)); } catch { /* Oturumluk görünüm */ }
  }
  function select(event: MouseEvent, item: StudioNavItem) {
    if (item.href && (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0)) return;
    event.preventDefault();
    dialog.current?.close();
    setTip(null);
    onSelect(item.id);
  }
  function showTip(el: HTMLElement, text: string) {
    if (!compact) return;
    const box = el.getBoundingClientRect();
    setTip({ text, x: box.right + 8, y: box.top + box.height / 2 });
  }
  function list(inDrawer: boolean) {
    return items.map((item, index) => {
      const show = (el: HTMLElement) => {
        if (!inDrawer) showTip(el, item.label);
      };
      const props = { className: "studio-nav-item", title: item.label, "aria-label": item.label,
        "aria-current": item.current ? "page" as const : undefined,
        onFocus: (e: React.FocusEvent<HTMLElement>) => show(e.currentTarget), onBlur: () => setTip(null),
        onMouseEnter: (e: MouseEvent<HTMLElement>) => show(e.currentTarget), onMouseLeave: () => setTip(null),
        onClick: (e: MouseEvent) => select(e, item) };
      const contents = <><FloemIcon name={icons[item.icon]}/><span>{item.label}</span></>;
      return <div key={item.id}>
        {item.group && items[index-1]?.group !== item.group && <div className="studio-nav-group">{item.group}</div>}
        {item.href ? <a href={item.href} {...props}>{contents}</a> : <button type="button" {...props}>{contents}</button>}
      </div>;
    });
  }
  return <div className="studio-navigation" data-compact={compact}>
    <nav className="studio-nav-rail" aria-label={label} onScroll={() => setTip(null)}>
      <button type="button" className="studio-nav-item studio-nav-toggle" onClick={toggle}
        onFocus={e=>showTip(e.currentTarget,"Gezintiyi genişlet")} onBlur={()=>setTip(null)}
        onMouseEnter={e=>showTip(e.currentTarget,"Gezintiyi genişlet")} onMouseLeave={()=>setTip(null)}
        title={compact ? "Gezintiyi genişlet" : "Gezintiyi daralt"} aria-label={compact ? "Gezintiyi genişlet" : "Gezintiyi daralt"} aria-expanded={!compact}>
        {compact ? <FloemIcon name="expand"/> : <FloemIcon name="collapse"/>}<span>{label}</span>
      </button>{list(false)}
    </nav>
    {tip && <span className="studio-nav-tip" aria-hidden style={{ left: tip.x, top: tip.y }}>{tip.text}</span>}
    <button className="studio-mobile-menu" ref={trigger} aria-label="Gezintiyi aç" aria-haspopup="dialog"
      aria-controls={dialogId} onClick={() => { setDrawerOpen(true); dialog.current?.showModal(); }}><FloemIcon name="menu" size={20}/></button>
    <dialog className="studio-drawer" id={dialogId} ref={dialog} aria-label="Gezinti" onClose={() => { setDrawerOpen(false); trigger.current?.focus(); }}>
      <header><strong>{label}</strong><button aria-label="Gezintiyi kapat" autoFocus onClick={() => dialog.current?.close()}><FloemIcon name="close"/></button></header>
      {drawerOpen && <nav aria-label={label}>{list(true)}</nav>}
    </dialog>
  </div>;
}
