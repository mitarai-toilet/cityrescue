async (page, capture = async () => {}) => {
  const check = (value, message) => { if (!value) throw new Error(message); };
  const button = (name) => page.getByRole('button', { name, exact: true });
  const select = (name) => page.getByRole('combobox', { name, exact: true });
  const url = (path) => new URL('/api/v1' + path, page.url()).href;
  const json = async (path) => {
    const response = await page.request.get(url(path));
    check(response.ok(), path + ': ' + response.status());
    return response.json();
  };
  const post = async (action, path, status = 200) => {
    const [response] = await Promise.all([
      page.waitForResponse((r) => r.url() === url(path) && r.request().method() === 'POST'), action(),
    ]);
    check(response.status() === status, path + ': ' + response.status() + ' ' + await response.text());
    return response.json();
  };
  const result = (event) => page.locator('.result').filter({hasText: event});
  const campus = await json('/campus/graph');
  const formal = campus.campus.campus_id === 'SEU-SPL-01';
  const buildings = await json('/campus/buildings');
  const inputs = await json('/campus/dispatch-inputs');
  const scenarios = await json('/scenarios');
  for (const resource of ['/campus/buildings', '/campus/dispatch-inputs', '/scenarios']) {
    await page.route(url(resource), (route) => route.abort(), { times: 1 });
  }
  await page.reload();
  await page.getByRole('heading', {name: campus.campus.name}).waitFor();
  await button('回到校区').click();
  const canvas = await page.locator('.map-canvas canvas').elementHandle();
  await button('重试建筑数据').click();
  await button('重试灾害情景').click();
  await page.getByText(buildings[0].building_id + ' · 未评估', { exact: true }).waitFor();
  check(await canvas.evaluate((node) => node.isConnected), 'Retrying buildings replaced the campus map');
  check(await page.getByText('未评估', {exact: false}).count() === buildings.length, 'Pre-run buildings must be unknown');
  check(!(await page.evaluate(() => performance.getEntriesByType('resource').some((r) =>
    /exercise\/examples|jiulonghu\.json/.test(r.name)))), 'Formal mode loaded the standalone exercise');
  if (formal) {
    check(campus.nodes.length === 1616 && campus.roads.length === 717 && buildings.length === 113, 'Wrong Sipailou dataset');
    check(campus.roads.some((road) => road.one_way), 'Missing directed roads');
    await page.getByRole('link', {name:'© OpenStreetMap contributors'}).waitFor();
    await page.getByText(/校园资料未经现场核验/).waitFor();
  }
  await capture('01-campus');
  const floodScenario = scenarios.find((s) => s.hazard_type === 'flood');
  const quakeScenario = scenarios.find((s) => s.hazard_type === 'earthquake');
  const solo = await page.request.post(url('/simulation/runs'), {data:{scenario_id:floodScenario.scenario_id}});
  check(solo.status() === 201, 'Single-car setup failed');
  const soloRun = await solo.json();
  const soloDispatch = await page.request.post(url('/dispatch'), {data:{
    run_id:soloRun.run_id, state_version:soloRun.state_version, vehicles:inputs.vehicles.slice(0,1), events:inputs.events.slice(0,1)
  }});
  check(soloDispatch.ok() && (await soloDispatch.json()).result.assignments.length === 1, 'Single-car dispatch failed');
  await select('灾害情景').selectOption(floodScenario.scenario_id);
  const flood = await post(() => button('启动情景').click(), '/simulation/runs', 201);
  check(flood.mode === 'simulation' && flood.data_origin === 'synthetic', 'Wrong simulation mode');
  const floodPath = '/simulation/runs/' + flood.run_id;
  const floodState = await json(floodPath + '/state');
  check(floodState.roads.length === campus.roads.length && floodState.buildings.length === buildings.length, 'Incomplete flood states');
  await page.getByText(/固定情景回放|仿真 · 合成数据/).waitFor();
  check(await button('调度待处理任务').isDisabled(), 'Dispatch was enabled before vehicles were loaded');
  await button('重试演练输入').click();
  let activeVersion = 0;
  if (formal) {
    const timeline = page.getByRole('region', {name:'洪涝时间轴'});
    const meta = await json(floodPath + '/timeline');
    check(meta.times_min.join(',') === '0,10,20,30,40,50,60', 'Wrong flood frames');
    for (const minute of meta.times_min) {
      await button(minute + ' 分钟').click();
      await page.getByText(/正在查看仿真记录/).waitFor();
      check((await json(floodPath + '/state')).state_version === activeVersion, 'Preview changed active state');
      await post(() => button('设为当前时间片').click(), floodPath + '/timeline');
      activeVersion++;
      await timeline.getByText('当前生效 · 第 ' + minute + ' 分钟 · 路网 v' + activeVersion).waitFor();
    }
    await page.getByText('SEU-SPL-B00067 · 高风险', {exact:true}).waitFor();
    check(floodState.roads.filter((r) => r.source === 'baseline' && r.status === 'closed').length === 99,
      'The 99 access restrictions were not applied');
  }
  await capture('02-flood');
  await button('载入三项演示任务').click();
  const initial = await post(() => button('调度待处理任务').click(), '/dispatch');
  check(initial.provider === 'networkx_dispatch_v1' && initial.result.assignments.length === 2 &&
    initial.result.unassigned_events.length === 1 && inputs.vehicles.length === 2, 'Expected two cars, three tasks');
  const [first, other] = initial.result.assignments;
  const [waiting] = initial.result.unassigned_events;
  check(new Set(initial.result.assignments.map((a) => a.vehicle_id)).size === 2 &&
    new Set(initial.result.assignments.map((a) => a.event_id)).size === 2, 'Duplicate assignment');
  const sortedTasks = [...inputs.events].sort((a, b) => a.priority - b.priority || a.event_id.localeCompare(b.event_id));
  check(first.event_id === sortedTasks[0].event_id && other.event_id === sortedTasks[1].event_id, 'Priority order changed');
  check(initial.unassigned_reasons[waiting] === 'insufficient_vehicles', 'Missing provider reason');
  await page.locator('.unassigned').filter({hasText:waiting}).getByText(/本轮可用车辆已分配完/).waitFor();
  await result(other.event_id).getByRole('button', {name:'开始执行'}).click();
  const routeSelect = result(first.event_id).getByRole('combobox', {name: '查看路线上的路段'});
  check(JSON.stringify(await routeSelect.locator('option:not([disabled])').evaluateAll((options) => options.map((o) => o.value))) ===
    JSON.stringify(first.road_ids), 'Displayed roads differ from backend');
  await capture('03-dispatch');
  await result(first.event_id).getByRole('button', { name: '开始执行' }).click();
  const road = first.road_ids[0];
  await routeSelect.selectOption(road);
  const changed = await post(() => button('封闭道路').click(), floodPath + '/roads/' + road + '/close');
  check(changed.state_version === activeVersion + 1, 'Expected version increment after close');
  check(!other.road_ids.includes(road), 'Expected a closure isolated to the first route');
  await result(other.event_id).getByText('原路线仍可通行', {exact:true}).waitFor();
  check(await result(other.event_id).getByRole('button', {name:'标记完成'}).isEnabled(), 'Other vehicle was incorrectly blocked');
  const after = await post(() => button('重规划 ' + first.event_id).click(), '/dispatch/replan');
  const rerouted = after.result.assignments[0];
  check(after.result.state_version === activeVersion + 1 && rerouted.vehicle_id === first.vehicle_id &&
    rerouted.event_id === first.event_id && rerouted.road_ids.length && !rerouted.road_ids.includes(road), 'Wrong active detour');
  check(after.result.assignments.length === 1, 'Replan modified a second task');
  const otherRoute = await result(other.event_id).getByRole('combobox', {name:'查看路线上的路段'})
    .locator('option:not([disabled])').evaluateAll((options) => options.map((o) => o.value));
  check(JSON.stringify(otherRoute) === JSON.stringify(other.road_ids), 'Other route changed');
  await result(first.event_id).getByText('旧路线 v' + activeVersion, {exact: false}).waitFor();
  await page.getByText('查看调度历史', {exact:true}).click();
  await page.locator('details').getByText('#2 · 路网 v' + (activeVersion + 1), {exact:true}).waitFor();
  async function inspectExplanation(index, text, prior = false) {
    await page.getByRole('button', {name:'查看解释', exact:true}).nth(index).click();
    const panel = page.getByRole('region', {name:'调度 #' + (index + 1) + ' 的解释'});
    await panel.locator('.explanation-summary').getByText(text).waitFor();
    await panel.getByText('本次计算证据', {exact:true}).click();
    await panel.getByText(/-dispatch-\d+ · 调度/).first().waitFor();
    if (prior) {
      await panel.getByText('原调度证据', {exact:true}).click();
      await panel.getByText(/-dispatch-\d+ · 调度/).nth(1).waitFor();
    }
  }
  if (formal) {
    await inspectExplanation(0, /未分配/);
    await inspectExplanation(1, /演练权限策略排除 99 条道路/, true);
    await capture('04-explanation');
  }
  await capture('04-replan');
  const origin = inputs.vehicles.find((v) => v.vehicle_id === first.vehicle_id).node_id;
  const outgoing = campus.roads.filter((r) => r.road_id !== road &&
    (r.from_node === origin || (!r.one_way && r.to_node === origin)));
  for (const r of outgoing) {
    await select('路段').selectOption(r.road_id);
    await post(() => button('封闭道路').click(), floodPath + '/roads/' + r.road_id + '/close');
  }
  const blocked = await post(() => button('重规划 ' + first.event_id).click(), '/dispatch/replan');
  check(blocked.result.assignments[0].outcome === 'unreachable' &&
    blocked.result.assignments[0].eta_min === null, 'Expected active task unreachable');
  await page.getByRole('alert').getByText('当前路网不可达', {exact: false}).waitFor();
  if (formal) await inspectExplanation(2, /不可达/);
  await capture('05-unreachable');
  for (const id of [road, ...outgoing.map((r) => r.road_id)]) {
    await select('路段').selectOption(id);
    await post(() => button('撤销人工封路').click(), floodPath + '/roads/' + id + '/open');
  }
  await post(() => button('重规划 ' + first.event_id).click(), '/dispatch/replan');
  await result(first.event_id).getByRole('button', { name: '标记完成' }).click();
  const released = await post(() => button('调度待处理任务').click(), '/dispatch');
  check(released.result.assignments.length === 1 && released.result.assignments[0].vehicle_id === first.vehicle_id,
    'Completed vehicle should be the only released one');
  await result(other.event_id).getByText('执行中', {exact:true}).waitFor();
  const floodHistory = await json(floodPath + '/history');
  check(floodHistory.dispatches[0].unassigned_reasons[waiting] === 'insufficient_vehicles', 'History lost provider diagnostic');
  const floodBeforeSwitch = await json(floodPath + '/state');
  await page.reload();
  await page.getByText('已恢复此标签页的演示任务', {exact: false}).waitFor();
  await result(first.event_id).getByText('已完成').waitFor();
  await select('灾害情景').selectOption(quakeScenario.scenario_id);
  await button('启动新情景').click();
  const quake = await post(() => button('确认启动').click(), '/simulation/runs', 201);
  const quakePath = '/simulation/runs/' + quake.run_id;
  const quakeState = await json(quakePath + '/state');
  check(quake.run_id !== flood.run_id && quakeState.state_version === 0 &&
    JSON.stringify(await json(floodPath + '/state')) === JSON.stringify(floodBeforeSwitch), 'Run isolation failed');
  check(await result(first.event_id).count() === 0, 'Scenario switch kept stale task results');
  if (formal) {
    await page.getByText('SEU-SPL-B00067 · 高风险', {exact:true}).waitFor();
    check(quakeState.roads.some((r) => r.road_id === 'SEU-SPL-R00142-T003' &&
      r.source === 'hazard' && r.status === 'closed'), 'Earthquake closure missing');
  }
  await capture('06-earthquake');
  if (formal) await select('求救节点').selectOption(inputs.events[0].node_id);
  await button('添加求救任务').click();
  await page.getByRole('checkbox', {name: '模拟车辆全部不可用'}).check();
  const unavailable = await post(() => button('调度待处理任务').click(), '/dispatch');
  check(!unavailable.result.assignments.length && unavailable.result.unassigned_events.length === 1, 'Busy vehicles assigned');
  const [unavailableEvent] = unavailable.result.unassigned_events;
  check(unavailable.unassigned_reasons[unavailableEvent] === 'vehicles_unavailable', 'Missing availability diagnostic');
  await page.locator('.unassigned').getByText(/当前所有车辆暂不可用/).waitFor();
  const disasterClosed = quakeState.roads.find((r) => r.status === 'closed' && r.source === 'hazard').road_id;
  const external = await page.request.post(url(quakePath + '/roads/' + disasterClosed + '/close'), {data:{state_version:0}});
  check(external.ok(), 'External close failed');
  await post(() => button('调度待处理任务').click(), '/dispatch', 409);
  await page.getByText('当前路网 v1', {exact:true}).waitFor();
  await page.getByRole('alert').getByText('检查最新状态后重试', {exact:false}).waitFor();
  await capture('07-conflict');
  await select('路段').selectOption(disasterClosed);
  const opened = await post(() => button('撤销人工封路').click(), quakePath + '/roads/' + disasterClosed + '/open');
  check(opened.road.status === 'closed', 'Manual open removed hazard closure');
  await page.getByRole('checkbox', {name: '模拟车辆全部不可用'}).uncheck();
  let accepted;
  await page.route(url('/dispatch'), async (route) => {
    accepted = await (await route.fetch()).json();
    await route.abort();
  }, {times: 1});
  await button('调度待处理任务').click({clickCount: 2});
  await page.getByText('等待同步路网', {exact:true}).waitFor();
  await button('重新同步当前运行').click();
  await result(accepted.result.assignments[0].event_id).getByText('已分配').waitFor();
  const history = await json(quakePath + '/history');
  check(accepted.result.assignments.length === 1 && history.dispatches.length === 2, 'Duplicate or missing dispatch history');
  return { campus: campus.campus.campus_id, waiting, reason: initial.unassigned_reasons[waiting],
    unchangedVehicle: other, released: released.result.assignments[0], flood: floodState.scenario_id, earthquake: quakeState.scenario_id, initial: first, rerouted,
    unreachable: blocked.result.assignments[0], quakeHistory: history.dispatches.map((r) => r.result.state_version) };
}
