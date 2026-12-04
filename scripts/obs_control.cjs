'use strict';
// Forewarn OBS WebSocket helper for scripts/take.ps1
// Never prints passwords, tokens, or secret config values.
const fs = require('fs');
const path = require('path');
const cp = require('child_process');
const crypto = require('crypto');

const OBS_EXE = 'C:/Program Files/obs-studio/bin/64bit/obs64.exe';
const OBS_CWD = 'C:/Program Files/obs-studio/bin/64bit';
const OBS_CONFIG_DIR = path.join(process.env.APPDATA || '', 'obs-studio');
const PROFILE_NAME = 'M8Verify';
const PROFILE_DIR = path.join(OBS_CONFIG_DIR, 'basic', 'profiles', PROFILE_NAME);
const WS_CONFIG_PATH = path.join(OBS_CONFIG_DIR, 'plugin_config', 'obs-websocket', 'config.json');
const SENTINEL_DIR = path.join(OBS_CONFIG_DIR, '.sentinel');

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const sha256b64 = (s) => crypto.createHash('sha256').update(s).digest('base64');

function parseArgs(argv) {
  const cmd = argv[2];
  const opts = {};
  for (let i = 3; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith('--') && i + 1 < argv.length) {
      opts[a.slice(2)] = argv[++i];
    }
  }
  return { cmd, opts };
}

function isObsRunning() {
  try {
    const out = cp.execFileSync('tasklist', ['/FI', 'IMAGENAME eq obs64.exe', '/NH'], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
    });
    return out.toLowerCase().includes('obs64.exe');
  } catch {
    return false;
  }
}

function isPidRunning(pid) {
  if (!pid) return false;
  try {
    const out = cp.execFileSync('tasklist', ['/FI', `PID eq ${pid}`, '/NH'], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
    });
    return out.includes(String(pid));
  } catch {
    return false;
  }
}

function clearSentinels() {
  try {
    if (fs.existsSync(SENTINEL_DIR)) {
      for (const entry of fs.readdirSync(SENTINEL_DIR)) {
        try {
          fs.rmSync(path.join(SENTINEL_DIR, entry), { recursive: true, force: true });
        } catch {}
      }
    }
  } catch {}
}

function ensureProfileIni(outDir, label) {
  fs.mkdirSync(PROFILE_DIR, { recursive: true });
  const iniPath = path.join(PROFILE_DIR, 'basic.ini');
  const fallbackIni = path.join(OBS_CONFIG_DIR, 'basic', 'profiles', 'Untitled', 'basic.ini');
  let ini = '';
  if (fs.existsSync(iniPath)) {
    ini = fs.readFileSync(iniPath, 'utf8');
  } else if (fs.existsSync(fallbackIni)) {
    ini = fs.readFileSync(fallbackIni, 'utf8');
  } else {
    throw new Error('OBS profile basic.ini not found for M8Verify or Untitled');
  }
  const normDir = outDir.replace(/\\/g, '/');
  const fmt = `${label}_%CCYY-%MM-%DD_%hh-%mm-%ss`;
  ini = ini
    .replace(/^Name=.*$/m, `Name=${PROFILE_NAME}`)
    .replace(/^FPSCommon=.*$/m, 'FPSCommon=30')
    .replace(/^BaseCX=\d+$/m, 'BaseCX=1920')
    .replace(/^BaseCY=\d+$/m, 'BaseCY=1080')
    .replace(/^OutputCX=\d+$/m, 'OutputCX=1920')
    .replace(/^OutputCY=\d+$/m, 'OutputCY=1080')
    .replace(/^RecEncoder=.*$/mg, 'RecEncoder=nvenc')
    .replace(/^StreamEncoder=.*$/mg, 'StreamEncoder=nvenc')
    .replace(/^FilePath=.*$/mg, `FilePath=${normDir}`)
    .replace(/^RecFilePath=.*$/mg, `RecFilePath=${normDir}`)
    .replace(/^FilenameFormatting=.*$/mg, `FilenameFormatting=${fmt}`);
  fs.writeFileSync(iniPath, ini, 'utf8');
}

