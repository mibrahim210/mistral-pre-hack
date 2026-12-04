# Forewarn M8s Between-Runs Reset & Prepare Helper
# Stops any active replay -> bridge /reset -> waits disarm -> /prepare -> reruns preflight.
# Reads tokens from .env into memory only; never prints secrets.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $root '.env'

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

# 1. Stop active replay if any
Write-Output "Step 1: Checking /runs/current..."
$cur = Invoke-RestMethod -Uri "http://localhost:8000/runs/current" -TimeoutSec 5
if ($null -ne $cur -and $cur -ne 'null' -and $cur.run_id) {
  Write-Output "Stopping active run $($cur.run_id)..."
  $null = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/runs/$($cur.run_id)/stop" -Headers @{
    'X-Operator-Token' = $opToken
    'X-Operator-Name'  = 'between-runs'
  } -TimeoutSec 10
} else {
  Write-Output "No active replay."
}

# 2. Bridge /reset
Write-Output "Step 2: Calling bridge /reset..."
$resetResp = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8700/reset" -Headers @{
  'X-Bridge-Token' = $bridgeToken
} -TimeoutSec 90
Write-Output ("Reset result: ok={0}, restored={1}, armed={2}" -f $resetResp.ok, $resetResp.restored, $resetResp.armed)

# 3. Wait for disarm (up to 60 s)
Write-Output "Step 3: Waiting for disarm..."
$disarmed = $false
for ($i = 0; $i -lt 60; $i++) {
  $st = Invoke-RestMethod -Uri "http://127.0.0.1:8700/state" -Headers @{ 'X-Bridge-Token' = $bridgeToken } -TimeoutSec 5
  if (-not $st.armed -and -not $st.disturbance_active -and -not $st.pending_restore) {
    $disarmed = $true
    Write-Output ("Disarmed cleanly (mode={0}, alt={1:N2} m, glitch={2:N2} m)." -f $st.mode, $st.relative_alt_m, $st.glitch_m)
    break
  }
  Start-Sleep -Seconds 1
}
if (-not $disarmed) {
  Write-Error "Drone did not disarm cleanly within 60 s."
  exit 1
}

# 4. Check home drift before preparing; auto-restart simulator if > 3 m from first-boot home
$stPost = Invoke-RestMethod -Uri "http://127.0.0.1:8700/state" -Headers @{ 'X-Bridge-Token' = $bridgeToken } -TimeoutSec 5
$homeRef = if ($stPost.scene -and $stPost.scene.first_boot_home_ned -and $stPost.scene.first_boot_home_ned.Count -ge 2) {
  $stPost.scene.first_boot_home_ned
} else { @(0.0, 0.0, 0.0) }
if ($stPost.true_ned -and $stPost.true_ned.Count -ge 2) {
  $driftM = [math]::Sqrt([math]::Pow([double]$stPost.true_ned[0] - [double]$homeRef[0], 2) + [math]::Pow([double]$stPost.true_ned[1] - [double]$homeRef[1], 2))
  if ($driftM -gt 3.0) {
    Write-Output ("Home drift detected ({0:N2} m > 3.0 m). Calling restart-sim.ps1 to reset origin..." -f $driftM)
    & (Join-Path $PSScriptRoot 'restart-sim.ps1')
    exit $LASTEXITCODE
  }
}

# 5. Bridge /prepare
Write-Output "Step 4: Calling bridge /prepare (takeoff to 20 m LOITER)..."
$prepResp = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8700/prepare" -Headers @{
  'X-Bridge-Token' = $bridgeToken
} -TimeoutSec 120
Write-Output ("Prepare result: ok={0}, mode={1}, alt={2:N2} m" -f $prepResp.ok, $prepResp.state.mode, $prepResp.state.relative_alt_m)

# 6. Rerun preflight
Write-Output "Step 5: Running preflight..."
& (Join-Path $PSScriptRoot 'preflight.ps1')
exit $LASTEXITCODE
