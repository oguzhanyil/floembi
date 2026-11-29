import type { ButtonHTMLAttributes } from "react";
import { uiconPaths } from "./uiconPaths";

type IconName = keyof typeof uiconPaths;

export function ToolIcon({ icon }: { icon: IconName }) {
  return <svg width="18" height="18" viewBox="0 0 300 300" fill="currentColor" aria-hidden="true">
    <path transform="translate(0 300) scale(1 -1)" d={uiconPaths[icon]} />
  </svg>;
}

export function ToolButton({ icon, label, className = "", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {
  icon: IconName;
  label: string;
}) {
  return <button type="button" className={`tool-icon ${className}`} title={label} aria-label={label} {...props}>
    <ToolIcon icon={icon} />
  </button>;
}
