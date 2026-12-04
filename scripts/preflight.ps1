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
  $cur = Invoke-RestMethod -Uri "http://127.0.0.1:8000/runs/current" -TimeoutSec 5
  $noReplay = ($null -eq $cur) -or ($cur -eq 'null') -or ($cur.status -ne 'running')
  $detail = if ($noReplay) { if ($cur -and $cur.run_id) { "last run $($cur.run_id) status=$($cur.status)" } else { 'no active replay' } } else { "active run_id=$($cur.run_id)" }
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
  $dressingFlag = if ($flags.dressing) { $flags.dressing } else { 'off' }
  $debrisFlag = if ($flags.debris) { $flags.debris } else { 'off' }
  $gradeFlag = if ($envMap.ContainsKey('NEXT_PUBLIC_SIM_GRADE')) { $envMap['NEXT_PUBLIC_SIM_GRADE'] } else { 'off' }
  Check "M8v visual flags" $true "dressing=$dressingFlag, debris=$debrisFlag, display_grade=$gradeFlag, onboard_hud=on"

  # Home drift check: FAIL if take-off / hover point > 3 m from first-boot home (or origin)
  $homeRef = if ($state.scene -and $state.scene.first_boot_home_ned -and $state.scene.first_boot_home_ned.Count -ge 2) {
    $state.scene.first_boot_home_ned
  } else { @(0.0, 0.0, 0.0) }
  $curPos = if ($state.scene -and $state.scene.hover_ned -and $state.scene.hover_ned.Count -ge 2) {
    $state.scene.hover_ned
  } elseif ($hasTruth) { $state.true_ned } else { $null }
  if ($null -ne $curPos) {
    $driftM = [math]::Sqrt([math]::Pow([double]$curPos[0] - [double]$homeRef[0], 2) + [math]::Pow([double]$curPos[1] - [double]$homeRef[1], 2))
    $driftOk = $driftM -le 3.0
    $driftDetail = if ($driftOk) { "{0:N2} m from first-boot home" -f $driftM } else { "{0:N2} m > 3.0 m - restart simulator to reset origin" -f $driftM }
    Check "Home drift (<=3 m from first-boot home)" $driftOk $driftDetail
  } else {
    Check "Home drift (<=3 m from first-boot home)" $false "position unavailable"
  }
} catch {
  Check "Bridge /state" $false "unreachable or rejected"
}

# 6. Overview, chase, and front camera frame fetch OK + Scene visibility check on overview
$overviewBytes = $null
foreach ($cam in @(
  @{ name='overview'; url='http://127.0.0.1:8000/drone/camera/overview/frame' },
  @{ name='chase';    url='http://127.0.0.1:8000/drone/camera/chase/frame' },
  @{ name='front';    url='http://127.0.0.1:8000/drone/camera/front' }
)) {
  $camOk = $false
  $camDetail = ''
  try {
    $resp = Invoke-WebRequest -Uri $cam.url -TimeoutSec 5 -UseBasicParsing
    $bytes = $resp.RawContentStream.ToArray()
    if ($resp.StatusCode -eq 200 -and $bytes.Length -gt 8 -and $bytes[0] -eq 0x89 -and $bytes[1] -eq 0x50) {
      $camOk = $true
      $camDetail = "$($bytes.Length) B PNG"
      if ($cam.name -eq 'overview') { $overviewBytes = $bytes }
    } else {
      $camDetail = "HTTP $($resp.StatusCode), $($bytes.Length) B"
    }
  } catch {
    $camDetail = "fetch failed"
  }
  Check "Camera fetch: $($cam.name)" $camOk $camDetail
}

# Scene visible check on overview frame (mean luminance in [40, 210] and contrast std >= 12)
if ($null -ne $overviewBytes) {
  try {
    $tmpPng = Join-Path $root 'm8_out\preflight-overview.png'
    [System.IO.File]::WriteAllBytes($tmpPng, $overviewBytes)
    $pyExe = Join-Path $root '.venv-airsim\Scripts\python.exe'
    $visJson = & $pyExe -c "import sys,struct,zlib,math,json,pathlib; png=pathlib.Path(sys.argv[1]).read_bytes(); w,h,bit,ct=struct.unpack('>IIBB',png[16:26]); pos=8; idat=b'';
while pos<len(png):
 ln=struct.unpack('>I',png[pos:pos+4])[0]; tag=png[pos+4:pos+8]
 if tag==b'IDAT': idat+=png[pos+8:pos+8+ln]
 pos+=12+ln
raw=zlib.decompress(idat); bpp={0:1,2:3,6:4}.get(ct,3); st=w*bpp; prev=bytearray(st); vals=[]
for y in range(h):
 ft=raw[y*(st+1)]; row=bytearray(raw[y*(st+1)+1:(y+1)*(st+1)])
 if ft==1:
  for i in range(bpp,st): row[i]=(row[i]+row[i-bpp])&255
 elif ft==2:
  for i in range(st): row[i]=(row[i]+prev[i])&255
 elif ft==3:
  for i in range(st): row[i]=(row[i]+(((row[i-bpp] if i>=bpp else 0)+prev[i])>>1))&255
 elif ft==4:
  for i in range(st):
   a=row[i-bpp] if i>=bpp else 0; b=prev[i]; c=prev[i-bpp] if i>=bpp else 0; p=a+b-c; pa,pb,pc=abs(p-a),abs(p-b),abs(p-c); pr=a if pa<=pb and pa<=pc else (b if pb<=pc else c); row[i]=(row[i]+pr)&255
 prev=row
 if y%8==0:
  for x in range(0,w,8):
   o=x*bpp; vals.append(0.299*row[o]+0.587*row[o+1]+0.114*row[o+2] if bpp>=3 else row[o])
m=sum(vals)/len(vals); s=math.sqrt(sum((v-m)**2 for v in vals)/len(vals)); print(json.dumps({'mean':round(m,1),'std':round(s,1)}))" $tmpPng
    $vis = $visJson | ConvertFrom-Json
    $visOk = ($vis.mean -ge 40.0 -and $vis.mean -le 210.0 -and $vis.std -ge 12.0)
    Check "Scene visible (overview luminance/contrast)" $visOk "luma_mean=$($vis.mean), luma_std=$($vis.std) (target mean 40..210, std >=12)"
  } catch {
    Check "Scene visible (overview luminance/contrast)" $false "analysis failed"
  }
} else {
  Check "Scene visible (overview luminance/contrast)" $false "no overview frame"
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
