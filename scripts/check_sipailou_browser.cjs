/* Verify the D exercise through B's unmodified workbench in three clean browser sessions. */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require(process.env.CITYRESCUE_PLAYWRIGHT_MODULE || 'playwright');

const campusId = 'SEU-SPL-01';
const manualRoad = 'SEU-SPL-R00141-T005';
const demoEvent = 'D-SPL-E2';
const baseUrl = process.env.CITYRESCUE_BROWSER_URL || 'http://127.0.0.1:5173';

async function runScenario(page, graph, scenario, screenshotDirectory, previousRun) {
  const api = (endpoint) => new URL('/api/v1' + endpoint, baseUrl).href;
  const button = (name) => page.getByRole('button', { name, exact: true });
  const select = (name) => page.getByRole('combobox', { name, exact: true });
  const result = (id) => page.locator('.result').filter({ hasText: id });

  async function get(endpoint) {
    const response = await page.request.get(api(endpoint));
    assert.ok(response.ok(), `${endpoint}: ${response.status()}`);
    return response.json();
  }

  async function submit(endpoint, click, status = 200) {
    const [response] = await Promise.all([
      page.waitForResponse((r) => r.url() === api(endpoint) && r.request().method() === 'POST'),
      click(),
    ]);
    assert.equal(response.status(), status, `${endpoint}: ${await response.text()}`);
    return response.json();
  }

  async function screenshot(filename) {
    if (!screenshotDirectory) return;
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForFunction(() => window.scrollY === 0);
    const card = await result(demoEvent).boundingBox();
    assert.ok(card && card.y + card.height < page.viewportSize().height,
      'Screenshot must include the complete dispatch result');
    await page.screenshot({ path: path.join(screenshotDirectory, filename), animations: 'disabled' });
  }

  await select('灾害情景').selectOption(scenario.scenario_id);
  if (previousRun) await button('启动新情景').click();
  const run = await submit('/simulation/runs', () => button(previousRun ? '确认启动' : '启动情景').click(), 201);
  assert.equal(run.mode, 'simulation');
  assert.equal(run.data_origin, 'synthetic');
  assert.equal(run.state_version, 0);
  if (previousRun) {
    assert.notEqual(run.run_id, previousRun);
    assert.equal(await result(demoEvent).count(), 0);
  }
  const runPath = '/simulation/runs/' + run.run_id;
  const roads = await get(runPath + '/roads');
  assert.equal(roads.length, graph.roads.length);
  if (scenario.hazard_type === 'flood') {
    const times = await get(runPath + '/timeline');
    assert.deepEqual(times.times_min, [0, 10, 20, 30, 40, 50, 60]);
    await button('0 分钟').click();
    await page.getByText('历史预览 · 第 0 分钟').waitFor();
    assert.equal((await get(runPath + '/timeline')).state_version, 0);
    await button('返回当前').click();
  }

  await button('载入三项演示任务').click();
  const initial = (await submit('/dispatch', () => button('调度待处理任务').click())).result;
  assert.deepEqual(initial.assignments.map((row) => row.event_id), ['D-SPL-E1', 'D-SPL-E2']);
  assert.equal(new Set(initial.assignments.map((row) => row.vehicle_id)).size, 2);
  assert.deepEqual(initial.unassigned_events, ['D-SPL-E3']);
  const original = initial.assignments.find((row) => row.event_id === demoEvent);
  const other = initial.assignments.find((row) => row.event_id !== demoEvent);
  assert.ok(original.road_ids.includes(manualRoad));
  assert.ok(!other.road_ids.includes(manualRoad));

  const task = result(demoEvent);
  await task.getByRole('button', { name: '开始执行' }).click();
  await task.getByRole('combobox', { name: '查看路线上的路段' }).selectOption(manualRoad);
  async function close(roadId) {
    await select('路段').selectOption(roadId);
    const change = await submit(`${runPath}/roads/${roadId}/close`, () => button('封闭道路').click());
    assert.equal(change.road.status, 'closed');
    return change.state_version;
  }
  const closureVersion = await close(manualRoad);
  await task.getByText('路线受阻 · ' + manualRoad).waitFor();
  assert.equal(await task.getByRole('button', { name: '标记完成' }).isEnabled(), false);
  await result(other.event_id).getByText('原路线仍可通行').waitFor();

  const replan = async () => (await submit('/dispatch/replan', () => button('重规划 ' + demoEvent).click())).result;
  const detourResult = await replan();
  assert.equal(detourResult.state_version, closureVersion);
  assert.equal(detourResult.assignments.length, 1);
  const [detour] = detourResult.assignments;
  assert.equal(detour.vehicle_id, original.vehicle_id);
  assert.equal(detour.event_id, original.event_id);
  assert.equal(detour.outcome, 'assigned');
  assert.ok(detour.road_ids.length && !detour.road_ids.includes(manualRoad));
  assert.notDeepEqual(detour.road_ids, original.road_ids);
  const stateAfterClose = await get(runPath + '/roads');
  const closed = new Set(stateAfterClose.filter((row) => row.status === 'closed').map((row) => row.road_id));
  assert.ok(detour.road_ids.every((id) => !closed.has(id)));
  await task.getByText('旧路线 v0', { exact: false }).waitFor();
  if (screenshotDirectory) {
    await button('回到校区').click();
    const map = page.locator('.map-canvas');
    await map.scrollIntoViewIfNeeded();
    const area = await map.boundingBox();
    await page.mouse.move(area.x + area.width * 0.71, area.y + area.height * 0.71);
    await page.mouse.wheel(0, -360);
    await page.waitForTimeout(550);
  }
  await screenshot('sipailou-01-detour.png');

  const origin = 'SEU-SPL-N00671';
  const exits = graph.roads.filter((road) => !closed.has(road.road_id)
    && (road.from_node === origin || (!road.one_way && road.to_node === origin)));
  for (const road of exits) await close(road.road_id);
  const blockedResult = await replan();
  const [blocked] = blockedResult.assignments;
  assert.equal(blocked.outcome, 'unreachable');
  assert.equal(blocked.event_id, original.event_id);
  assert.equal(blocked.vehicle_id, original.vehicle_id);
  assert.deepEqual(blocked.road_ids, []);
  assert.equal(blocked.eta_min, null);
  await page.getByRole('alert').filter({ hasText: '当前路网不可达' }).waitFor();
  await task.getByText('当前确认节点至事件节点无可通行路线').waitFor();
  await screenshot('sipailou-02-unreachable.png');

  const history = await get(runPath + '/history');
  assert.deepEqual(history.dispatches.map((row) => row.result), [initial, detourResult, blockedResult]);
  const explanation = await get(runPath + '/dispatches/2/explanation');
  assert.equal(explanation.state_version, blockedResult.state_version);
  assert.match(explanation.summary, /outcome=unreachable/);
  assert.equal(explanation.evidence_ids.length, 2);
  return {
    runId: run.run_id,
    hazard: scenario.hazard_type,
    scenario: scenario.scenario_id,
    original,
    detour,
    blocked,
    waitingEvent: initial.unassigned_events[0],
    detourVersion: detourResult.state_version,
    blockedVersion: blockedResult.state_version,
    evidence: explanation.evidence_ids,
  };
}

