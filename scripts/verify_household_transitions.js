async (page) => {
  const base = 'http://127.0.0.1:8766';
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const assert = (condition, message) => { if (!condition) throw new Error(message); };
  const settle = async wave => {
    await page.waitForFunction(value => document.querySelector('[data-household-story]')?.dataset.wave === String(value), wave);
    await page.waitForFunction(() => document.querySelector('[data-household-story]')?.dataset.animating === 'false');
  };
  await page.goto(base + '/people/314585/households?wave=3');
  await page.evaluate(() => {
    window.householdQA = {main: document.querySelector('#main'), chart: document.querySelector('.family-diagram'), person: document.querySelector('#family-person-314585')};
  });
  await page.keyboard.press('ArrowRight'); await settle(4);
  const retained = await page.evaluate(() => householdQA.main === document.querySelector('#main') && householdQA.chart === document.querySelector('.family-diagram') && householdQA.person === document.querySelector('#family-person-314585'));
  assert(retained, 'Main, chart and common person must retain their actual DOM identity');
  assert((await page.locator('#household-changes').innerText()).includes('3 newly shown'), 'Wave 4 must show three new cards');
  await page.keyboard.press('ArrowLeft');
  await page.waitForFunction(() => document.querySelector('[data-household-story]').dataset.wave === '3');
  await page.waitForTimeout(100);
  await page.keyboard.press('ArrowRight'); await settle(4);
  assert(await page.locator('.family-exiting').count() === 0, 'Interrupted animation must remove old ghosts');
  await page.keyboard.press('ArrowLeft'); await settle(3);
  assert((await page.locator('#household-changes').innerText()).includes('3 no longer shown'), 'Reverse comparison must show removals');
  await page.goBack(); await settle(4);
  await page.goForward(); await settle(3);
  await page.locator('#identifier').focus();
  await page.keyboard.press('ArrowRight');
  assert(await page.locator('[data-household-story]').getAttribute('data-wave') === '3', 'Input arrow keys must not change waves');
  await page.goto(base + '/people/600000/households?wave=4');
  await page.keyboard.press('ArrowLeft'); await settle(3);
  assert(await page.locator('.family-diagram svg').count() === 0, 'Missing wave must not carry forward a family');
  await page.keyboard.press('ArrowRight'); await settle(4);
  await page.goto(base + '/people/316891/households?wave=1&hhid=106744');
  await page.keyboard.press('ArrowRight'); await settle(2);
  assert(await page.locator('[data-household-story]').getAttribute('data-hhid') === '', 'Ambiguous wave requires a household choice');
  await page.locator('a.household-history-choice[href*="hhid=212638"]').click();
  await page.waitForFunction(() => document.querySelector('[data-household-story]').dataset.hhid === '212638');
  await settle(2);
  await page.keyboard.press('ArrowLeft'); await settle(1);
  assert(await page.locator('[data-household-story]').getAttribute('data-hhid') === '106744', 'Remember wave 1 choice');
  await page.keyboard.press('ArrowRight'); await settle(2);
  assert(await page.locator('[data-household-story]').getAttribute('data-hhid') === '212638', 'Remember wave 2 choice');
  await page.emulateMedia({reducedMotion: 'reduce'});
  await page.keyboard.press('ArrowLeft'); await settle(1);
  await page.emulateMedia({reducedMotion: 'no-preference'});
  await page.goto(base + '/people/720561/households?wave=2&residents=0');
  await page.waitForLoadState('networkidle');
  const waveRequests = [];
  const recordWaveRequest = request => {
    if (request.url().includes('/people/720561/households?')) waveRequests.push(request.url());
  };
  page.on('request', recordWaveRequest);
  for (const wave of [3, 4, 2]) {
    await page.getByRole('navigation', {name: 'Household snapshot wave'}).getByRole('link', {name: `Wave ${wave}`, exact: true}).click();
    await settle(wave);
  }
  for (const [key, wave] of [['ArrowRight', 3], ['ArrowLeft', 2], ['ArrowRight', 3]]) {
    await page.keyboard.press(key);
    await settle(wave);
  }
  page.off('request', recordWaveRequest);
  assert(waveRequests.length === 0, 'Preloaded wave changes must not wait for another server request');
  assert(errors.length === 0, errors.join('\n'));
  return {status: 'PASS', checks: ['persistent DOM', 'actual differences', 'interrupted animation', 'history', 'input keys', 'gaps', 'ambiguous households', 'remembered choices', 'reduced motion', 'preloaded wave changes'], errors};
}
