# Forewarn M8u Clean Simulator Restart (resets AirSim origin & eliminates home drift)
# Order: best-effort /reset -> AirSim first -> SITL -> bridge -> supervisor -> start --fps 20 -> wait EKF/GPS -> /prepare -> preflight.
# Reads tokens from .env into memory only; never prints secrets.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $root '.env'
$py = Join-Path $root '.venv-airsim\Scripts\python.exe'

$cfg = @{}
if (Test-Path $envPath) {
  Get-Content $envPath | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith('#') -and $line.Contains('=')) {
      $p = $line.Split('=', 2)
      $cfg[$p[0].Trim()] = $p[1].Trim().Trim('"').Trim("'")
    }
  }
}
$bridgeToken = $cfg['BRIDGE_TOKEN']
$opToken = $cfg['OPERATOR_TOKEN']

# 0. Stop any active replay
try {
  $cur = Invoke-RestMethod -Uri "http://127.0.0.1:8000/runs/current" -TimeoutSec 3
  if ($null -ne $cur -and $cur -ne 'null' -and $cur.run_id) {
    Write-Output "Stopping active replay $($cur.run_id)..."
    $null = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/runs/$($cur.run_id)/stop" -Headers @{
      'X-Operator-Token' = $opToken
      'X-Operator-Name'  = 'restart-sim'
    } -TimeoutSec 10
  }
} catch {}

# 1. Best-effort bridge /reset (restores any pending glitch parameter)
try {
  Write-Output "Calling bridge /reset (best effort)..."
  $null = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8700/reset" -Headers @{
    'X-Bridge-Token' = $bridgeToken
  } -TimeoutSec 20
} catch {
  Write-Output "Bridge /reset skipped (bridge unavailable or busy)."
}

# 2. Clean stop: signal supervisor, then AirSim FIRST, then SITL, then bridge/supervisor
Write-Output "Stopping simulator stack cleanly (AirSim -> SITL -> bridge -> supervisor)..."
Set-Content -Path (Join-Path $root 'm8_out\verify-stop') -Value "stop"
Start-Sleep -Seconds 5
Get-Process -Name "*AbandonedPark*" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
wsl -d Ubuntu-22.04 -u ardu -- bash -lc "pkill -f '[s]im_vehicle.py|[a]rducopter|[m]avproxy.py' || true"
$leftover = Get-CimInstance Win32_Process | Where-Object {
  $_.Name -eq 'python.exe' -and ($_.CommandLine -match 'drone_bridge\.bridge|verify_simulator\.py')
}
foreach ($proc in $leftover) {
  Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 2

# 3. Ensure overview AirSim settings are active (preserving original backup)
$overviewCfg = Join-Path $root 'm4_out\settings-mode-a-overview.json'
$airsimDst = Join-Path $env:USERPROFILE 'Documents\AirSim\settings.json'
if (Test-Path $overviewCfg) {
  if ((Test-Path $airsimDst) -and -not (Test-Path "$airsimDst.m8s.bak")) {
    Copy-Item $airsimDst "$airsimDst.m8s.bak"
  }
  Copy-Item $overviewCfg $airsimDst -Force
}

# 4. Start fresh simulator supervisor (--fps 20)
Write-Output "Starting fresh simulator supervisor (--fps 20)..."
$supScript = Join-Path $root 'm8_out\verify_simulator.py'
Start-Process -FilePath $py -ArgumentList "-u", $supScript, "--fps", "20" -WorkingDirectory $root -WindowStyle Minimized

# 5. Wait for bridge sitl_ok + EKF3 GPS lock
Write-Output "Waiting for AirSim, SITL, bridge, and EKF3 GPS lock..."
$ready = $false
for ($i = 0; $i -lt 90; $i++) {
  try {
    $st = Invoke-RestMethod -Uri "http://127.0.0.1:8700/state" -Headers @{ 'X-Bridge-Token' = $bridgeToken } -TimeoutSec 3
    $hasGps = ($st.last_statustext -join "`n") -match 'using GPS'
    if ($st.sitl_ok -and $hasGps) {
      Write-Output "Fresh stack + EKF3 GPS ready (alt=$([math]::Round($st.relative_alt_m,2)) m)."
      $ready = $true
      break
    }
  } catch {}
  Start-Sleep -Seconds 2
}
if (-not $ready) {
  Write-Error "Simulator stack did not reach EKF3 GPS ready within 180 s."
  exit 1
}

# 6. Prepare drone to 20 m LOITER
Write-Output "Calling bridge /prepare..."
$prep = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8700/prepare" -Headers @{
  'X-Bridge-Token' = $bridgeToken
} -TimeoutSec 120
Write-Output ("Prepare result: ok={0}, mode={1}, alt={2:N2} m" -f $prep.ok, $prep.state.mode, $prep.state.relative_alt_m)

# 7. Run preflight
Write-Output "Running preflight..."
& (Join-Path $PSScriptRoot 'preflight.ps1')
exit $LASTEXITCODE