async function main() {
  const output = process.argv[2];
  if (!output) throw new Error('Provide a directory for browser evidence');
  await fs.mkdir(output, { recursive: true });
  const browser = await chromium.launch({
    channel: process.env.CITYRESCUE_BROWSER_CHANNEL || 'msedge',
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });
  const rounds = [];
  try {
    for (let round = 1; round <= 3; round++) {
      const page = await browser.newPage({ viewport: { width: 1520, height: 1620 }, locale: 'zh-CN' });
      try {
        await page.goto(baseUrl);
        const graph = await (await page.request.get(new URL('/api/v1/campus/graph', baseUrl).href)).json();
        assert.equal(graph.campus.campus_id, campusId);
        await page.getByRole('heading', { name: graph.campus.name }).waitFor();
        const scenarios = await (await page.request.get(new URL('/api/v1/scenarios', baseUrl).href)).json();
        const flood = await runScenario(page, graph, scenarios.find((row) => row.hazard_type === 'flood'),
          round === 1 ? output : null);
        const quake = await runScenario(page, graph, scenarios.find((row) => row.hazard_type === 'earthquake'),
          null, flood.runId);
        rounds.push({ round, flood, earthquake: quake });
        console.log(`Round ${round}: flood and earthquake passed on ${campusId}`);
      } finally {
        await page.close();
      }
    }
    assert.equal(new Set(rounds.flatMap(({ flood, earthquake }) => [flood.runId, earthquake.runId])).size, 6);
    const report = { campusId, browser: browser.version(), rounds };
    await fs.writeFile(path.join(output, 'sipailou-browser-report.json'), JSON.stringify(report, null, 2) + '\n');
  } finally {
    await browser.close();
  }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
