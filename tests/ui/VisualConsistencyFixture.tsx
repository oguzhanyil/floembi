import { useState } from "react";
import { getInstanceByDom } from "echarts/core";
import type { ValueRef, VisualFormat, VisualResult, VisualState } from "@floem/client";
import { CategoryChart, FunnelVisual, GaugeVisual, KpiVisual, MultiCard, PieChartVisual, ScatterVisual, Slicer, tooltipBox, TreemapVisual, VISUAL_DEFS } from "@floem/report";
import { buildQuery } from "../../packages/report/src/useVisualData";

const categories: VisualResult = {
  columns: [{ name: "Ay", kind: "group", type: "string" }, { name: "Bölge", kind: "group", type: "string" }, { name: "Satış", kind: "value", type: "double" }],
  rows: [["Ocak", "Ege", null], ["Şubat", "Ege", 0], ["Mart", "Ege", 42]], truncated: false,
};
const amounts: VisualResult = { columns: [categories.columns[0], categories.columns[2]], rows: [["Ocak", 20], ["Şubat", 30]], truncated: false };
const scatter: VisualResult = { ...categories, columns: [...categories.columns, { name: "Maliyet", kind: "value", type: "double" }], rows: [["Ocak", "Ege", 5, 10]] };
const slicer: VisualResult = { columns: [categories.columns[0]], rows: Array.from({ length: 9 }, (_, i) => [String(i)]), truncated: false };
const manyGroups: VisualResult = { ...amounts, rows: Array.from({ length: 10 }, (_, i) => [`Grup ${10-i}`, 10-i]) };
const manySeries: VisualResult = { ...categories, rows: manyGroups.rows.map(r => ["Ocak", ...r]) };

export function VisualConsistencyFixture() {
  const [format, setFormat] = useState<VisualFormat>({});
  const [kpi, setKpi] = useState([20, 20]);
  const [measure, setMeasure] = useState<ValueRef>();
  const [range, setRange] = useState<VisualState>({});
  const metric: VisualResult = { columns: [categories.columns[2], { name: "Hedef", kind: "value", type: "double" }], rows: [kpi], truncated: false };
  const [selected, select] = useState<string | number | boolean | null>();
  Object.assign(window, { setChartFormat: setFormat, setTestKpi: setKpi, setTestMeasure: setMeasure, tooltipBox, buildTestQuery: buildQuery, readChart: (id: string) => {
    const el = document.querySelector<HTMLElement>(`#${id} .v-echart`);
    return el ? getInstanceByDom(el)?.getOption() : null;
  } });
  return <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 340px)", gridAutoRows: 180 }}>
    <section id="category"><CategoryChart result={categories} format={format} def={VISUAL_DEFS.line} hasLegend /></section>
    <section id="scatter"><ScatterVisual result={scatter} format={format} hasLegend /></section>
    <section id="treemap"><TreemapVisual result={amounts} format={format} /></section>
    <section id="funnel"><FunnelVisual result={amounts} format={format} /></section>
    <section><MultiCard result={amounts} format={format} selected={selected} onSelect={select} /></section>
    <section><Slicer result={slicer} format={{}} state={{}} onState={() => {}} /></section>
    <section id="text-range"><Slicer result={{ columns: [
      { name: "En düşük kod", kind: "value", type: "string" }, { name: "En yüksek kod", kind: "value", type: "string" },
    ], rows: [["A01", "Z80"]], truncated: false }} format={{ slicerStyle: "range" }} state={range} onState={setRange} />
      <output>{JSON.stringify(range.range ?? [])}</output></section>
    <section><KpiVisual result={metric} format={{ higherIsBetter: false }} /></section>
    <section id="gauge"><GaugeVisual result={metric} format={{ color: "#fafafa" }} hasTarget hasMax={false} /></section>
    {measure && <>
      <section id="groups"><CategoryChart result={manySeries} format={{}} def={VISUAL_DEFS.column} hasLegend measure={measure}/></section>
      <section id="parts"><TreemapVisual result={manyGroups} format={{}} measure={measure}/></section>
      <section id="pie"><PieChartVisual result={manyGroups} format={{}} donut={false} measure={measure}/></section>
      <section id="donut"><PieChartVisual result={manyGroups} format={{}} donut measure={measure}/></section>
    </>}
  </div>;
}