async function connectObs(port, password, maxAttempts = 60) {
  let socket = null;
  const urls = [`ws://127.0.0.1:${port}`, `ws://[::1]:${port}`];
  for (let i = 0; i < maxAttempts; i++) {
    for (const url of urls) {
      try {
        socket = await new Promise((resolve, reject) => {
          const w = new WebSocket(url);
          const t = setTimeout(() => {
            try { w.close(); } catch {}
            reject(new Error('connect timeout'));
          }, 2500);
          w.onopen = () => { clearTimeout(t); resolve(w); };
          w.onerror = () => { clearTimeout(t); reject(new Error('connect error')); };
        });
        break;
      } catch {}
    }
    if (socket) break;
    await wait(1000);
  }
  if (!socket) {
    throw new Error(`OBS WebSocket unavailable on port ${port}`);
  }

  const pending = new Map();
  let seq = 0;

  function call(requestType, requestData = {}) {
    return new Promise((resolve, reject) => {
      const requestId = String(++seq);
      const timer = setTimeout(() => {
        pending.delete(requestId);
        reject(new Error(`OBS timeout: ${requestType}`));
      }, 15000);
      pending.set(requestId, {
        resolve: (data) => { clearTimeout(timer); resolve(data); },
        reject: (err) => { clearTimeout(timer); reject(err); },
      });
      socket.send(JSON.stringify({ op: 6, d: { requestType, requestId, requestData } }));
    });
  }

  await new Promise((resolve, reject) => {
    const idTimer = setTimeout(() => reject(new Error('OBS identify timeout')), 15000);
    socket.onmessage = (ev) => {
      let m;
      try { m = JSON.parse(ev.data); } catch { return; }
      if (m.op === 0) {
        const auth = m.d && m.d.authentication;
        const payload = { rpcVersion: 1 };
        if (auth) {
          payload.authentication = sha256b64(sha256b64((password || '') + auth.salt) + auth.challenge);
        }
        socket.send(JSON.stringify({ op: 1, d: payload }));
      } else if (m.op === 2) {
        clearTimeout(idTimer);
        resolve();
      } else if (m.op === 7) {
        const p = pending.get(m.d.requestId);
        if (p) {
          pending.delete(m.d.requestId);
          if (m.d.requestStatus && m.d.requestStatus.result) {
            p.resolve(m.d.responseData || {});
          } else {
            const c = (m.d.requestStatus && m.d.requestStatus.comment) || 'request failed';
            p.reject(new Error(`OBS ${m.d.requestType}: ${c}`));
          }
        }
      }
    };
    socket.onclose = (ev) => {
      clearTimeout(idTimer);
      if (ev.code === 4009) {
        reject(new Error('OBS WebSocket authentication failed'));
      }
    };
  });

  return { socket, call };
}

function restoreWsBackup(backupPath) {
  if (backupPath && fs.existsSync(backupPath)) {
    try {
      const raw = fs.readFileSync(backupPath);
      fs.writeFileSync(WS_CONFIG_PATH, raw);
      fs.unlinkSync(backupPath);
    } catch {}
  }
}

async function stopObsProcess(pid) {
  if (!pid || !isPidRunning(pid)) return;
  try {
    cp.execFileSync('taskkill', ['/PID', String(pid)], { stdio: 'ignore' });
  } catch {}
  for (let i = 0; i < 10; i++) {
    if (!isPidRunning(pid)) return;
    await wait(500);
  }
  try {
    cp.execFileSync('taskkill', ['/F', '/PID', String(pid)], { stdio: 'ignore' });
  } catch {}
  await wait(500);
}

