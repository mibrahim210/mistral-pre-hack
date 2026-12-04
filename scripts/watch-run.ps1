# Forewarn Passive Read-Only Sampler for Manual Runs (GET only, never writes)
# Start in a second PowerShell window BEFORE clicking Start in the UI.
# Stops automatically at drift +60 s or when the replay stops; merges displacement into run summary.
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root '.venv-airsim\Scripts\python.exe'

$pyCode = @'
import json, math, pathlib, sys, time, urllib.request
from datetime import datetime, timezone

root = pathlib.Path(sys.argv[1])
out_dir = root / 'm8_out' / 'manual'
out_dir.mkdir(parents=True, exist_ok=True)

btok = ''
for line in (root / '.env').read_text(encoding='utf-8-sig').splitlines():
    if line.startswith('BRIDGE_TOKEN='):
        btok = line.split('=', 1)[1].strip().strip('"\'')
        break

def get_backend(path):
    with urllib.request.urlopen('http://127.0.0.1:8000' + path, timeout=3) as r:
        return json.load(r)

def get_bridge_state():
    req = urllib.request.Request('http://127.0.0.1:8700/state', headers={'X-Bridge-Token': btok})
    with urllib.request.urlopen(req, timeout=2.5) as r:
        return json.load(r)

print('watch-run: waiting for a replay to start on http://127.0.0.1:8000/runs/current ...', flush=True)
run_id = None
while run_id is None:
    try:
        cur = get_backend('/runs/current')
        if isinstance(cur, dict) and cur.get('status') == 'running' and cur.get('run_id'):
            run_id = cur['run_id']
            break
    except Exception:
        pass
    time.sleep(1.0)

print(f'watch-run: attached passively to {run_id} (GET only, 1 Hz)', flush=True)
hover_ned = None
samples = []
drift_wall = None

def parse_ts(s):
    return datetime.fromisoformat(str(s).replace(' ', 'T').replace('Z', '')).replace(tzinfo=timezone.utc).timestamp()

start_m = time.monotonic()
n = 0
while True:
    now_t = time.time()
    try:
        st = get_bridge_state()
        ned = st.get('true_ned')
        if isinstance(ned, list) and len(ned) == 3:
            if hover_ned is None:
                hover_ned = list(ned)
            dist = math.hypot(ned[0] - hover_ned[0], ned[1] - hover_ned[1])
            samples.append({'t': now_t, 'ned': ned, 'disp_m': dist, 'mode': st.get('mode'), 'sep_m': st.get('separation_m')})
    except Exception:
        pass

    if n % 2 == 0:
        try:
            cur = get_backend('/runs/current')
            if not isinstance(cur, dict) or cur.get('run_id') != run_id or cur.get('status') != 'running':
                print('watch-run: replay stopped.', flush=True)
                break
            if drift_wall is None:
                evs = get_backend(f'/runs/{run_id}/events')
                de = next((e for e in evs if e.get('event') == 'disturbance_started'), None)
                if de and de.get('wall_ts'):
                    drift_wall = parse_ts(de['wall_ts'])
                    print('watch-run: drift started; sampling through drift +60 s...', flush=True)
        except Exception:
            pass

    if drift_wall is not None and (now_t - drift_wall) >= 60.5:
        print('watch-run: reached drift +60 s.', flush=True)
        break
    if time.monotonic() - start_m > 720:
        break
    n += 1
    time.sleep(max(0.0, start_m + n - time.monotonic()))

def nearest(target_t):
    if not samples or target_t is None:
        return None
    best = min(samples, key=lambda s: abs(s['t'] - target_t))
    return round(best['disp_m'], 2) if abs(best['t'] - target_t) <= 3.0 else None

disp = {
    'samples': len(samples),
    'hover_ned': [round(x, 2) for x in hover_ned] if hover_ned else None,
    'plus30_m': nearest(drift_wall + 30.0) if drift_wall else None,
    'plus60_m': nearest(drift_wall + 60.0) if drift_wall else None,
    'max_m': round(max((s['disp_m'] for s in samples), default=0.0), 2) if samples else None,
}
print(f"watch-run: displacement from hover -> +30s={disp['plus30_m']} m, +60s={disp['plus60_m']} m, max={disp['max_m']} m ({disp['samples']} samples)", flush=True)
out_file = out_dir / f'{run_id}-summary.json'
existing = json.loads(out_file.read_text(encoding='utf-8')) if out_file.exists() else {'run_id': run_id}
existing['displacement'] = disp
out_file.write_text(json.dumps(existing, indent=2), encoding='utf-8')
'@
$pyCode | & $py - $root

# Print merged one-screen summary
& (Join-Path $PSScriptRoot 'run-summary.ps1')
