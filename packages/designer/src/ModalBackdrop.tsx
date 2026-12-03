import { useLayoutEffect, useRef, type HTMLAttributes, type KeyboardEvent } from "react";

const interactive = 'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])';

export function ModalBackdrop({ children, ...props }: HTMLAttributes<HTMLDivElement>) {
  const layer = useRef<HTMLDivElement>(null);
  const opener = useRef(document.activeElement);
  useLayoutEffect(() => {
    const node = layer.current;
    if (node && !node.contains(document.activeElement)) {
      const first = Array.from(node.querySelectorAll<HTMLElement>(interactive)).find(el => el.getClientRects().length);
      (first ?? node).focus({ preventScroll: true });
    }
    const target = opener.current;
    return () => { if (target instanceof HTMLElement && target.isConnected) target.focus({ preventScroll: true }); };
  }, []);
  function trapTab(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "Tab" || event.ctrlKey || event.altKey || event.metaKey) return;
    const node = event.currentTarget;
    if ((event.target as HTMLElement).closest(".modal-backdrop") !== node) return;
    const elements = Array.from(node.querySelectorAll<HTMLElement>(interactive)).filter(el => el.tabIndex >= 0 && el.getClientRects().length);
    const next = event.shiftKey ? elements.at(-1) : elements[0];
    const boundary = event.shiftKey ? elements[0] : elements.at(-1);
    if (!next || document.activeElement === boundary || document.activeElement === node) {
      event.preventDefault();
      (next ?? node).focus();
    }
  }
  return <div {...props} ref={layer} tabIndex={-1} onKeyDownCapture={trapTab}>{children}</div>;
}
