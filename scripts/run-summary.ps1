# Forewarn Passive Run Summary Helper (read-only, no secrets)
# Usage: .\scripts\run-summary.ps1 [run_id]
param([string]$RunId = "")
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root '.venv-airsim\Scripts\python.exe'
$outDir = Join-Path $root 'm8_out\manual'
New-Item -ItemType Directory -Path $outDir -Force | Out-Null

$pyCode = @'
import json, pathlib, sys, urllib.request
from datetime import datetime, timezone

root = pathlib.Path(sys.argv[1])
run_id = sys.argv[2].strip() if len(sys.argv) > 2 else ''
out_dir = root / 'm8_out' / 'manual'
out_dir.mkdir(parents=True, exist_ok=True)

def get_json(url):
    with urllib.request.urlopen(url, timeout=8) as r:
        return json.load(r)

if not run_id:
    cur = get_json('http://127.0.0.1:8000/runs/current')
    if isinstance(cur, dict) and cur.get('run_id'):
        run_id = cur['run_id']
    else:
        runs = get_json('http://127.0.0.1:8000/runs')
        if not runs:
            raise SystemExit('No runs found.')
        run_id = runs[0]['run_id']

events = get_json(f'http://127.0.0.1:8000/runs/{run_id}/events')
def parse_ts(s):
    if not s: return None
    return datetime.fromisoformat(str(s).replace(' ', 'T').replace('Z', '')).replace(tzinfo=timezone.utc).timestamp()

def det(e):
    d = e.get('detail')
    if isinstance(d, str):
        try: return json.loads(d)
        except Exception: return {}
    return d if isinstance(d, dict) else {}

start_ev = next((e for e in events if e.get('event') == 'run_started'), None)
alert_ev = next((e for e in events if e.get('event') == 'alert_raised'), None)
prop_ev  = next((e for e in events if e.get('event') == 'proposed'), None)
dec_ev   = next((e for e in events if e.get('event') in ('approved', 'rejected', 'expired')), None)
drift_ev = next((e for e in events if e.get('event') == 'disturbance_started'), None)
ack_ev   = next((e for e in events if e.get('event') == 'ack_accepted'), None)
mode_ev  = next((e for e in events if e.get('event') == 'mode_observed'), None)

scenario = det(start_ev).get('scenario_id') if start_ev else None
operator = (dec_ev.get('actor') if dec_ev else None) or (start_ev.get('actor') if start_ev else None)
t_alert = parse_ts(alert_ev.get('wall_ts')) if alert_ev else None
t_prop  = parse_ts(prop_ev.get('wall_ts')) if prop_ev else None
t_dec   = parse_ts(dec_ev.get('wall_ts')) if dec_ev else None
t_drift = parse_ts(drift_ev.get('wall_ts')) if drift_ev else None

alert_to_prop = round(t_prop - t_alert, 3) if (t_alert and t_prop) else None
reaction_s    = round(t_dec - t_prop, 3) if (t_prop and t_dec) else None
dec_minus_drift = round(t_dec - t_drift, 3) if (t_dec and t_drift) else None

ack_ms = det(ack_ev).get('ack_ms') if ack_ev else None
obs_mode = det(mode_ev).get('observed_mode') if mode_ev else None
obs_ms = det(mode_ev).get('observed_ms') if mode_ev else None

# Ramp steps & restore from bridge jsonl (read-only)
ramp_steps = 0
ramp_max_m = 0.0
restore_confirmed = False
for logf in sorted((root / 'logs').glob('bridge-*.jsonl')):
    recs = [json.loads(l) for l in logf.read_text(encoding='utf-8-sig').splitlines() if l.strip()]
    starts = [i for i, r in enumerate(recs) if r.get('event') == 'disturbance_started' and r.get('run_id') == run_id]
    if starts:
        idx = starts[-1]
        for r in recs[idx:]:
            ev = r.get('event')
            if ev == 'disturbance_step':
                ramp_steps += 1
                ramp_max_m = max(ramp_max_m, float(r.get('glitch_m', 0)))
            elif ev == 'disturbance_restored':
                restore_confirmed = True
                break
            elif ev == 'disturbance_started' and r.get('run_id') != run_id:
                break

summary = {
    'run_id': run_id,
    'scenario': scenario,
    'operator': operator,
    'alert_utc': alert_ev.get('wall_ts') if alert_ev else None,
    'proposal_utc': prop_ev.get('wall_ts') if prop_ev else None,
    'alert_to_proposal_s': alert_to_prop,
    'decision': dec_ev.get('event') if dec_ev else 'none',
    'reaction_s': reaction_s,
    'decision_minus_drift_s': dec_minus_drift,
    'decision_timing': ('before drift' if dec_minus_drift < 0 else 'after drift') if dec_minus_drift is not None else None,
    'ack_ms': round(ack_ms, 2) if isinstance(ack_ms, (int, float)) else None,
    'observed_mode': obs_mode,
    'observed_ms': round(obs_ms, 2) if isinstance(obs_ms, (int, float)) else None,
    'ramp_steps': ramp_steps,
    'ramp_max_m': ramp_max_m,
    'restore_confirmed': restore_confirmed,
    'early_draft_used': det(prop_ev).get('early_draft_used') if prop_ev else None,
    'hedge_fired': det(prop_ev).get('hedge_fired') if prop_ev else None,
    'hedge_winner': det(prop_ev).get('hedge_winner') if prop_ev else None,
}

out_file = out_dir / f'{run_id}-summary.json'
if out_file.exists():
    try:
        prev = json.loads(out_file.read_text(encoding='utf-8'))
        if 'displacement' in prev:
            summary['displacement'] = prev['displacement']
    except Exception:
        pass
out_file.write_text(json.dumps(summary, indent=2), encoding='utf-8')

print('============================================================')
print(f'RUN SUMMARY: {run_id} (scenario {scenario})')
print('------------------------------------------------------------')
print(f'Operator            : {operator}')
print(f"Alert UTC           : {summary['alert_utc']}")
print(f"Proposal UTC        : {summary['proposal_utc']}  (alert->proposal: {alert_to_prop} s)")
print(f"Decision            : {summary['decision']}  (reaction: {reaction_s} s)")
print(f"Decision vs drift   : {dec_minus_drift} s ({summary['decision_timing']})")
print(f"ACK / Mode observed : {summary['ack_ms']} ms / {obs_mode} ({summary['observed_ms']} ms)")
print(f'Ramp / Restore      : {ramp_steps}/30 steps (max {ramp_max_m} m) | restore={restore_confirmed}')
if summary.get('early_draft_used') is not None or summary.get('hedge_fired') is not None:
    print(f"M8L flags           : early_draft={summary['early_draft_used']}, hedge_fired={summary['hedge_fired']}, winner={summary['hedge_winner']}")
if 'displacement' in summary:
    d = summary['displacement']
    print(f"True displacement   : +30s={d.get('plus30_m')} m | +60s={d.get('plus60_m')} m | max={d.get('max_m')} m")
print(f'Saved               : {out_file}')
print('============================================================')
'@
$pyCode | & $py - $root $RunId
