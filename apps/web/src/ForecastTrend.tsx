import type { ForecastPreview } from "@floem/client";

export function ForecastTrend({preview, dates, values, unit}:{preview:ForecastPreview;dates:string[];values:number[];unit:string}) {
  // Önizleme, boş dönem örnekleriyle son sekiz dönemi taşır. Eksik gözlem çizgiyi keser.
  const history = preview.samples.slice(-8);
  if (!history.some(p=>p.actual!==null) || !dates.length || !values.length) return null;
  const observations=history.flatMap(p=>p.actual===null?[]:[p.actual]);
  const min=Math.min(...observations,...values), max=Math.max(...observations,...values);
  const start=Date.parse(history[0].date), end=Date.parse(dates[dates.length-1]);
  const x=(d:string)=>56 + (Date.parse(d)-start)/Math.max(1,end-start)*600;
  const y=(v:number)=>132-(max === min ? 0.5 : (v-min)/(max-min))*106;
  let move=true;
  const past=history.map(p=>{
    if(p.actual===null){move=true;return "";}
    const segment=(move?"M":"L")+x(p.date)+" "+y(p.actual);move=false;return segment;
  }).join(" ");
  const split=(x(preview.end)+x(dates[0]))/2;
  return <figure className="forecast-trend"><figcaption>{unit} · Gerçekleşen ve tahmin</figcaption>
    <svg viewBox="0 0 680 162" role="img" aria-label={unit+" için son gözlemler ve gelecek dönem tahmini"}>
      {[min,...(max!==min?[max]:[])].map(n=><g key={n}><line x1={56} x2={656} y1={y(n)} y2={y(n)} stroke="var(--border)"/>
        <text x={50} y={y(n)+4} textAnchor="end">{Intl.NumberFormat("tr",{notation:"compact"}).format(n)}</text></g>)}
      <line x1={split} x2={split} y1={10} y2={140} stroke="var(--muted)" strokeDasharray="3 4"/>
      <path d={past} stroke="currentColor" strokeWidth={2.5} fill="none"/>
      {history.map(p=>p.actual!==null && <circle key={p.date} cx={x(p.date)} cy={y(p.actual)} r={2.5} fill="currentColor"/>)}
      <polyline points={dates.map((d,i)=>x(d)+","+y(values[i])).join(" ")} stroke="var(--accent)" strokeWidth={3} strokeDasharray="6 4" fill="none"/>
      {dates.map((d,i)=><circle key={d} cx={x(d)} cy={y(values[i])} r={2.5} fill="var(--accent)"/>)}
      <text x={56} y={156}>{history[0].date}</text><text x={656} y={156} textAnchor="end">{dates.at(-1)}</text>
    </svg><small>Geçmiş · {history.length} dönemlik önizleme örneği. Kesikli çizgi · tahmin.</small></figure>;
}
