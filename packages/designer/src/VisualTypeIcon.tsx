import { FloemIcon, iconMap } from "@floem/report/src/FloemIcon";
import type { VisualType } from "@floem/client";

export function VisualTypeIcon({type}:{type:VisualType}) {
  return <FloemIcon className="visual-type-icon" size={24} name={iconMap["Ortak tasarımcı · VisualType ve reportUtils"][type]}/>;
}
