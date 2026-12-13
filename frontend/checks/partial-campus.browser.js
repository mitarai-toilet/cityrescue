async (page) => {
  const check = (value, message) => { if (!value) throw new Error(message); };
  const button = (name) => page.getByRole('button', { name, exact: true });
  const url = (path) => new URL('/api/v1' + path, page.url()).href;

  const graph = await page.request.get(url('/campus/graph')).then((response) => response.json());
  const campus = graph.campus;
  check(campus?.campus_id === 'SEU-SPL', 'Use the real C Sipailou sample with the E backend');
  const unavailable = await page.request.get(url('/campus/dispatch-inputs'));
  check(unavailable.status() === 503 && (await unavailable.json()).detail?.code === 'data_file_missing',
    'The test campus should have no dispatch inputs');

  await page.evaluate(() => sessionStorage.setItem('cityrescue-integrated-v1', JSON.stringify({
    runId: 'old-run', campusId: 'SIM-CAMPUS-01', board: { vehicles: [], events: [], results: {} },
  })));
  await page.route(url('/campus/graph'), (route) => route.abort(), { times: 1 });
  await page.reload();
  await button('重试校园路网').click();
  await page.getByRole('heading', { name: campus.name, exact: true }).waitFor();
  await button('回到校区').click();
  check(await page.evaluate(() => !sessionStorage.getItem('cityrescue-integrated-v1')),
    'A draft from another campus survived graph recovery');
  const canvas = await page.locator('.map-canvas canvas').elementHandle();
  await page.getByText('当前校区缺少演练车辆与任务所需的数据。', { exact: true }).waitFor();
  await button('重试演练输入').click();
  await button('重试演练输入').waitFor();
  check(await canvas.evaluate((node) => node.isConnected), 'A dispatch-input retry replaced the real map');

  const [created] = await Promise.all([
    page.waitForResponse((response) => response.url() === url('/simulation/runs') && response.request().method() === 'POST'),
    button('启动情景').click(),
  ]);
  check(created.status() === 201, 'The missing inputs blocked flood start');
  const run = await created.json();
  const path = '/simulation/runs/' + run.run_id;
  const timeline = page.getByRole('region', { name: '洪涝时间轴' });
  await timeline.getByText('当前生效 · 第 60 分钟 · 路网 v0', { exact: true }).waitFor();
  check(await timeline.getByRole('button').count() === 7, 'The real flood timeline is incomplete');
  await button('0 分钟').click();
  await button('设为当前时间片').click();
  await timeline.getByText('当前生效 · 第 0 分钟 · 路网 v1', { exact: true }).waitFor();
  const state = await page.request.get(url(path + '/state')).then((response) => response.json());
  check(state.time_min === 0 && state.roads.length === graph.roads.length, 'The active frame forgot the real road network');

  await button('添加求救任务').click();
  await page.getByText('求救任务已添加。', { exact: true }).waitFor();
  check(await button('载入当前校园演练任务').isDisabled() && await button('调度待处理任务').isDisabled(),
    'Unavailable inputs allowed a deployment action');
  await page.reload();
  await page.getByText('已恢复此标签页的演示任务', { exact: false }).waitFor();
  await page.getByRole('button', { name: /^B-E-[a-z0-9]+-[a-z0-9]+$/ }).waitFor();
  check(await button('调度待处理任务').isDisabled(), 'Restoring the run incorrectly provided vehicles');
  return { campus: campus.campus_id, roads: graph.roads.length, frames: 7, dispatchInputs: unavailable.status() };
}
