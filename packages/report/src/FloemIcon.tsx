import sprite from "../../../branding/Floem-Arayuz-Ikonlari/floem-ui.svg?raw";
import mapping from "../../../branding/Floem-Arayuz-Ikonlari/ekran-eslemeleri.json";

export const iconMap = mapping;

// Yerel sprite her belgeye bir kez eklenir. Electron file: görünümünde de aynı belgeye başvurulur.
export function FloemIconSprite() {
  return <span aria-hidden="true" style={{position:"absolute",width:0,height:0,overflow:"hidden",pointerEvents:"none"}} dangerouslySetInnerHTML={{__html:sprite}}/>;
}

export function FloemIcon({name,size=18,className}:{name:string;size?:number;className?:string}) {
  return <svg className={className} aria-hidden="true" focusable="false" width={size} height={size} viewBox="0 0 24 24"
    style={{verticalAlign:"middle",flexShrink:0}}><use href={"#fl-"+name}/></svg>;
}
