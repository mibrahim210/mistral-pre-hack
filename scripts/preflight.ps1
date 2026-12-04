# Forewarn M8s Operator Preflight Check
# Prints PASS/FAIL per line, never prints secrets.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $root '.env'
$failures = 0

function Check([string]$label, [bool]$ok, [string]$detail = '') {
  if ($ok) {
    if ($detail) { Write-Output "[PASS] $label ($detail)" } else { Write-Output "[PASS] $label" }
  } else {
    $script:failures++
    if ($detail) { Write-Output "[FAIL] $label ($detail)" } else { Write-Output "[FAIL] $label" }
  }
}

# Read .env into memory only (never print secrets)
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
$expectedTraces = if ($cfg['BRIDGE_SCENE_TRACES']) { $cfg['BRIDGE_SCENE_TRACES'] } else { 'off' }
$expectedSerialize = if ($cfg['BRIDGE_AIRSIM_SERIALIZE']) { $cfg['BRIDGE_AIRSIM_SERIALIZE'] } else { 'on' }

# 1. Core Docker services healthy
try {
  $psLines = docker compose -f (Join-Path $root 'docker-compose.yml') ps --format json | ConvertFrom-Json
  $byService = @{}
  foreach ($item in $psLines) { $byService[$item.Service] = $item }
  foreach ($svc in @('clickhouse', 'backend', 'frontend')) {
    $s = $byService[$svc]
    $healthy = ($null -ne $s) -and ($s.State -eq 'running') -and ($s.Health -eq 'healthy')
    $detail = if ($s) { "$($s.State)/$($s.Health)" } else { 'missing' }
    Check "Core service: $svc" $healthy $detail
  }
} catch {
  Check "Core Docker services" $false "docker compose ps failed"
}

# 2. Backend /health (agent_mode=mistral, drone_mode=bridge)
$health = $null
try {
  $health = Invoke-RestMethod -Uri "http://localhost:8000/health" -TimeoutSec 5
  Check "Backend /health ok" ([bool]$health.ok -and [bool]$health.clickhouse) "clickhouse=$($health.clickhouse)"
  Check "Backend mode mistral/bridge" ($health.agent_mode -eq 'mistral' -and $health.drone_mode -eq 'bridge') "agent=$($health.agent_mode), drone=$($health.drone_mode)"
} catch {
  Check "Backend /health" $false "unreachable"
}

# 3. /runs/current = no replay
try {
  $cur = Invoke-RestMethod -Uri "http://localhost:8000/runs/current" -TimeoutSec 5
  $noReplay = ($null -eq $cur) -or ($cur -eq 'null')
  $detail = if ($noReplay) { 'no active replay' } else { "active run_id=$($cur.run_id)" }
  Check "No active replay (/runs/current)" $noReplay $detail
} catch {
  Check "No active replay (/runs/current)" $false "request failed"
}

# 4. AirSim RPC port 41451 responding
$airsimPortOk = $false
try {
  $tcp = New-Object System.Net.Sockets.TcpClient
  $iar = $tcp.BeginConnect('127.0.0.1', 41451, $null, $null)
  if ($iar.AsyncWaitHandle.WaitOne(2000, $false) -and $tcp.Connected) {
    $airsimPortOk = $true
  }
  $tcp.Close()
} catch {}
Check "AirSim RPC port 41451 responding" $airsimPortOk

# 5. Bridge /state checks
$state = $null
try {
  $state = Invoke-RestMethod -Uri "http://127.0.0.1:8700/state" -Headers @{ 'X-Bridge-Token' = $bridgeToken } -TimeoutSec 5
  Check "Bridge sitl_ok" ([bool]$state.sitl_ok)
  Check "Drone armed" ([bool]$state.armed) "armed=$($state.armed)"
  Check "Drone mode LOITER" ($state.mode -eq 'LOITER') "mode=$($state.mode)"
  $alt = [double]$state.relative_alt_m
  Check "Hover altitude ~20 m" ($alt -ge 18.0 -and $alt -le 22.0) ("{0:N2} m" -f $alt)
  $age = [double]$state.telemetry_age_s
  Check "Fresh telemetry (<3 s)" ($age -lt 3.0) ("{0:N2} s" -f $age)
  $glitch = [double]$state.glitch_m
  Check "GPS glitch zero" ([math]::Abs($glitch) -lt 1e-6) ("{0:N2} m" -f $glitch)
  Check "No active disturbance" (-not [bool]$state.disturbance_active)
  Check "No pending restore" (-not [bool]$state.pending_restore)
  $hasTruth = ($null -ne $state.true_ned) -and ($state.true_ned.Count -eq 3)
  Check "Fresh AirSim ground truth" $hasTruth
  $flags = $state.stability_flags
  $flagsOk = ($null -ne $flags) -and ($flags.traces -eq $expectedTraces) -and ($flags.serialize -eq $expectedSerialize)
  Check "Stability flags active" $flagsOk "traces=$($flags.traces), serialize=$($flags.serialize); expected=$expectedTraces/$expectedSerialize"
} catch {
  Check "Bridge /state" $false "unreachable or rejected"
}

# 6. Chase + front camera frame fetch OK
foreach ($cam in @(@{ name='chase'; url='http://localhost:8000/drone/camera/chase/frame' }, @{ name='front'; url='http://localhost:8000/drone/camera/front' })) {
  $camOk = $false
  $camDetail = ''
  try {
    $resp = Invoke-WebRequest -Uri $cam.url -TimeoutSec 5 -UseBasicParsing
    $bytes = $resp.RawContentStream.ToArray()
    if ($resp.StatusCode -eq 200 -and $bytes.Length -gt 8 -and $bytes[0] -eq 0x89 -and $bytes[1] -eq 0x50) {
      $camOk = $true
      $camDetail = "$($bytes.Length) B PNG"
    } else {
      $camDetail = "HTTP $($resp.StatusCode), $($bytes.Length) B"
    }
  } catch {
    $camDetail = "fetch failed"
  }
  Check "Camera fetch: $($cam.name)" $camOk $camDetail
}

# 7. Current CPU headroom (2 s average)
try {
  $samples = (Get-Counter '\Processor(_Total)\% Processor Time' -SampleInterval 1 -MaxSamples 2).CounterSamples
  $cpuPct = ($samples | Measure-Object -Property CookedValue -Average).Average
  $headroom = [math]::Max(0.0, 100.0 - $cpuPct)
  Check "CPU headroom check" ($cpuPct -lt 98.0) ("CPU={0:N1}%, headroom={1:N1}%" -f $cpuPct, $headroom)
} catch {
  Check "CPU headroom check" $false "counter unavailable"
}

Write-Output ""
if ($failures -eq 0) {
  Write-Output "READY FOR OPERATOR"
  exit 0
} else {
  Write-Output "NOT READY ($failures failure(s))"
  exit 1
}
