const fs = require('fs');
const path = require('path');
const cp = require('child_process');
const { chromium } = require('../frontend/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const out = process.env.M8_VERIFY_OUT || __dirname;
fs.mkdirSync(out, { recursive: true });
const samplerOnly = process.argv.includes('--sampler-only');
const ui = process.argv.includes('--ui');
const API = 'http://127.0.0.1:8000';
// Credentials remain in memory; no request traces, videos, or headers are logged.
const cfg = Object.fromEntries(fs.readFileSync(path.join(root, '.env'), 'utf8')
  .split(/\r?\n/).filter(line => !line.trim().startsWith('#') && line.includes('='))
  .map(line => { const i = line.indexOf('='); return [line.slice(0, i).trim(), line.slice(i + 1).trim().replace(/^["']|["']$/g, '')]; }));
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const artifact = (label, suffix) => path.join(out, `live-verify-${label}-${suffix}`);
const save = (label, suffix, value) => fs.writeFileSync(artifact(label, suffix), JSON.stringify(value, null, 2));
async function api(endpoint, data, bridge = false) {
  const response = await fetch((bridge ? 'http://127.0.0.1:8700' : API) + endpoint, {
    method: data ? 'POST' : 'GET', signal: AbortSignal.timeout(data ? 90000 : 10000),
    headers: { 'Content-Type': 'application/json', ...(bridge
      ? { 'X-Bridge-Token': cfg.BRIDGE_TOKEN }
      : { 'X-Operator-Token': cfg.OPERATOR_TOKEN, 'X-Operator-Name': 'independent-verifier' }) },
    body: data ? JSON.stringify(data) : undefined,
  });
  if (!response.ok) throw Error(`HTTP ${response.status} ${endpoint}`);
  return response.json();
}
(async () => {
  const label = process.argv[2];
  if (!['A', 'B'].includes(label)) throw Error('A or B required');
  if (fs.existsSync(artifact(label, 'run.json'))) throw Error('Archive previous label artifacts before a new run');
  const health = await api('/health');
  if (health.drone_mode !== 'bridge' || health.agent_mode !== 'mistral') throw Error('bridge/mistral required');
  const current = await api('/runs/current');
  if (current?.status === 'running') throw Error('Stop the existing replay before verification');
  await api('/reset', {}, true);
  const prepared = await api('/prepare', {}, true);
  if (!prepared.ok || !Array.isArray(prepared.state?.true_ned)) throw Error('No prepared hover reference');
  save(label, 'hover.json', prepared.state);
  let browser, sampler, run;
  try {
    let page;
    let cameraFailures = 0, cameraResponses = 0, wsClosed = 0, wsOpened = 0;
    if (!samplerOnly) {
    browser = await chromium.launch({ headless: false, args: ['--start-maximized'] });
    const context = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
    await context.addInitScript(({ token }) => {
      sessionStorage.setItem('forewarn_operator_name', 'independent-verifier');
      sessionStorage.setItem('forewarn_operator_token', token);
    }, { token: cfg.OPERATOR_TOKEN });
    page = await context.newPage();
    page.on('response', r => { if (r.url().includes('/drone/camera/')) { cameraResponses++; if (!r.ok()) cameraFailures++; } });
    page.on('requestfailed', r => { if (r.url().includes('/drone/camera/')) cameraFailures++; });
    page.on('websocket', ws => { wsOpened++; ws.on('close', () => wsClosed++); });
    await page.goto('http://localhost:3000');
    await page.getByTestId('header-operator').filter({ hasText: 'independent-verifier' }).waitFor();
    await page.evaluate(() => { document.body.style.zoom = '80%'; });
    // Screenshot failures must not delay an operator decision or stop the sampler.
    const shot = name => page.screenshot({ path: artifact(label, name + '.png'), timeout: 5000 }).catch(() => undefined);
    await page.locator('img[alt*="AirSim"]').first().waitFor({ timeout: 15000 });
    await shot('before');
    }
    const shot = name => page ? page.screenshot({ path: artifact(label, name + '.png'), timeout: 5000 }).catch(() => undefined) : Promise.resolve();
    const samplerLog = fs.openSync(artifact(label, 'sampler.log'), 'w');
    sampler = cp.spawn(path.join(root, '.venv-airsim/Scripts/python.exe'),
      [path.join(__dirname, 'verify_sampler.py'), label],
      { cwd: root, detached: true, stdio: ['ignore', samplerLog, samplerLog] });
    fs.closeSync(samplerLog);
    // The independent sampler must be alive before replay start.
    for (let i = 0; i < 50 && !fs.existsSync(artifact(label, 'samples.csv')); i++) await wait(100);
    if (!fs.existsSync(artifact(label, 'samples.csv'))) throw Error('Sampler did not start');
    const scenario = (await api('/scenarios')).find(s => s.scenario_id === '2.1.2');
    run = await api('/runs', { scenario_id: '2.1.2', speed: 1, start: scenario.data_start });
    save(label, 'run.json', run);
    console.log('Started', label, run.run_id);
    let decision, drift, drafting = false, draftingShot, drift30Shot = false, stateFailures = 0;
    const deadline = Date.now() + 650000;
    while (Date.now() < deadline) {
      try {
        const live = await api('/drone/state');
        stateFailures = live.sitl_ok && Array.isArray(live.true_ned) ? 0 : stateFailures + 1;
      } catch { stateFailures++; }
      if (stateFailures >= 3) throw Error('Soak failed: live simulator state unavailable');
      let events;
      try { events = await api(`/runs/${run.run_id}/events`); }
      catch { await wait(500); continue; } // Only reads are retried; decisions never are.
      save(label, 'events.json', events);
      if (!decision) {
        let proposals;
        try { proposals = await api(`/proposals?run_id=${run.run_id}`); }
        catch { await wait(500); continue; }
        const proposal = proposals.find(p => p.state === 'proposed');
        if (proposal) {
          if (ui) {
            if (!page) throw Error('UI mode requires the console browser');
            await page.getByTestId(label === 'A' ? 'btn-approve' : 'btn-reject').waitFor();
            if (label === 'A') await page.screenshot({ path: path.join(out, 'ui-live-pending.png') });
            await page.getByTestId(label === 'A' ? 'btn-approve' : 'btn-reject').click();
            await page.getByTestId('approval-modal').waitFor();
            const modalId = (await page.getByTestId('modal-proposal-id').textContent()).trim();
            if (modalId !== proposal.id) throw Error('Modal proposal ID mismatch');
            if (label === 'A') await page.screenshot({ path: path.join(out, 'ui-live-modal.png') });
            const answered = page.waitForResponse(r => r.url().endsWith(`/proposals/${proposal.id}/${label === 'A' ? 'approve' : 'reject'}`) && r.request().method() === 'POST');
            await page.getByTestId('btn-modal-confirm').click();
            const answer = await answered;
            if (!answer.ok()) throw Error('UI decision refused');
            decision = await answer.json();
            await page.screenshot({ path: path.join(out, label === 'A' ? 'ui-live-approved.png' : 'ui-live-rejected.png') });
            if (label === 'A') {
              await page.getByTestId('proposal-status-badge').filter({ hasText: 'Mode observed' }).waitFor();
              await page.screenshot({ path: path.join(out, 'ui-live-mode-observed.png') });
            }
            await page.getByRole('button', { name: 'Close' }).click().catch(() => undefined);
          } else decision = await api(`/proposals/${proposal.id}/${label === 'A' ? 'approve' : 'reject'}`, {});
          console.log('Decision', label, proposal.id, decision.state);
          await shot('decided');
        }
      }
      if (!drafting && !decision && events.some(e => e.event === 'alert_raised')) {
        drafting = true; draftingShot = shot('drafting');
      }
      const started = events.find(e => e.event === 'disturbance_started');
      if (started && !drift) { drift = started; save(label, 'drift.json', drift); console.log('Drift', label, drift.wall_ts); }
      if (drift && !drift30Shot && Date.now() - Date.parse(drift.wall_ts + 'Z') >= 30000) {
        drift30Shot = true;
        if (page) await page.screenshot({ path: path.join(out, `overview-drift30-${label}.png`), timeout: 5000 }).catch(() => undefined);
      }
      if (drift && Date.now() - Date.parse(drift.wall_ts + 'Z') >= 63000) break;
      await wait(400);
    }
    if (draftingShot) await draftingShot;
    const final = await api('/runs/current');
    await shot('plus60');
    save(label, 'result.json', { run, decision: decision || 'unavailable', drift: drift || 'unavailable', final,
      cameraResponses, cameraFailures, wsOpened, wsClosed });
    if (!drift || !decision) throw Error('Incomplete decision/drift evidence');
  } finally {
    // Preserve evidence and attempt normal cleanup even after a camera/read failure.
    fs.writeFileSync(artifact(label, 'cancel.json'), JSON.stringify({ stopped: true }));
    if (run) await api(`/runs/${run.run_id}/stop`, {}).catch(() => undefined);
    await api('/reset', {}, true).then(result => save(label, 'reset.json', result))
      .catch(() => save(label, 'reset.json', { ok: false, error: 'Normal reset failed; retain bridge state and recover identity' }));
    if (browser) await browser.close();
    // A sampler is independent. Wait for its own +60 s completion; never truncate it silently.
    if (sampler && sampler.exitCode === null) {
      await Promise.race([new Promise(resolve => sampler.once('exit', resolve)), wait(10000)]);
      if (sampler.exitCode === null) { sampler.unref(); console.log('Sampler still running; evidence is incomplete until it finishes'); }
    }
  }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
