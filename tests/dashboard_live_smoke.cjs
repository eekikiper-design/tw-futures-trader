// HTTP + page-script smoke test (Node >= 20); no brokerage or GUI access.
const assert = require('node:assert/strict');
const vm = require('node:vm');

(async () => {
  const origin = process.argv[2] || 'http://127.0.0.1:8791/sgx/';
  const get = async (path) => {
    const response = await fetch(new URL(path, origin));
    assert.equal(response.status, 200, path);
    return response;
  };
  const html = await (await get('txf_vs_twn_live.html')).text();
  assert.doesNotMatch(html, /收到監控樣本|來源時間未驗證|監控歷史至|樣本換月|點之間不連線/);
  assert.match(html, /name="viewport" content="width=device-width, initial-scale=1"/);
  const history = await (await get('dashboard_history.json')).json();
  const archive = await (await get('dashboard_backfill.json')).json();
  assert.equal((await fetch(new URL('spread_monitor.csv', origin))).status, 404);
  const date = (text) => Date.parse(text + 'Z') / 1000; // chart wall-clock encoding
  const forDec17 = (b) => b.ts.startsWith('2026-12-17');
  if (history.bars.some(forDec17)) {
    assert(history.bars.some(b => b.time === date('2026-12-17T09:00:00')));
    assert(history.bars.some(b => b.time === date('2026-12-17T20:00:00')));
    assert(!history.bars.some(b => b.time === date('2026-12-18T17:50:00')));
  }
  assert.deepEqual(archive.bars.map(b => [b.txf_close, b.twn_close]), [[38965, 3329.25], [38975, 3330]]);

  const charts = [];
  const elements = new Map();
  const element = () => ({style: {}, children: [], append(x) { this.children.push(x); },
    replaceChildren(...xs) { this.children = xs; }});
  let nextRefresh;
  let mode = 'current';
  const document = {getElementById(id) {
    assert(html.includes(`id="${id}"`), `missing ${id}`);
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  }, createElement: element, createDocumentFragment: element};
  const noOp = () => {};
  const context = vm.createContext({window: {}, document, URL, AbortSignal, setInterval: noOp,
    setTimeout(fn) { nextRefresh = fn; },
    fetch: async (path) => {
      if (path !== 'dashboard_history.json' || mode === 'current') return fetch(new URL(path, origin));
      if (mode === 'offline') throw new Error('offline');
      if (mode === 'older') return Response.json({...history, latest: {...history.latest, ts: '2000-01-01T09:00:00'}});
      return Response.json(history);
    },
    LightweightCharts: {createChart(container, options) {
      assert.equal(options.autoSize, true);
      const add = (options) => {
        const s = {options, setData(data) { this.data = data; }, setMarkers: noOp,
          priceLines: [], createPriceLine(line) { this.priceLines.push(line); }};
        series.push(s);
        return s;
      };
      const series = [];
      charts.push(series);
      return {addLineSeries: add, addHistogramSeries: add,
        timeScale: () => ({fitContent: noOp, subscribeVisibleLogicalRangeChange: noOp}),
        priceScale: () => ({applyOptions: noOp})};
    }}
  });
  for (const script of html.matchAll(/<script>([\s\S]*?)<\/script>/g)) vm.runInContext(script[1], context);
  for (let i = 0; i < 50 && (!nextRefresh || !elements.get('archive_bars')?.children.length); i++)
    await new Promise(resolve => setTimeout(resolve, 20));
  assert(nextRefresh);
  assert.match(elements.get('quote_txf').textContent, /^TXF/);
  for (const series of [charts[0][0], charts[0][1], charts[1][0], charts[2][0]]) {
    assert.equal(series.options.lineVisible, true);
    assert.equal(series.options.pointMarkersVisible, false);
  }
  const zThresholds = charts[2][0].priceLines;
  assert.deepEqual(zThresholds.map(line => line.price).sort((a, b) => a - b), [-2, -1.6, 1.6, 2]);
  assert(zThresholds.every(line => line.axisLabelVisible && line.title === ''));
  const rendered = charts[0][0].data;
  const tail = history.bars.at(-1);
  assert(rendered.some(p => p.time === tail.time && p.value > 0));
  const overlay = charts[1][2].data;
  const {holdingPeriods} = context.window.DASH_DATA;
  assert.equal(overlay.length, charts[1][0].data.length);
  for (const [i, point] of charts[1][0].data.entries()) {
    assert.equal(overlay[i].time, point.time);
    const inPosition = holdingPeriods.some(([start, end]) => start <= point.time && point.time <= end);
    assert.equal(overlay[i].value, inPosition ? 1 : undefined);
  }
  const staticEnd = context.window.DASH_DATA.spread.at(-1).time;
  const liveHolding = history.bars.find(b => b.time > staticEnd && Number.isFinite(b.spread) &&
    holdingPeriods.some(([start, end]) => start <= b.time && b.time <= end));
  if (liveHolding) assert(overlay.some(p => p.time === liveHolding.time && p.value === 1));
  assert.equal(elements.get('archive_bars').children[0].children.length, 2);
  mode = 'offline'; await nextRefresh();
  assert.match(elements.get('quote_state').textContent, /更新失敗/);
  assert.equal(charts[0][0].data, rendered);
  assert.equal(charts[1][2].data, overlay);
  mode = 'older'; await nextRefresh();
  assert.match(elements.get('quote_state').textContent, /更新失敗/);
  mode = 'current'; await nextRefresh();
  assert.doesNotMatch(elements.get('quote_state').textContent, /更新失敗/);
  console.log('HTTP + dashboard JS smoke passed:', history.bars.length, 'bars; quote', tail.ts,
    '; holding bars', overlay.filter(p => p.value === 1).length);
})().catch(err => { console.error(err); process.exitCode = 1; });
