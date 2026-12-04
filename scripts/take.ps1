# Forewarn Demo Recording Take Helper (R1)
# Usage:
#   .\scripts\take.ps1 -Label <A1|A2|A3|B1|S1> [-Mode live|sim-off]
#   .\scripts\take.ps1 -Label A1
#   .\scripts\take.ps1 -Label B1 -Mode live
#   .\scripts\take.ps1 -Label S1 -Mode sim-off
#
# Rules:
# - Never prints secrets (OBS websocket password, tokens, .env values).
# - Read-only against backend replay/operator state: never clicks, approves, rejects, or calls operator endpoints.
# - Human operator starts replay and makes every Approve/Reject decision in the browser.

param(
  [Parameter(Mandatory = $true)]
  [ValidatePattern('^[A-Za-z0-9_-]+$')]
  [string]$Label,

  [ValidateSet('live', 'sim-off')]
  [string]$Mode = 'live',

  [int]$TimeoutSec = 540
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root '.venv-airsim\Scripts\python.exe'
$obsHelper = Join-Path $PSScriptRoot 'obs_control.cjs'
$takesDir = Join-Path $root 'm8_out\takes'
New-Item -ItemType Directory -Path $takesDir -Force | Out-Null

$obsStateFile = Join-Path $takesDir (".obs-state-{0}.json" -f $Label)
$takeJsonPath = Join-Path $takesDir ("{0}.json" -f $Label)

function Write-Banner([string[]]$Lines) {
  $bar = '=' * 74
  Write-Host ""
  Write-Host $bar -ForegroundColor Yellow
  foreach ($ln in $Lines) {
    Write-Host ("  " + $ln) -ForegroundColor Green
  }
  Write-Host $bar -ForegroundColor Yellow
  Write-Host ""
}

function Start-ObsRecording([string]$TakeLabel, [string]$OutDir, [string]$StatePath) {
  $raw = & node $obsHelper start --label $TakeLabel --out-dir $OutDir --state-file $StatePath
  if ($LASTEXITCODE -ne 0) {
    throw "OBS start failed (exit $LASTEXITCODE)"
  }
  $jsonLine = ($raw | Select-Object -Last 1)
  return ($jsonLine | ConvertFrom-Json)
}

function Stop-ObsRecording([string]$StatePath) {
  $raw = & node $obsHelper stop --state-file $StatePath
  if ($LASTEXITCODE -ne 0) {
    throw "OBS stop failed (exit $LASTEXITCODE)"
  }
  $jsonLine = ($raw | Select-Object -Last 1)
  return ($jsonLine | ConvertFrom-Json)
}

# ============================================================================
# SIM-OFF MODE
# ============================================================================
if ($Mode -eq 'sim-off') {
  Write-Output ("[take:{0}] Mode=sim-off: starting OBS recording (profile M8Verify, NVENC 1080p30)..." -f $Label)
  $obsStart = Start-ObsRecording -TakeLabel $Label -OutDir $takesDir -StatePath $obsStateFile
  $obsStopped = $false
  $obsStop = $null
  try {
    Write-Banner @(
      "RECORDING - press Enter to stop",
      ("Label: {0}  |  Start UTC: {1}" -f $Label, $obsStart.recording_start_utc)
    )
    if ([Console]::IsInputRedirected) {
      $null = [Console]::In.ReadLine()
    } else {
      $null = Read-Host "Press Enter to stop recording"
    }
  } finally {
    if (-not $obsStopped) {
      Write-Output ("[take:{0}] Stopping OBS recording..." -f $Label)
      try {
        $obsStop = Stop-ObsRecording -StatePath $obsStateFile
        $obsStopped = $true
      } catch {
        Write-Warning ("OBS stop encountered an error: {0}" -f $_.Exception.Message)
      }
    }
  }

  $record = [ordered]@{
    label                      = $Label
    mode                       = 'sim-off'
    video_path                 = if ($obsStop) { $obsStop.output_path } else { $null }
    recording_start_utc        = $obsStart.recording_start_utc
    recording_start_utc_source = $obsStart.start_utc_source
    recording_stop_utc         = if ($obsStop) { $obsStop.recording_stop_utc } else { (Get-Date).ToUniversalTime().ToString('o') }
    obs_video                  = $obsStart.video
    obs_stats                  = if ($obsStop) { $obsStop.obs_stats } else { $null }
  }
  $record | ConvertTo-Json -Depth 6 | Set-Content -Path $takeJsonPath -Encoding UTF8

  Write-Output ("============================================================")
  Write-Output ("TAKE SAVED (sim-off): {0}" -f $Label)
  Write-Output ("Video     : {0}" -f $record.video_path)
  Write-Output ("Start UTC : {0}" -f $record.recording_start_utc)
  Write-Output ("Stop UTC  : {0}" -f $record.recording_stop_utc)
  Write-Output ("Metadata  : {0}" -f $takeJsonPath)
  Write-Output ("============================================================")
  exit 0
}

# ============================================================================
# LIVE MODE
# ============================================================================

# 1. restart-sim.ps1, then preflight.ps1; abort with failures if not READY FOR OPERATOR
Write-Output ("[take:{0}] Step 1/7: Running restart-sim.ps1..." -f $Label)
& (Join-Path $PSScriptRoot 'restart-sim.ps1')
$restartCode = $LASTEXITCODE
if ($restartCode -ne 0) {
  Write-Output ("[take:{0}] restart-sim.ps1 exited with code {1}; running preflight.ps1 to report failures..." -f $Label, $restartCode)
}

Write-Output ("[take:{0}] Step 1/7: Running preflight.ps1..." -f $Label)
$preflightOut = & (Join-Path $PSScriptRoot 'preflight.ps1') 2>&1
$preflightCode = $LASTEXITCODE
$preflightLines = @($preflightOut | ForEach-Object { "$_" })
foreach ($ln in $preflightLines) { Write-Output $ln }

$isReady = ($preflightCode -eq 0) -and (($preflightLines -join "`n") -match 'READY FOR OPERATOR')
if (-not $isReady) {
  Write-Output ""
  Write-Output ("[take:{0}] ABORTED: stack is NOT READY FOR OPERATOR." -f $Label)
  $failLines = $preflightLines | Where-Object { $_ -match '^\[FAIL\]' }
  if ($failLines) {
    Write-Output "Preflight failures:"
    foreach ($fl in $failLines) { Write-Output ("  " + $fl) }
  }
  exit 1
}

# 2. Start passive sampler (watch-run.ps1) in the background
Write-Output ("[take:{0}] Step 2/7: Starting passive sampler (watch-run.ps1) in background..." -f $Label)
$watchOut = Join-Path $takesDir ("{0}-watch.out.log" -f $Label)
$watchErr = Join-Path $takesDir ("{0}-watch.err.log" -f $Label)
$watchProc = Start-Process -FilePath 'powershell.exe' `
  -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'watch-run.ps1') `
  -WorkingDirectory $root `
  -WindowStyle Hidden `
  -RedirectStandardOutput $watchOut `
  -RedirectStandardError $watchErr `
  -PassThru

$obsStart = $null
$obsStop = $null
$obsActive = $false
$runId = $null
$stopReason = 'unknown'
$backendPollErrors = 0
$backendMaxGapS = 0.0

try {
  # 3. Start OBS recording via websocket (profile M8Verify, NVENC 1080p30, filename with label)
  Write-Output ("[take:{0}] Step 3/7: Starting OBS recording (M8Verify, NVENC 1080p30)..." -f $Label)
  $obsStart = Start-ObsRecording -TakeLabel $Label -OutDir $takesDir -StatePath $obsStateFile
  $obsActive = $true
  Write-Output ("[take:{0}] OBS recording started at {1} ({2})" -f $Label, $obsStart.recording_start_utc, $obsStart.start_utc_source)

  # 4. Prompt operator and wait read-only until drift+60 s, replay stop, or 9 min timeout
  Write-Banner @(
    "RECORDING - start replay now (2.1.2, 1x, data start). Approve/Reject is yours.",
    ("Label: {0}  |  OBS Start UTC: {1}  |  Timeout: {2} s" -f $Label, $obsStart.recording_start_utc, $TimeoutSec)
  )

  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  $driftWallUtc = $null
  $lastPollOkUtc = (Get-Date).ToUniversalTime()

  while ((Get-Date) -lt $deadline) {
    $nowUtc = (Get-Date).ToUniversalTime()
    try {
      $cur = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/runs/current' -TimeoutSec 4
      $gapS = ($nowUtc - $lastPollOkUtc).TotalSeconds
      if ($gapS -gt $backendMaxGapS) { $backendMaxGapS = $gapS }
      $lastPollOkUtc = $nowUtc

      $curRunning = ($null -ne $cur) -and ($cur -ne 'null') -and ($cur.status -eq 'running') -and ($cur.run_id)
      if ($null -eq $runId) {
        if ($curRunning) {
          $runId = [string]$cur.run_id
          Write-Output ("[take:{0}] Attached (read-only) to replay run_id={1}" -f $Label, $runId)
        }
      } else {
        if (-not $curRunning -or ([string]$cur.run_id -ne $runId)) {
          Write-Output ("[take:{0}] Replay stopped (run_id={1})." -f $Label, $runId)
          $stopReason = 'replay_stopped'
          break
        }
        if ($null -eq $driftWallUtc) {
          $events = Invoke-RestMethod -Uri ("http://127.0.0.1:8000/runs/{0}/events" -f $runId) -TimeoutSec 4
          $driftEv = $events | Where-Object { $_.event -eq 'disturbance_started' } | Select-Object -First 1
          if ($driftEv -and $driftEv.wall_ts) {
            $tsStr = [string]$driftEv.wall_ts
            if ($tsStr -notmatch '(Z|[+-]\d\d:\d\d)$') { $tsStr = $tsStr.Replace(' ', 'T') + 'Z' }
            $driftWallUtc = [DateTimeOffset]::Parse($tsStr).UtcDateTime
            Write-Output ("[take:{0}] disturbance_started at {1}; waiting until drift+60 s..." -f $Label, $driftWallUtc.ToString('o'))
          }
        }
        if ($null -ne $driftWallUtc) {
          $sinceDrift = ((Get-Date).ToUniversalTime() - $driftWallUtc).TotalSeconds
          if ($sinceDrift -ge 60.0) {
            Write-Output ("[take:{0}] Reached drift+60 s ({1:N1} s)." -f $Label, $sinceDrift)
            $stopReason = 'drift_plus_60s'
            break
          }
        }
      }
    } catch {
      $backendPollErrors++
    }
    Start-Sleep -Seconds 2
  }

  if ($stopReason -eq 'unknown') {
    Write-Output ("[take:{0}] Timeout reached ({1} s)." -f $Label, $TimeoutSec)
    $stopReason = 'timeout'
  }

  # 5. Wait 5 s, stop OBS recording, run run-summary.ps1
  Write-Output ("[take:{0}] Step 5/7: Waiting 5 s before stopping OBS recording..." -f $Label)
  Start-Sleep -Seconds 5
  $obsStop = Stop-ObsRecording -StatePath $obsStateFile
  $obsActive = $false
  Write-Output ("[take:{0}] OBS recording stopped: {1}" -f $Label, $obsStop.output_path)
} finally {
  if ($obsActive) {
    Write-Output ("[take:{0}] Cleanup: stopping OBS recording..." -f $Label)
    try {
      $obsStop = Stop-ObsRecording -StatePath $obsStateFile
      $obsActive = $false
    } catch {
      Write-Warning ("OBS cleanup stop error: {0}" -f $_.Exception.Message)
    }
  }
  if ($null -ne $watchProc) {
    if (-not $watchProc.HasExited) {
      # Give watch-run.ps1 up to 8 s to finish flushing displacement JSON if a run occurred
      if ($runId) {
        $null = $watchProc.WaitForExit(8000)
      }
      if (-not $watchProc.HasExited) {
        try { Stop-Process -Id $watchProc.Id -Force -ErrorAction SilentlyContinue } catch {}
      }
    }
  }
}

if ($runId) {
  Write-Output ("[take:{0}] Running run-summary.ps1 for {1}..." -f $Label, $runId)
  try {
    & (Join-Path $PSScriptRoot 'run-summary.ps1') -RunId $runId
  } catch {
    Write-Warning ("run-summary.ps1 failed: {0}" -f $_.Exception.Message)
  }
} else {
  Write-Output ("[take:{0}] No replay was started during this take; skipping run-summary.ps1." -f $Label)
}

# 6 & 7. Save m8_out/takes/<label>.json + compute & print take verdict
Write-Output ("[take:{0}] Step 6-7/7: Saving {1} and computing take verdict..." -f $Label, $takeJsonPath)

$metaObj = [ordered]@{
  label                      = $Label
  mode                       = 'live'
  run_id                     = $runId
  stop_reason                = $stopReason
  video_path                 = if ($obsStop) { $obsStop.output_path } else { $null }
  recording_start_utc        = if ($obsStart) { $obsStart.recording_start_utc } else { $null }
  recording_start_utc_source = if ($obsStart) { $obsStart.start_utc_source } else { $null }
  recording_stop_utc         = if ($obsStop) { $obsStop.recording_stop_utc } else { (Get-Date).ToUniversalTime().ToString('o') }
  obs_video                  = if ($obsStart) { $obsStart.video } else { $null }
  obs_stats                  = if ($obsStop) { $obsStop.obs_stats } else { $null }
  backend_poll_max_gap_s     = [math]::Round($backendMaxGapS, 2)
  backend_poll_errors        = $backendPollErrors
}
$metaTmp = Join-Path $takesDir (".meta-{0}.json" -f $Label)
$metaObj | ConvertTo-Json -Depth 6 | Set-Content -Path $metaTmp -Encoding UTF8

$pyCode = @'
import json, pathlib, sys, urllib.request
from datetime import datetime, timezone

root = pathlib.Path(sys.argv[1])
meta_path = pathlib.Path(sys.argv[2])
out_path = pathlib.Path(sys.argv[3])

meta = json.loads(meta_path.read_text(encoding='utf-8-sig'))
try:
    meta_path.unlink()
except Exception:
    pass

label = meta['label']
run_id = meta.get('run_id')

def parse_ts(s):
    if not s:
        return None
    txt = str(s).strip().replace(' ', 'T')
    if txt.endswith('Z'):
        txt = txt[:-1] + '+00:00'
    dt = datetime.fromisoformat(txt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()

def det(e):
    if not e:
        return {}
    d = e.get('detail')
    if isinstance(d, str):
        try:
            return json.loads(d)
        except Exception:
            return {}
    return d if isinstance(d, dict) else {}

events = []
if run_id:
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:8000/runs/{run_id}/events', timeout=8) as r:
            events = json.load(r)
    except Exception:
        events = []

def first_ev(names):
    for e in events:
        if e.get('event') in names:
            return e
    return None

start_ev   = first_ev(('run_started',))
base_ev    = first_ev(('baseline', 'baseline_ready', 'baseline_complete'))
alert_ev   = first_ev(('alert_raised',))
prop_ev    = first_ev(('proposed',))
dec_ev     = first_ev(('approved', 'rejected', 'expired'))
ack_ev     = first_ev(('ack_accepted',))
mode_ev    = first_ev(('mode_observed',))
drift_ev   = first_ev(('disturbance_started',))
restore_ev = first_ev(('disturbance_restored',))

# Read manual summary (from run-summary.ps1 + watch-run.ps1) if available
manual_summary = {}
if run_id:
    ms_path = root / 'm8_out' / 'manual' / f'{run_id}-summary.json'
    if ms_path.exists():
        try:
            manual_summary = json.loads(ms_path.read_text(encoding='utf-8-sig'))
        except Exception:
            manual_summary = {}

# Inspect bridge-*.jsonl (read-only) for restore timestamp, ramp steps, and camera RPC gaps
ramp_steps = manual_summary.get('ramp_steps', 0)
ramp_max_m = manual_summary.get('ramp_max_m', 0.0)
restore_confirmed = bool(manual_summary.get('restore_confirmed', False))
restore_utc = restore_ev.get('wall_ts') if restore_ev else None

t_alert = parse_ts(alert_ev.get('wall_ts')) if alert_ev else None
t_prop  = parse_ts(prop_ev.get('wall_ts')) if prop_ev else None
t_dec   = parse_ts(dec_ev.get('wall_ts')) if dec_ev else None
t_mode  = parse_ts(mode_ev.get('wall_ts')) if mode_ev else None
t_drift = parse_ts(drift_ev.get('wall_ts')) if drift_ev else None

# Camera stall window: [alert, mode_observed + 20 s] (or [alert, decision + 20 s] if no mode_observed, e.g. Run B)
cam_win_start = t_alert
cam_win_end = (t_mode + 20.0) if t_mode is not None else ((t_dec + 20.0) if t_dec is not None else ((t_drift + 20.0) if t_drift is not None else None))
cam_ok_ts = []
cam_max_rpc_ms = None

log_files = sorted((root / 'logs').glob('bridge-*.jsonl'))
if log_files and (run_id or cam_win_start is not None):
    # Read only the latest 2 bridge log files to stay fast
    for logf in log_files[-2:]:
        try:
            lines = logf.read_text(encoding='utf-8-sig').splitlines()
        except Exception:
            continue
        in_run = False
        steps_seen = 0
        max_g = 0.0
        for line in lines:
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            ev = r.get('event')
            if run_id and ev == 'disturbance_started' and r.get('run_id') == run_id:
                in_run = True
                steps_seen = 0
                max_g = 0.0
            elif in_run:
                if ev == 'disturbance_step':
                    steps_seen += 1
                    max_g = max(max_g, float(r.get('glitch_m', 0.0)))
                elif ev == 'disturbance_restored':
                    restore_confirmed = True
                    if not restore_utc:
                        restore_utc = r.get('utc')
                    ramp_steps = max(ramp_steps, steps_seen)
                    ramp_max_m = max(ramp_max_m, max_g)
                    in_run = False
                elif ev == 'disturbance_started' and r.get('run_id') != run_id:
                    ramp_steps = max(ramp_steps, steps_seen)
                    ramp_max_m = max(ramp_max_m, max_g)
                    in_run = False
            if cam_win_start is not None and cam_win_end is not None:
                if ev == 'airsim_rpc_end' and r.get('role') == 'camera' and r.get('method') in ('simGetImage', 'simGetImages') and r.get('outcome') == 'ok':
                    ts = parse_ts(r.get('utc'))
                    if ts is not None and cam_win_start <= ts <= cam_win_end:
                        cam_ok_ts.append(ts)
                        dur = r.get('duration_ms')
                        if isinstance(dur, (int, float)):
                            cam_max_rpc_ms = dur if cam_max_rpc_ms is None else max(cam_max_rpc_ms, dur)
        if in_run:
            ramp_steps = max(ramp_steps, steps_seen)
            ramp_max_m = max(ramp_max_m, max_g)

camera_gap_info = {
    'measured': False,
    'status': 'not measured',
    'max_camera_stall_s': None,
    'camera_rpc_count': len(cam_ok_ts),
    'camera_max_rpc_ms': round(cam_max_rpc_ms, 1) if cam_max_rpc_ms is not None else None,
    'window_start_utc': datetime.fromtimestamp(cam_win_start, tz=timezone.utc).isoformat() if cam_win_start else None,
    'window_end_utc': datetime.fromtimestamp(cam_win_end, tz=timezone.utc).isoformat() if cam_win_end else None,
    'backend_poll_max_gap_s': meta.get('backend_poll_max_gap_s'),
    'backend_poll_errors': meta.get('backend_poll_errors'),
}
if cam_win_start is not None and cam_win_end is not None and len(cam_ok_ts) >= 2:
    cam_ok_ts.sort()
    gaps = [cam_ok_ts[0] - cam_win_start, cam_win_end - cam_ok_ts[-1]]
    for i in range(1, len(cam_ok_ts)):
        gaps.append(cam_ok_ts[i] - cam_ok_ts[i - 1])
    max_stall = round(max(gaps), 3)
    camera_gap_info['measured'] = True
    camera_gap_info['max_camera_stall_s'] = max_stall
    camera_gap_info['status'] = 'PASS' if max_stall <= 3.0 else 'FAIL'

decision_type = dec_ev.get('event') if dec_ev else 'none'
disp = manual_summary.get('displacement') or {}

# Compute Take Verdict
reasons = []
label_upper = label.upper()
is_a = label_upper.startswith('A')
is_b = label_upper.startswith('B')

if not run_id:
    reasons.append('no replay run recorded')
else:
    if t_prop is None or t_drift is None:
        reasons.append('missing proposal or disturbance_started timestamp')
    elif not (t_prop < t_drift):
        reasons.append(f'proposal arrived after disturbance_started ({round(t_prop - t_drift, 2)} s)')

    if is_a:
        if decision_type != 'approved':
            reasons.append(f'expected approved decision for {label}, got {decision_type}')
        if ack_ev is None:
            reasons.append('missing ack_accepted event')
        if mode_ev is None:
            reasons.append('missing mode_observed event')
    elif is_b:
        if decision_type != 'rejected':
            reasons.append(f'expected rejected decision for {label}, got {decision_type}')
    else:
        if decision_type == 'approved':
            if ack_ev is None:
                reasons.append('missing ack_accepted event')
            if mode_ev is None:
                reasons.append('missing mode_observed event')
        elif decision_type != 'rejected':
            reasons.append(f'no valid operator decision recorded ({decision_type})')

    if ramp_steps != 30:
        reasons.append(f'ramp steps {ramp_steps}/30 (expected 30/30)')
    if not restore_confirmed:
        reasons.append('disturbance restore not confirmed')

    if camera_gap_info['measured'] and camera_gap_info['max_camera_stall_s'] > 3.0:
        reasons.append(f"camera stall {camera_gap_info['max_camera_stall_s']} s > 3.0 s between alert and mode_observed+20 s")

verdict = 'GOOD' if len(reasons) == 0 else 'RETAKE'

result = {
    'label': label,
    'mode': 'live',
    'verdict': verdict,
    'verdict_reasons': reasons,
    'video_path': meta.get('video_path'),
    'recording_start_utc': meta.get('recording_start_utc'),
    'recording_start_utc_source': meta.get('recording_start_utc_source'),
    'recording_stop_utc': meta.get('recording_stop_utc'),
    'stop_reason': meta.get('stop_reason'),
    'run_id': run_id,
    'scenario': det(start_ev).get('scenario_id') if start_ev else manual_summary.get('scenario'),
    'operator': (dec_ev.get('actor') if dec_ev else None) or manual_summary.get('operator'),
    'events': {
        'run_start': start_ev.get('wall_ts') if start_ev else None,
        'baseline': base_ev.get('wall_ts') if base_ev else None,
        'alert': alert_ev.get('wall_ts') if alert_ev else None,
        'proposal': prop_ev.get('wall_ts') if prop_ev else None,
        'decision': dec_ev.get('wall_ts') if dec_ev else None,
        'ack': ack_ev.get('wall_ts') if ack_ev else None,
        'mode_observed': mode_ev.get('wall_ts') if mode_ev else None,
        'disturbance_started': drift_ev.get('wall_ts') if drift_ev else None,
        'restore': restore_utc,
    },
    'decision_type': decision_type,
    'ack_ms': det(ack_ev).get('ack_ms') if ack_ev else manual_summary.get('ack_ms'),
    'observed_mode': det(mode_ev).get('observed_mode') if mode_ev else manual_summary.get('observed_mode'),
    'observed_ms': det(mode_ev).get('observed_ms') if mode_ev else manual_summary.get('observed_ms'),
    'ramp_steps': ramp_steps,
    'ramp_max_m': ramp_max_m,
    'restore_confirmed': restore_confirmed,
    'displacement': {
        'plus30_m': disp.get('plus30_m'),
        'plus60_m': disp.get('plus60_m'),
        'max_m': disp.get('max_m'),
        'samples': disp.get('samples'),
    },
    'camera_backend_gaps': camera_gap_info,
    'obs_video': meta.get('obs_video'),
    'obs_stats': meta.get('obs_stats'),
}

out_path.write_text(json.dumps(result, indent=2), encoding='utf-8')

print('============================================================')
print(f"TAKE VERDICT [{label}]: {verdict}")
if reasons:
    for r in reasons:
        print(f"  - REASON: {r}")
print('------------------------------------------------------------')
print(f"Video path          : {result['video_path']}")
print(f"Recording start UTC : {result['recording_start_utc']}")
print(f"Run ID              : {run_id}")
print(f"Decision            : {decision_type} (ACK={result['ack_ms']} ms, mode={result['observed_mode']})")
print(f"Ramp / Restore      : {ramp_steps}/30 | restore={restore_confirmed}")
print(f"Displacement        : +30s={result['displacement']['plus30_m']} m | +60s={result['displacement']['plus60_m']} m")
cam_msg = f"{camera_gap_info['max_camera_stall_s']} s ({camera_gap_info['status']})" if camera_gap_info['measured'] else camera_gap_info['status']
print(f"Camera stall check  : {cam_msg} | backend max poll gap={camera_gap_info['backend_poll_max_gap_s']} s")
print(f"Saved               : {out_path}")
print('============================================================')
'@

$pyCode | & $py - $root $metaTmp $takeJsonPath
exit 0