async function cmdStart(opts) {
  const label = opts.label || 'take';
  const outDir = path.resolve(opts['out-dir'] || 'm8_out/takes');
  const stateFile = path.resolve(opts['state-file'] || path.join(outDir, `.obs-state-${label}.json`));
  const wsBackupPath = `${stateFile}.wsbak`;

  fs.mkdirSync(outDir, { recursive: true });
  fs.mkdirSync(path.dirname(stateFile), { recursive: true });

  const alreadyRunning = isObsRunning();
  let startedByScript = false;
  let obsPid = null;
  let port = 4456;
  let password = '';

  if (!alreadyRunning) {
    if (!fs.existsSync(OBS_EXE)) {
      throw new Error(`OBS executable not found at ${OBS_EXE}`);
    }
    clearSentinels();
    ensureProfileIni(outDir, label);

    if (!fs.existsSync(WS_CONFIG_PATH)) {
      throw new Error('OBS WebSocket config.json not found');
    }
    const origRaw = fs.readFileSync(WS_CONFIG_PATH);
    fs.writeFileSync(wsBackupPath, origRaw);

    password = crypto.randomBytes(24).toString('hex');
    const wsCfg = JSON.parse(origRaw.toString('utf8'));
    Object.assign(wsCfg, {
      server_enabled: true,
      server_port: port,
      auth_required: true,
      server_password: password,
      first_load: false,
      alerts_enabled: false,
    });
    fs.writeFileSync(WS_CONFIG_PATH, JSON.stringify(wsCfg));

    const child = cp.spawn(
      OBS_EXE,
      ['--profile', PROFILE_NAME, '--collection', 'test', '--minimize-to-tray', '--disable-updater', '--disable-shutdown-check'],
      { cwd: OBS_CWD, detached: true, stdio: 'ignore' }
    );
    child.unref();
    startedByScript = true;
    obsPid = child.pid;
  } else {
    if (!fs.existsSync(WS_CONFIG_PATH)) {
      throw new Error('OBS is running but obs-websocket config.json is missing');
    }
    const wsCfg = JSON.parse(fs.readFileSync(WS_CONFIG_PATH, 'utf8'));
    if (!wsCfg.server_enabled) {
      throw new Error('OBS is already running with WebSocket disabled; close OBS or enable obs-websocket');
    }
    port = wsCfg.server_port || 4455;
    password = wsCfg.auth_required ? (wsCfg.server_password || '') : '';
  }

  let conn = null;
  try {
    conn = await connectObs(port, password, startedByScript ? 60 : 10);

    let video = null;
    for (let i = 0; i < 15; i++) {
      try {
        video = await conn.call('GetVideoSettings');
        break;
      } catch {
        await wait(1000);
      }
    }
    if (!video) throw new Error('OBS did not become ready');

    if (alreadyRunning) {
      try {
        const profs = await conn.call('GetProfileList');
        if (profs.currentProfileName !== PROFILE_NAME) {
          await conn.call('SetCurrentProfile', { profileName: PROFILE_NAME });
          await wait(600);
          video = await conn.call('GetVideoSettings');
        }
      } catch {}
    }

    const normDir = outDir.replace(/\\/g, '/');
    const fmt = `${label}_%CCYY-%MM-%DD_%hh-%mm-%ss`;
    await conn.call('SetRecordDirectory', { recordDirectory: normDir }).catch(() => {});
    await conn.call('SetProfileParameter', {
      parameterCategory: 'Output',
      parameterName: 'FilenameFormatting',
      parameterValue: fmt,
    }).catch(() => {});

    const preStatus = await conn.call('GetRecordStatus');
    if (preStatus.outputActive) {
      throw new Error('OBS is already recording');
    }

    const localBeforeMs = Date.now();
    await conn.call('StartRecord');

    let recStatus = null;
    for (let i = 0; i < 25; i++) {
      recStatus = await conn.call('GetRecordStatus');
      if (recStatus.outputActive) break;
      await wait(200);
    }
    if (!recStatus || !recStatus.outputActive) {
      throw new Error('OBS StartRecord did not enter active recording state');
    }

    const nowMs = Date.now();
    let startUtc;
    let startUtcSource;
    if (typeof recStatus.outputDuration === 'number' && recStatus.outputDuration >= 0) {
      startUtc = new Date(nowMs - recStatus.outputDuration).toISOString();
      startUtcSource = 'obs_duration_adjusted_utc';
    } else {
      startUtc = new Date(localBeforeMs).toISOString();
      startUtcSource = 'local_clock_utc';
    }

    const state = {
      started_by_script: startedByScript,
      obs_pid: obsPid,
      port,
      label,
      out_dir: outDir,
      recording_start_utc: startUtc,
      start_utc_source: startUtcSource,
      ws_backup_path: startedByScript ? wsBackupPath : null,
    };
    fs.writeFileSync(stateFile, JSON.stringify(state, null, 2), 'utf8');

    conn.socket.close();
    console.log(JSON.stringify({
      ok: true,
      recording_start_utc: startUtc,
      start_utc_source: startUtcSource,
      started_by_script: startedByScript,
      obs_pid: obsPid,
      video: {
        baseWidth: video.baseWidth,
        baseHeight: video.baseHeight,
        outputWidth: video.outputWidth,
        outputHeight: video.outputHeight,
        fpsNumerator: video.fpsNumerator,
        fpsDenominator: video.fpsDenominator,
      },
    }));
  } catch (err) {
    if (conn && conn.socket) {
      try { conn.socket.close(); } catch {}
    }
    if (startedByScript) {
      await stopObsProcess(obsPid);
      restoreWsBackup(wsBackupPath);
    }
    throw err;
  }
}

