import assert from "node:assert/strict";

// Exercise the web hosts and their HTTP clients. Only the data source and the event stream are replaced.
function installPagedApi() {
  const originalFetch = window.fetch, OriginalEventSource = window.EventSource;
  const workspace = { id: 2, name: "Deneme" }, dataset = { id: 8, name: "Belgeler", version: 1 };
  const user = { id: 1, name: "Görüntüleyici", email: "reader@example.test" };
  const definition = { version: 1, pages: [], paginated: { reports: ["Teklif", "Fatura"].map(id => ({
    id, name: id, version: 1, params: [
      { label: "Belge no", field: "DocNum", key: true, kind: "number", op: "eq" },
      { label: "Şube", field: "Branch", kind: "text", op: "eq", default: "Ankara" },
    ],
  })) } };
  const roles = { role: "Viewer", role_label: "Görüntüleyici", rls_roles: ["Şube"] };
  const appItem = { id: 20, title: "Satış belgeleri", section: null, report_id: 11 };
  const published = { published_at: "2026-11-29T10:00:00Z", version: 1, ...roles };
  const json = (value, status = 200) => new Response(JSON.stringify(value), { status });
  let events, release;
  const state = window.pagedCase = {
    rows: [["Ankara", 99]], saved: [["Ankara", 99]], live: [], offline: false, queryError: false, itemReads: 0,
    notify() {
      events.dispatchEvent(new MessageEvent("dataset", { data: JSON.stringify({
        type: "dataset", dataset_id: dataset.id, version: ++dataset.version,
      }) }));
    },
    finish() { release(); },
    restore() {
      window.fetch = originalFetch;
      window.EventSource = OriginalEventSource;
      localStorage.removeItem("floem.session");
      delete window.pagedCase;
    },
  };
  window.EventSource = class extends EventTarget {
    constructor() { super(); events = this; }
    close() {}
  };
  localStorage.setItem("floem.session", JSON.stringify({ token: "fixture-only", user }));
  window.fetch = async (url, options) => {
    const path = new URL(url, location.origin).pathname;
    if (path === "/api/me") return json({ ...user, workspaces: [], is_admin: false });
    if (path === "/api/events/ticket") return json({ ticket: "fixture" });
    if (path === "/api/apps/2") return json({ id: 2, name: "Deneme", items: [appItem], workspace, ...published });
    if (path === "/api/reports/11" || path === "/api/apps/2/items/20") {
      state.itemReads++;
      return json(path.startsWith("/api/apps") ? { ...appItem, definition, dataset, ...roles } :
        { id: 11, name: "Deneme", definition, dataset, workspace, published_by: "Deneme", ...published });
    }
    if (!path.endsWith("/paginated/run")) return originalFetch(url, options);
    const body = JSON.parse(options.body);
    if (body.latest) {
      state.live.push({ path, body });
      if (state.queryError) return json({ error: { code: "paginated", message: "Sorgu çalıştırılamadı" } }, 400);
      if (!state.offline) {
        await new Promise(resolve => { release = resolve; });
        state.saved = state.rows.slice();
      }
    }
    const rows = state.saved.filter(([branch]) => branch === body.values["Şube"]).map(([, doc]) => doc);
    const keys = [...new Set(rows)].sort((a, b) => a - b);
    const key = body.values["Belge no"] ? Number(body.values["Belge no"]) : keys.at(-1);
    const pos = keys.indexOf(key), current = pos >= 0 ? String(key) : null;
    return json({
      latestFromSnapshot: Boolean(body.latest && state.offline),
      navigation: { current, first: keys[0] ?? null, last: keys.at(-1) ?? null, previous: keys[pos - 1] ?? null,
        next: keys[pos + 1] ?? null, position: pos < 0 ? null : pos + 1, total: keys.length },
      width: 210, height: 297, name: body.report, count: rows.filter(n => n === key).length, options: {}, sheet: [],
      pages: [`<svg xmlns="http://www.w3.org/2000/svg"><text>${body.report} ${current ?? "boş"}</text></svg>`],
    });
  };
}

