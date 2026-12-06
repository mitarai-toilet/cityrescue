async (page) => {
  const check = (value, message) => { if (!value) throw new Error(message); };
  const button = (name) => page.getByRole('button', { name, exact: true });
  const url = (path) => new URL('/api/v1' + path, page.url()).href;
  const result = (id) => page.locator('.result').filter({ hasText: id });
  const timeline = page.getByRole('region', { name: '洪涝时间轴' });
  const activeTime = (time, version) => timeline.getByText(`当前生效 · 第 ${time} 分钟 · 路网 v${version}`);
  const json = async (path) => {
    const response = await page.request.get(url(path));
    check(response.ok(), path + ': ' + response.status());
    return response.json();
  };
  const externalPost = async (path, data) => {
    const response = await page.request.post(url(path), { data });
    check(response.ok(), path + ': ' + await response.text());
    return response.json();
  };
  const post = async (action, path, status = 200) => {
    const [response] = await Promise.all([
      page.waitForResponse((item) => item.url() === url(path) && item.request().method() === 'POST'),
      action(),
    ]);
    check(response.status() === status, path + ': ' + response.status() + ' ' + await response.text());
    return { payload: await response.json(), body: response.request().postDataJSON() };
  };
  const capture = async (name) => {
    if (new URL(page.url()).searchParams.has('capture')) {
      await page.screenshot({
        path: `output/playwright/cityrescue-b-${name}.png`,
        fullPage: name === 'stage4-timeline',
      });
    }
  };
  const preview = async (time) => {
    await button(time + ' 分钟').click();
    await timeline.getByText('正在查看仿真记录。', { exact: false }).waitFor();
  };
  const activate = async (path, time) => {
    await preview(time);
    const { payload } = await post(() => button('设为当前时间片').click(), path + '/timeline');
    await activeTime(time, payload.state_version).waitFor();
    return payload;
  };
  const explain = async (path, index, { checkRetry = false } = {}) => {
    const record = await json(`${path}/dispatches/${index}/explanation`);
    const row = page.locator('li').filter({ has: page.getByText(`#${index + 1} · 路网 v${record.state_version}`, { exact: true }) });
    if (checkRetry) {
      await page.route(url(`${path}/dispatches/${index}/explanation`),
        (route) => route.fulfill({ status: 404 }), { times: 1 });
    }
    await row.getByRole('button', { name: '查看解释' }).click();
    const panel = page.getByRole('region', { name: `调度 #${index + 1} 的解释` });
    if (checkRetry) {
      await panel.getByText('调度解释不可用', { exact: false }).waitFor();
      await panel.getByRole('button', { name: '重试解释' }).click();
    }
    const summary = panel.locator('.explanation-summary');
    await summary.waitFor();
    check(await summary.textContent() === record.summary, 'Displayed explanation differs from the backend record');
    return { panel, record };
  };

  await page.setViewportSize({ width: 1440, height: 1050 });
  const scenarios = await json('/scenarios');
  await page.getByRole('combobox', { name: '灾害情景' }).selectOption(scenarios.find((s) => s.hazard_type === 'flood').scenario_id);
  const { payload: created } = await post(() => button('启动情景').click(), '/simulation/runs', 201);
  const path = '/simulation/runs/' + created.run_id;
  const frames = await json(path + '/timeline');
  check(frames.times_min.length >= 6, 'Fewer than six real time slices');
  await activeTime(created.time_min, created.state_version).waitFor();
  check(await timeline.getByRole('button').count() === frames.times_min.length, 'Returned frames missing in UI');
  const maxTime = frames.times_min.at(-1);
  const minTime = frames.times_min[0];
  const verifiedTimes = [created.time_min];
  for (const time of frames.times_min.filter((item) => item !== created.time_min)) {
    await preview(time);
    const before = await json(path + '/state');
    check(before.time_min === verifiedTimes.at(-1), 'Read-only preview applied a frame');
    check(await button('封闭道路').isDisabled() && await button('调度待处理任务').isDisabled(), 'Preview enabled mutation');
    const { payload: state } = await post(() => button('设为当前时间片').click(), path + '/timeline');
    await activeTime(time, state.state_version).waitFor();
    check(state.state_version === before.state_version + 1, 'Switch did not increment the active version');
    verifiedTimes.push(time);
  }
  await button('重新同步当前运行').click();
  await page.getByText('当前运行已同步。', { exact: true }).waitFor();
  check((await json(path + '/history')).changes.length === 0, 'Timeline incorrectly recorded a road change');

  const early = await activate(path, minTime);
  const repeated = await externalPost(path + '/timeline', { time_min: minTime, state_version: early.state_version });
  check(repeated.state_version === early.state_version, 'Re-activating the same frame incremented the version');
  await button('载入三项演示任务').click();
  const { payload: initial, body: initialBody } = await post(() => button('调度待处理任务').click(), '/dispatch');
  check(initialBody.state_version === early.state_version, 'Dispatch used the wrong timeline version');
  check(initial.result.assignments.length === 2 && initial.result.unassigned_events.length === 1, 'Expected two cars and three tasks');
  const [first, other] = initial.result.assignments;
  const [waiting] = initial.result.unassigned_events;
  await page.getByText('查看调度历史', { exact: true }).click();
  const original = await explain(path, 0, { checkRetry: true });
  check(original.record.summary.includes(waiting) && original.record.summary.includes('insufficient_vehicles'), 'Unassigned reason missing');
  const [originalId] = original.record.evidence_ids;
  await page.route(url(path + '/evidence/' + originalId), (route) => route.abort(), { times: 1 });
  await original.panel.getByText('本次计算证据', { exact: true }).click();
  await original.panel.getByText('无法读取计算证据', { exact: false }).waitFor();
  await original.panel.getByRole('button', { name: '重试证据' }).click();
  await original.panel.getByText(`本次计算证据 · v${early.state_version} · 第 ${minTime} 分钟`).waitFor();
  await button('查看解释').click();
  await result(first.event_id).getByRole('button', { name: '开始执行' }).click();

  const graph = await json('/campus/graph');
  const hazardRoad = first.road_ids[0];
  const manualRoad = early.roads.find((road) => road.status === 'open' &&
    ![...first.road_ids, ...other.road_ids, 'SIM-R13', 'SIM-R15'].includes(road.road_id)).road_id;
  const roadSelect = page.getByRole('combobox', { name: '路段', exact: true });
  await roadSelect.selectOption(manualRoad);
  const { payload: manual } = await post(() => button('封闭道路').click(), path + '/roads/' + manualRoad + '/close');
  await activeTime(minTime, manual.state_version).waitFor();
  await preview(maxTime);
  await page.locator('.road-status').getByText('人工封路', { exact: false }).waitFor({ state: 'hidden' });
  await button('返回当前').click();
  await page.locator('.road-status').getByText('人工封路', { exact: false }).waitFor();

  await preview(maxTime);
  const intervening = frames.times_min[1];
  const external = await externalPost(path + '/timeline', { time_min: intervening, state_version: manual.state_version });
  const { body: stale } = await post(() => button('设为当前时间片').click(), path + '/timeline', 409);
  check(stale.state_version === manual.state_version, 'Conflict premise changed');
  await activeTime(intervening, external.state_version).waitFor();
  await page.getByRole('alert').getByText('检查最新状态后重试', { exact: false }).waitFor();
  check(await button('设为当前时间片').count() === 0, 'Conflict did not exit preview');
  const late = await activate(path, maxTime);
  check(late.roads.find((road) => road.road_id === manualRoad)?.source === 'manual', 'Manual closure was lost');
  const hazardousState = late.roads.find((road) => road.road_id === hazardRoad);
  check(hazardousState?.status === 'closed' && hazardousState.source === 'hazard',
    'Run against the stage-four catchment fixture to exercise hazard-driven replanning');
  await roadSelect.selectOption(hazardRoad);
  await page.locator('.road-status').getByText(`水深 ${hazardousState.depth_m} m`, { exact: false }).waitFor();
  const building = late.buildings.find((item) => item.risk_level === 'high');
  check(building, 'Catchment fixture did not raise building risk');
  await page.getByText(building.building_id + ' · 高风险', { exact: true }).waitFor();
  await result(first.event_id).getByText('路线受阻 · ' + hazardRoad, { exact: false }).waitFor();
  await result(other.event_id).getByText('原路线仍可通行', { exact: true }).waitFor();
  await page.evaluate(() => scrollTo(0, 0));
  await capture('stage4-timeline');

  const { payload: replanned, body: replanBody } = await post(() => button('重规划 ' + first.event_id).click(), '/dispatch/replan');
  const [detour] = replanned.result.assignments;
  check(replanBody.previous_dispatch_index === 0 && replanBody.state_version === late.state_version &&
    detour.vehicle_id === first.vehicle_id && detour.event_id === first.event_id &&
    detour.road_ids.length > 0 && !detour.road_ids.includes(hazardRoad), 'Replan lost active vehicle, route or version');
  const revised = await explain(path, 1);
  check(revised.record.summary.includes('ETA 变化') && revised.record.evidence_ids[1] === originalId,
    'Replan did not cite the original calculation');
  await revised.panel.getByText('本次计算证据', { exact: true }).click();
  await revised.panel.getByText('原调度证据', { exact: true }).click();
  await revised.panel.getByText(`本次计算证据 · v${late.state_version} · 第 ${maxTime} 分钟`).waitFor();
  await revised.panel.getByText(`原调度证据 · v${early.state_version} · 第 ${minTime} 分钟`).waitFor();
  await revised.panel.scrollIntoViewIfNeeded();
  await capture('stage4-explanation');
  await page.setViewportSize({ width: 320, height: 900 });
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Stage-four controls overflow at 320px');
  await page.setViewportSize({ width: 1440, height: 1050 });

  const origin = replanBody.vehicles.find((v) => v.vehicle_id === first.vehicle_id).node_id;
  for (const road of graph.roads.filter((r) => r.road_id !== hazardRoad && r.road_id !== manualRoad &&
    (r.from_node === origin || (!r.one_way && r.to_node === origin)))) {
    await roadSelect.selectOption(road.road_id);
    await post(() => button('封闭道路').click(), path + '/roads/' + road.road_id + '/close');
  }
  const { payload: blocked } = await post(() => button('重规划 ' + first.event_id).click(), '/dispatch/replan');
  check(blocked.result.assignments[0].outcome === 'unreachable', 'Blocked task was not marked unreachable');
  const unavailable = await explain(path, 2);
  check(unavailable.record.summary.includes('outcome=unreachable'), 'Unreachable explanation omitted outcome');
  const historic = await explain(path, 0);
  check(JSON.stringify(historic.record) === JSON.stringify(original.record), 'Historical explanation changed');

  await preview(minTime);
  await page.getByRole('combobox', { name: '灾害情景' }).selectOption(scenarios.find((s) => s.hazard_type === 'earthquake').scenario_id);
  await button('启动新情景').click();
  const { payload: quake } = await post(() => button('确认启动').click(), '/simulation/runs', 201);
  await timeline.waitFor({ state: 'hidden' });
  await historic.panel.waitFor({ state: 'hidden' });
  check(quake.run_id !== created.run_id && quake.state_version === 0 &&
    (await json(path + '/timeline')).time_min === maxTime, 'New scenario polluted the previous run');
  return { frames: verifiedTimes, manualRoad, hazardRoad, conflictVersion: external.state_version,
    originalRoute: first.road_ids, detour: detour.road_ids, eta: [first.eta_min, detour.eta_min], quake: quake.scenario_id };
}
