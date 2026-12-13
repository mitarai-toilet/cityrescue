// Run against a local formal instance. No mocked requests or edited screenshots.
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const url = process.argv[2] ?? 'http://127.0.0.1:5173/';
const output = new URL('../../output/playwright/', import.meta.url);
const browser = await chromium.launch({ channel: 'msedge', args: ['--enable-unsafe-swiftshader'] });
const desktop = { width: 1440, height: 1000 };
const page = await browser.newPage({ viewport: desktop });
const errors = [];
page.on('pageerror', (error) => errors.push(error.message));
page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()); });
page.setDefaultTimeout(15000);
const button = (name) => page.getByRole('button', { name, exact: true });
const select = (name) => page.getByRole('combobox', { name, exact: true });
const checkWidth = async () => assert.equal(await page.evaluate(() =>
  document.documentElement.scrollWidth <= innerWidth &&
  [...document.querySelectorAll('.map-panel, .timeline, .explanation, .controls')].every(
    (el) => el.scrollWidth <= el.clientWidth + 1)), true, 'Horizontal overflow');
async function capture(name, focus = '.topbar') {
  await page.locator(focus).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.locator('.controls').evaluate((el) => el.scrollTo(0, 0));
  await checkWidth();
  // Allow MapLibre to finish placing and fading in symbols on the WebGL canvas.
  await page.waitForTimeout(750);
  await page.screenshot({ path: fileURLToPath(new URL('cityrescue-b-sipailou-' + name + '.png', output)) });
}

try {
  const inputs = page.waitForResponse((r) => r.url().endsWith('/campus/dispatch-inputs'));
  await page.goto(url);
  await page.locator('[data-campus="SEU-SPL-01"]').waitFor();
  await button('回到校区').click();
  assert.equal((await inputs).status(), 200);
  await page.locator('.source-note').getByText(/OpenStreetMap.*ODbL/).waitFor();
  await page.locator('.risk-list li').first().waitFor();
  assert.equal(await page.locator('.risk-list li').count(), 113);
  await capture('campus');

  await select('灾害情景').selectOption('SEU-SPL-FLOOD-01');
  await button('启动情景').click();
  await page.getByText('当前生效 · 第 60 分钟 · 路网 v0').waitFor();
  await page.locator('.risk-list li').first().getByText(/高风险/).waitFor();
  assert.equal(await page.locator('.timeline-frames button').count(), 7);
  await button('载入三项演示任务').click();
  await button('30 分钟').click();
  await page.getByText(/正在查看仿真记录/).waitFor();
  assert.equal(await button('60 分钟').getAttribute('aria-current'), 'time');
  assert.equal(await button('30 分钟').getAttribute('aria-pressed'), 'true');
  assert.equal(await button('调度待处理任务').isDisabled(), true);
  await capture('preview');
  await button('返回当前').click();
  await button('调度待处理任务').click();
  await page.locator('.unassigned').getByText(/本轮可用车辆已分配完/).waitFor();
  await capture('dispatch');

  const first = page.locator('.result').filter({ hasText: 'SEU-SPL-EX-E01' });
  await first.getByRole('button', { name: '开始执行' }).click();
  await first.getByRole('combobox').selectOption('SEU-SPL-R00142-T003');
  await button('封闭道路').click();
  await first.getByText(/路线受阻/).waitFor();
  await button('重规划 SEU-SPL-EX-E01').click();
  await first.getByText(/旧路线 v0/).waitFor();
  await page.locator('.maplibregl-ctrl-zoom-in').click();
  await capture('replan');
  await button('回到校区').click();

  await page.getByText('查看调度历史', { exact: true }).click();
  const response = page.waitForResponse((r) => r.url().endsWith('/dispatches/1/explanation'));
  await button('查看解释').nth(1).click();
  await page.locator('.explanation-summary').waitFor();
  assert.equal(await page.locator('.explanation-summary').textContent(), (await (await response).json()).summary);
  await page.getByText('本次计算证据', { exact: true }).click();
  await page.locator('.evidence-id').waitFor();
  await capture('explanation', '.explanation');
  for (const width of [1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await checkWidth();
  }
  await page.setViewportSize(desktop);
  await select('灾害情景').selectOption('SEU-SPL-EARTHQUAKE-01');
  await button('启动新情景').click();
  await button('确认启动').click();
  await page.getByText('当前路网 v0', { exact: true }).waitFor();
  assert.equal(await page.locator('.timeline').count(), 0);
  await capture('earthquake');
  assert.deepEqual(errors, []);
  console.log('Sipailou presentation checks passed. Six Edge screenshots written to output/playwright.');
} finally {
  await browser.close();
}