export async function testPagedLatest({ evaluate, waitFor }) {
  const paper = 'document.querySelector(".paged-paper")?.textContent';
  const counter = 'document.querySelector(".record-position")?.textContent';
  const last = 'document.querySelector(".paged-view [aria-label=\\"Son belge\\"]")';
  const first = 'document.querySelector(".paged-view [aria-label=\\"İlk belge\\"]")';
  const savedStatus = '[...document.querySelectorAll(".record-arrows [role=status]")].some(s => s.textContent === "Kayıtlı veriden")';
  const selector = 'document.querySelector(".paged-view select")';
  await waitFor("window.setTestMode");
  for (const [route, api] of [["/reports/11", "/api/reports/11"], ["/apps/2/20", "/api/apps/2/items/20"]]) {
    await evaluate(`(${installPagedApi.toString()})(); history.replaceState(null, "", ${JSON.stringify(route)}); window.setTestMode("paged-web")`);
    try {
      await waitFor(`${paper} === "Teklif 99"`);
      await evaluate(`${selector}.value="Fatura"; ${selector}.dispatchEvent(new Event("change",{bubbles:true}))`);
      await waitFor(`${paper} === "Fatura 99"`);
      await evaluate(`(() => {
        const branch = document.querySelector('[aria-label="Şube"]');
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(branch, "İzmir");
        branch.dispatchEvent(new Event("input", {bubbles:true}));
        branch.dispatchEvent(new KeyboardEvent("keydown", {key:"Enter", bubbles:true}));
      })()`);
      await waitFor(`${counter} === "Kayıt 0 / 0"`);
      assert.equal(await evaluate("window.pagedCase.live.length"), 0);
      await evaluate(`window.pagedCase.offline=true; ${last}.click()`);
      await waitFor(`window.pagedCase.live.length === 1 && !${last}.disabled`);
      await waitFor(savedStatus);
      assert.equal(await evaluate(counter), "Kayıt 0 / 0");
      assert.equal(await evaluate('document.querySelector(".paged-view [role=alert]")'), null);
      await evaluate("window.pagedCase.offline=false");

      for (const [i, key] of [10, 21].entries()) {
        await evaluate(`window.pagedCase.rows.push(["İzmir",${key}],["İzmir",${key}],["İzmir",${key}])`);
        assert.equal(await evaluate(`${last}.disabled`), false);
        await evaluate(`${last}.click()`);
        await waitFor(`window.pagedCase.live.length === ${i + 2}`);
        assert.equal(await evaluate(`${last}.disabled`), true);
        const reads = await evaluate("window.pagedCase.itemReads");
        await evaluate("window.pagedCase.notify()");
        await waitFor(`window.pagedCase.itemReads > ${reads}`);
        await evaluate("window.pagedCase.finish()");
        await waitFor(`${paper} === "Fatura ${key}" && ${counter} === "Kayıt ${i + 1} / ${i + 1}"`);
        assert.equal(await evaluate(savedStatus), false);
        assert.equal(await evaluate(`${selector}.value`), "Fatura");
        const sent = await evaluate("window.pagedCase.live.at(-1)");
        assert.equal(sent.path, api + "/paginated/run");
        assert.deepEqual(sent.body, { report: "Fatura", values: { "Şube": "İzmir" }, latest: true });
      }
      // A newer source-only document exists. The disconnected request should show the last
      // stored document for the active branch even when starting on the first record.
      await evaluate(`window.pagedCase.offline=true; window.pagedCase.rows.push(["İzmir",43]); ${first}.click()`);
      await waitFor(`${paper} === "Fatura 10" && ${counter} === "Kayıt 1 / 2"`);
      await evaluate(`${last}.click()`);
      await waitFor(`${paper} === "Fatura 21" && ${counter} === "Kayıt 2 / 2"`);
      await waitFor(savedStatus);
      assert.equal(await evaluate('document.querySelector(".paged-view [role=alert]")'), null);
      await evaluate(`${first}.click()`);
      await waitFor(`${paper} === "Fatura 10" && !(${savedStatus})`);
      await evaluate(`window.pagedCase.offline=false; ${last}.click()`);
      await waitFor(`window.pagedCase.live.length === 5 && ${last}.disabled`);
      await evaluate("window.pagedCase.finish()");
      await waitFor(`${paper} === "Fatura 43" && ${counter} === "Kayıt 3 / 3"`);
      assert.equal(await evaluate(savedStatus), false);
      await evaluate(`window.pagedCase.queryError=true; ${last}.click()`);
      await waitFor('document.querySelector(".paged-view [role=alert]")?.textContent.includes("Sorgu çalıştırılamadı")');
      assert.equal(await evaluate(paper), "Fatura 43");
      assert.equal(await evaluate(`${last}.disabled`), false);
    } finally {
      await evaluate('window.setTestMode("fixtures")');
      await waitFor('document.querySelector(".fixtures")');
      await evaluate('window.pagedCase.restore(); history.replaceState(null, "", "/")');
    }
  }
  console.log("PASS: Web raporu ve uygulama öğesinde çevrimdışı son belge, boş kayıtlar, şube filtresi, DISTINCT konumu ve yeniden bağlanınca yeni MAX.");
}