async function cmdStop(opts) {
  const stateFile = path.resolve(opts['state-file']);
  let state = {};
  if (fs.existsSync(stateFile)) {
    state = JSON.parse(fs.readFileSync(stateFile, 'utf8'));
  }

  let outputPath = null;
  let obsStats = null;
  const stopUtc = new Date().toISOString();

  let conn = null;
  try {
    if (fs.existsSync(WS_CONFIG_PATH)) {
      const wsCfg = JSON.parse(fs.readFileSync(WS_CONFIG_PATH, 'utf8'));
      const port = state.port || wsCfg.server_port || 4456;
      const password = wsCfg.auth_required ? (wsCfg.server_password || '') : '';
      conn = await connectObs(port, password, 8);

      obsStats = await conn.call('GetStats').catch(() => null);
      const st = await conn.call('GetRecordStatus').catch(() => ({ outputActive: false }));
      if (st.outputActive) {
        const res = await conn.call('StopRecord');
        outputPath = res.outputPath || null;
        // Wait until OBS reports recording stopped so the file is finalized
        for (let i = 0; i < 25; i++) {
          const check = await conn.call('GetRecordStatus').catch(() => ({ outputActive: false }));
          if (!check.outputActive) break;
          await wait(200);
        }
      }
      await conn.call('SetProfileParameter', {
        parameterCategory: 'Output',
        parameterName: 'FilenameFormatting',
        parameterValue: '%CCYY-%MM-%DD %hh-%mm-%ss',
      }).catch(() => {});
    }
  } finally {
    if (conn && conn.socket) {
      try { conn.socket.close(); } catch {}
    }
    if (state.started_by_script) {
      await wait(1200);
      await stopObsProcess(state.obs_pid);
      restoreWsBackup(state.ws_backup_path);
    }
    if (fs.existsSync(stateFile)) {
      try { fs.unlinkSync(stateFile); } catch {}
    }
  }

  const slimStats = obsStats ? {
    activeFps: typeof obsStats.activeFps === 'number' ? Number(obsStats.activeFps.toFixed(2)) : null,
    cpuUsage: typeof obsStats.cpuUsage === 'number' ? Number(obsStats.cpuUsage.toFixed(2)) : null,
    outputSkippedFrames: obsStats.outputSkippedFrames ?? null,
    outputTotalFrames: obsStats.outputTotalFrames ?? null,
  } : null;

  console.log(JSON.stringify({
    ok: true,
    output_path: outputPath,
    recording_stop_utc: new Date().toISOString() || stopUtc,
    obs_stats: slimStats,
  }));
}

(async () => {
  const { cmd, opts } = parseArgs(process.argv);
  if (cmd === 'start') {
    await cmdStart(opts);
  } else if (cmd === 'stop') {
    await cmdStop(opts);
  } else {
    throw new Error('Usage: node obs_control.cjs <start|stop> [options]');
  }
})().catch((err) => {
  console.error(err && err.message ? err.message : String(err));
  process.exit(1);
});
