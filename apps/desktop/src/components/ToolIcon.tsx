import type { ButtonHTMLAttributes } from "react";
import { FloemIcon, iconMap } from "@floem/report/src/FloemIcon";
const tools = iconMap["Desktop · ToolIcon"];
type IconName = keyof typeof tools;
export function ToolIcon({icon}:{icon:IconName}) { return <FloemIcon name={tools[icon]}/>; }

export function ToolButton({ icon, label, className = "", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {
  icon: IconName;
  label: string;
}) {
  return <button type="button" className={`tool-icon ${className}`} title={label} aria-label={label} {...props}>
    <ToolIcon icon={icon} />
  </button>;
}
