const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { chromium } = require('../frontend/node_modules/playwright');

async function main() {
  const [url, output, mode] = process.argv.slice(2);
  const browser = await chromium.launch({
    channel: 'msedge', headless: true, args: ['--enable-unsafe-swiftshader', '--no-proxy-server'],
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1200 } });
  page.setDefaultTimeout(15000);
  const errors = [];
  const elapsed = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  page.on('requestfinished', async (request) => {
    if (request.url().includes('/api/')) elapsed.push({
      method: request.method(), path: new URL(request.url()).pathname,
      status: (await request.response())?.status(), ms: request.timing().responseEnd,
    });
  });
  const capture = (label) => page.screenshot({ path: path.join(output, mode + '-' + label + '.png') });
  try {
    const draft = path.join(output, 'formal-draft.json');
    if (mode === 'restart') {
      await page.addInitScript((data) => sessionStorage.setItem('cityrescue-integrated-v1', data),
        fs.readFileSync(draft, 'utf8'));
    }
    await page.goto(url);
    let result;
    if (mode === 'restart') {
      await page.getByRole('alert').getByText(/后端已重启/).waitFor();
      await capture('expired-run');
      await page.getByRole('combobox', {name:'灾害情景', exact:true}).selectOption('SEU-SPL-FLOOD-01');
      await page.getByRole('button', {name:'启动新情景', exact:true}).click();
      const confirm = page.getByRole('button', {name:'确认启动', exact:true});
      if (await confirm.isVisible()) await confirm.click();
      await page.getByText(/当前生效 · 第 60 分钟 · 路网 v0/).waitFor();
      result = { resumedAfterRestart: true };
    } else {
      const script = path.join(__dirname, '../frontend/checks/unified.browser.js');
      const run = vm.runInThisContext('(' + fs.readFileSync(script, 'utf8') + ')');
      result = await run(page, capture);
      assert.equal(result.campus, mode === 'formal' ? 'SEU-SPL-01' : 'SIM-CAMPUS-01');
      if (mode === 'formal') fs.writeFileSync(draft,
        await page.evaluate(() => sessionStorage.getItem('cityrescue-integrated-v1')));
    }
    assert.deepEqual(errors, []);
    console.log(JSON.stringify(result, null, 2));
  } catch (error) {
    await capture('failed');
    throw error;
  } finally {
    fs.writeFileSync(path.join(output, mode + '-browser-timings.json'), JSON.stringify(elapsed, null, 2));
    await browser.close();
  }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
