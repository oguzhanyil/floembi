import assert from "node:assert/strict";

export async function testVisualConsistency({ call, evaluate, waitFor }) {
  await waitFor('window.setTestMode');
  await evaluate('window.setTestMode("visual-consistency")');
  await waitFor('window.readChart?.("category")?.series?.length && window.readChart("funnel")?.series?.length');
  const query = {type:"combo",group:[{table:"Muhatap",column:"Ad"}],values:[{measure:"Net"}],target:[{measure:"Pay"}],filters:[],format:{}};
  assert.equal(await evaluate(`window.buildTestQuery(${JSON.stringify(query)}, []).order_by ?? null`), null);
  query.format.categoryOrder = "value";
  assert.deepEqual(await evaluate(`window.buildTestQuery(${JSON.stringify(query)}, []).order_by`), [{index:1,desc:true}]);
  assert.deepEqual(await evaluate('window.readChart("category").series[0].data.map(d=>d.value)'), [null, 0, 42]);
  for (const id of ["treemap", "funnel"]) assert.equal(await evaluate(`window.readChart("${id}").series[0].label.show`), true);
  await evaluate('window.setChartFormat({dataLabels:false,legend:"bottom"})');
  await waitFor('window.readChart("scatter").legend[0].bottom === 0 && window.readChart("treemap").series[0].label.show === false && window.readChart("funnel").series[0].label.show === false');
  await evaluate('window.setChartFormat({dataLabels:true,legend:"right"})');
  await waitFor('window.readChart("scatter").legend[0].orient === "vertical" && window.readChart("scatter").series[0].label.show === true');
  await evaluate('window.setChartFormat({legend:"none"})');
  await waitFor('window.readChart("scatter").legend[0].show === false');
  const row = 'document.querySelector(".v-mc-row[role=button]")';
  await evaluate(`${row}.focus()`);
  await call("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 });
  await call("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 });
  await waitFor(`${row}.getAttribute("aria-pressed")==="true"`);
  await evaluate(`(() => {
    const search = document.querySelector('[aria-label="Dilimleyici değerlerinde ara"]');
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(search, 'bulunamadı');
    search.dispatchEvent(new Event('input', {bubbles:true}));
  })()`);
  await waitFor('document.querySelector(".v-slicer-list [role=status]")?.textContent === "Eşleşen değer yok."');
  await evaluate(`(() => {
    const lower = document.querySelector("#text-range input");
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(lower, "B02");
    lower.dispatchEvent(new Event("input", {bubbles:true}));
  })()`);
  await waitFor('document.querySelector("#text-range output").textContent === JSON.stringify(["B02",null])');
  const status = 'document.querySelector(".v-kpi-status")';
  assert.equal(await evaluate(`${status}.title`), "Hedefe eşit");
  assert(await evaluate(`${status}.classList.contains("good")`), "Düşük değerin iyi olduğu KPI, hedefe eşitken iyi olmalı");
  await evaluate('window.setTestKpi([-1,0])');
  await waitFor(`${status}.title === "Hedefin altında" && ${status}.classList.contains("good")`);
  assert.equal(await evaluate('document.querySelector(".v-kpi-target").textContent.includes("%")'), false);
  const gaugeTooltip = 'window.readChart("gauge").tooltip[0].formatter()';
  assert.doesNotMatch(await evaluate(gaugeTooltip), /Gerçekleşme/);
  assert.equal(await evaluate('window.readChart("gauge").series[0].detail.color'), "#fafafa");
  await evaluate('window.setTestKpi([30,20])');
  await waitFor(`${status}.classList.contains("bad") && ${status}.title === "Hedefin üstünde"`);
  assert.match(await evaluate(gaugeTooltip), /Gerçekleşme/);
  const tooltip = await evaluate(`window.tooltipBox("Satış & maliyet",[{name:"A",value:"1",color:"not-a-color"},{name:"B",value:"2",color:"#abcdef"}])`);
  assert.match(tooltip, /Satış &amp; maliyet/);
  assert.doesNotMatch(tooltip, /not-a-color/);
  assert.match(tooltip, /background-color:#abcdef/);
  for (const agg of ["sum", "avg", "count", "distinctcount", "min", "max", "named"]) {
    const additive = agg === "sum" || agg === "count";
    const ref = agg === "named" ? { measure: "Net marj" } : { table: "T", column: "N", agg };
    await evaluate(`window.setTestMeasure(${JSON.stringify(ref)})`);
    await waitFor(`window.readChart("groups")?.series?.length === 8 && document.querySelectorAll(".v-chart-scope").length === ${additive ? 0 : 4}`);
    for (const id of ["groups", "parts", "pie", "donut"]) {
      const values = await evaluate(id === "groups"
        ? 'window.readChart("groups").series.map(s=>[s.name,s.data[0].value])'
        : `window.readChart("${id}").series[0].data.map(d=>[d.name,d.value])`);
      assert.equal(values.length, 8);
      if (additive) {
        assert.match(values[7][0], /^Diğer/);
        assert.equal(values[7][1], 6);
      } else {
        assert.deepEqual(values[7], ["Grup 3", 3]);
        assert.match(await evaluate(`document.querySelector("#${id} .v-chart-scope").textContent`), /10 gruptan ilk 8/);
      }
    }
  }
  console.log("PASS: Grafiklerde NULL/sıfır, ölçüye göre Diğer/kapsam, etiket ve gösterge, KPI hedefleri, klavye ile kart seçimi ve dilimleyici araması.");
}
