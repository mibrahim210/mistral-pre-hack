# M4 simulator spike — 2 December 2026 (Europe/Paris)

**FINAL DECISION: MODE A. A1–A6 PASS with the evidence and limitations in the
final Attempt 4 section below.** The corrected live run demonstrated normal
arming, 20 m takeoff/hover, GPS-induced drift, ALT_HOLD and LAND transitions.
All task simulator/SITL processes are now stopped. ClickHouse and MinIO remain
running. Earlier STOP/pause/pending decisions below are retained as history.
The original attempt and its evidence are retained unchanged below.

## Attempt 1 decision (historical)

**STOP — neither Mode A nor Mode B qualified on this machine in this session.**
Mode A prerequisites fail on the installed WSL environment. The correct Windows
AirSim binary fails A1: the launcher has an Error window and RPC 41451 never
opened within 60 seconds. Following the user's A1/A2 stop rule, no flight was
attempted and no Windows prerequisites were installed. Use the user-specified
**2D map fallback** for tonight unless a separate, authorized prerequisite fix
is undertaken. Gazebo was not installed or tested.

**A/B selection: Mode B is the fallback candidate, NOT a working/approved demo.**
It cannot be declared usable until A1 and A2 are rerun and pass. Mode A is closed
for this session; no further debugging or build attempts are pending.

The eventual Mode B demo must be called a **scripted workflow demo**, with no
ArduPilot, physical GPS-jamming, or measured autopilot-fallback claims. These
scripts are simulator probes, not the forecast/agent/Approve application.
The application still needs an explicit human Approve gate before commands.

## Versions and machine

- Windows 11; 16,856,203,264 bytes physical RAM; 8 logical processors.
- Intel Iris Xe and NVIDIA RTX 3070 Laptop GPU (8,192 MiB VRAM).
- AirSim requested release: **v1.8.1-windows**, release commit `9623514`.
  Asset `AbandonedPark.zip`, 1,269,678,666 bytes.
- Python **3.11.0**, separate `.venv-airsim`; data `.venv` untouched.
- airsim 1.8.1; numpy 1.26.4; opencv-contrib-python 4.11.0.86;
  msgpack-rpc-python 0.4.1; msgpack-python 0.5.6; tornado 4.5.3;
  pymavlink 2.4.50. Full resolved set: `requirements-airsim.txt`.
- WSL2 distro `Ubuntu-18.04`, Ubuntu 18.04.5, Python 3.6.9, default user root.
- ArduPilot shallow clone `/root/m4-ardupilot` at
  `ed68f4e6aa8e8657f524dfa33469372694758793`. **Not built or flown.**
- Docker container `clickhouse` running on host TCP 8123 and 9009.
  MinIO still uses 9000/9001; unrelated test services remain running.

## Networking and configuration

Existing WSL NAT chosen; no mirrored-networking change or WSL restart.
Windows WSL gateway: `172.17.240.1`; Ubuntu eth0: `172.17.244.191`.
These are session-specific; rediscover after WSL restarts with
`ip route show default` and `hostname -I` inside WSL.

| Purpose | Endpoint | Tested |
| --- | --- | --- |
| AirSim Python RPC | Windows 127.0.0.1 TCP 41451 | FAIL: did not open within 60 s |
| AirSim motor controls | Windows 172.17.240.1 UDP 9002 | No |
| SITL sensor data | WSL 172.17.244.191 UDP 9003 | No |
| Proposed MAVLink telemetry | Windows 172.17.240.1 UDP 14550 | No |

No Windows firewall rules, system packages, Visual Studio, Unreal source builds,
or `.wslconfig` changes were made.

Active settings: `C:\Users\mdibr\Documents\AirSim\settings.json`.
Existing settings, if present, were backed up with `.m4-backup-<timestamp>`.
Saved copies: `m4_out/settings-mode-b.json`, `m4_out/settings-mode-a.json`.

Mode B:

```json
{
  "SettingsVersion": 1.2,
  "SimMode": "Multirotor",
  "ViewMode": "SpringArmChase",
  "Vehicles": {"Drone1": {"VehicleType": "SimpleFlight"}}
}
```

Mode A configuration prepared, **not runtime validated**:

```json
{
  "SettingsVersion": 1.2,
  "SimMode": "Multirotor",
  "ViewMode": "SpringArmChase",
  "OriginGeopoint": {
    "Latitude": -35.363261, "Longitude": 149.165230, "Altitude": 583
  },
  "Vehicles": {
    "Drone1": {
      "VehicleType": "ArduCopter", "UseSerial": false,
      "LocalHostIp": "172.17.240.1", "UdpIp": "172.17.244.191",
      "UdpPort": 9003, "ControlPort": 9002
    }
  }
}
```

Field names and port directions were checked against
[ArduPilot's AirSim page](https://ardupilot.org/dev/docs/sitl-with-airsim.html).
That page is now archived. Its cross-machine invocation passes `--sim-address`
through **`-A`**, rather than directly as a sim_vehicle option.

## Exact setup and repeat commands

Run PowerShell from the project folder. Use the existing Python executable
directly: `py -0p` did not detect it in the initial environment.

```powershell
& 'C:\Users\mdibr\AppData\Local\Programs\Python\Python311\python.exe' -m venv .venv-airsim
& .\.venv-airsim\Scripts\python.exe -m pip install 'numpy<2' msgpack-rpc-python 'opencv-contrib-python<4.12'
& .\.venv-airsim\Scripts\python.exe -m pip install airsim==1.8.1 pymavlink
# For an identical package set on a fresh Python 3.11 environment:
# Install numpy/msgpack/OpenCV first as above, then:
& .\.venv-airsim\Scripts\python.exe -m pip install -r requirements-airsim.txt
```

The naive `pip install msgpack-rpc-python airsim` failed during metadata
generation with `ModuleNotFoundError: numpy`. Installing imported dependencies
first fixed it. Import, RPC client construction, `pip check`, script syntax,
and both `--help` interfaces passed. Python 3.10 was unnecessary at this stage.

Download from the **Windows** tag (the plain `v1.8.1` tag is Linux):

```powershell
$envDir = 'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows'
New-Item -ItemType Directory -Force $envDir
curl.exe -L --fail --retry 2 -o "$envDir\AbandonedPark.zip" https://github.com/microsoft/AirSim/releases/download/v1.8.1-windows/AbandonedPark.zip
& .\.venv-airsim\Scripts\python.exe -c "import zipfile; zipfile.ZipFile(r'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark.zip').extractall(r'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows')"
$binaryDir = "$envDir\AbandonedPark\WindowsNoEditor"
Start-Process -FilePath "$binaryDir\AbandonedPark.exe" -ArgumentList '-ResX=960','-ResY=900','-windowed','-log','-ExecCmds=t.MaxFPS 30' -WorkingDirectory $binaryDir -WindowStyle Hidden
```

Archive size verified as 1,269,678,666 bytes, 2,327,866,152 expanded bytes,
2,890 archive entries; extracted successfully. The bundled bootstrap launcher
and actual binary are respectively:

```text
C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor\AbandonedPark.exe
C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor\AbandonedPark\Binaries\Win64\AbandonedPark.exe
```

The bootstrap process PID 33620 exposed `MainWindowTitle=Error` and remained
at about 12 MiB working set. RPC readiness failed after 60 seconds.
One direct-binary attempt with `-ResX=960 -ResY=900 -windowed -log` created
PID 33616 at about 21 MiB working set, no useful title and no Saved/Logs output.
There was no evidence of a rendered world or flight. At 07:08 Europe/Paris,
both task-created processes were stopped after verifying their executable
paths belonged to the downloaded environment. ClickHouse remained running.

Existing DLL load probes: `vcruntime140.dll`, `vcruntime140_1.dll`, and
`msvcp140.dll` loaded. `xinput1_3.dll`, `X3DAudio1_7.dll`, `XAPOFX1_5.dll`,
and `D3DCompiler_43.dll` each raised `FileNotFoundError` (module or one of its
dependencies missing). **Inference:** missing legacy runtime components are
a likely prerequisite blocker, but the inaccessible Error dialog's text was
not read, so this is not a confirmed root cause. No installer was launched.

Do not invoke bundled prerequisites/installers without checking whether they
would install Windows-level software; those need user permission.

SimpleFlight run, with Mode B settings active and the environment launched:

```powershell
& .\.venv-airsim\Scripts\python.exe sim_check.py
```

The probe caps FPS with `t.MaxFPS 30`, enables `stat fps`, takes off to NED z=-20,
draws persistent green corridor boundaries, captures a camera image and asks
Unreal for a viewport `Shot`, flies 100 m, hovers 5 seconds and lands. Telemetry
and failure details go to `m4_out/simpleflight.json`. Cleanup attempts to land
and release API control. The default +X route must be assessed for obstacles
in the selected environment; a collision is not counted as a pass.

Resource collection (run concurrently in a separate PowerShell):

```powershell
.\m4_resources.ps1 -Seconds 90
```

It logs total CPU, GPU utilization/VRAM, Unreal working set/CPU time and
ClickHouse container CPU/RAM. It does not infer render FPS from RPC rate.

Mode A attempted WSL commands:

```bash
git clone --depth 1 https://github.com/ArduPilot/ardupilot.git ~/m4-ardupilot
cd ~/m4-ardupilot
git rev-parse HEAD
Tools/environment_install/install-prereqs-ubuntu.sh -y
```

Observed exit code **1**: `Please do not run this script as root; don't sudo it!`
Inspection of the same cloned script also confirms `bionic` is in the rejected
end-of-standard-support list. No regular UID 1000 user was present.
No bypasses, OS upgrades, or old-ArduPilot detours were attempted.

Future Mode A commands on a supported non-root WSL environment (NOT RUN):

```bash
git submodule update --init --recursive
Tools/environment_install/install-prereqs-ubuntu.sh -y
./waf configure --board sitl
./waf copter
# Launch AirSim with Mode A settings first. NAT IPs below must be rediscovered.
Tools/autotest/sim_vehicle.py -v ArduCopter -f airsim-copter --console --out=udp:172.17.240.1:14550 -A "--sim-address=172.17.240.1 --sim-port-in=9003 --sim-port-out=9002"
# MAVProxy console:
param show SIM_GPS*
```

On Windows, discovery first, then an explicitly authorized SITL flight:

```powershell
& .\.venv-airsim\Scripts\python.exe sitl_check.py
& .\.venv-airsim\Scripts\python.exe sitl_check.py --run-sitl-flight
```

`sitl_check.py` is **prepared, syntax/import checked, but not flight tested**.
It discovers runtime SIM_GPS names, confirms parameter writes, takes off in
GUIDED, ramps X offset by 0.5 m per second for 30 seconds in LOITER, logs true
NED and global estimator positions, draws true red/reported blue traces,
requests ALT_HOLD and LAND using COMMAND_LONG DO_SET_MODE, and records matching
COMMAND_ACK and HEARTBEAT latencies. It restores the original glitch parameter
and attempts LAND on cleanup. A 15 m offset is a test stimulus, not a guarantee
of visible drift: estimator rejection may prevent A4 from passing.

## Drift and mode-change evidence

No runtime GPS parameter listing, drift samples, or mode-change ACKs are
available because SITL did not build. Drift distance, visible Unreal drift,
ALT_HOLD latency and LAND latency are **not measured**, not zero.
Source inspection at the recorded commit finds GPS parameter groups `GLTCH`
and `JAM` in `libraries/SITL/SIM_GPS.cpp`; this is not a claim that a runtime
parameter listing was obtained. Runtime discovery must establish full names.

`GLOBAL_POSITION_INT` is the autopilot's fused global position, not raw GPS.
The prepared script also logs `GPS_RAW_INT` when available. It uses the
explicit AirSim origin and a local tangent-plane approximation for horizontal
separation; absolute/global height is not confused with relative NED height.

## Acceptance evidence

PASS means demonstrated, FAIL means the acceptance requirement was not met
in this session. Blocked/unexecuted checks are explicitly distinguished from
observed functional failures below.

| Check | Result | Evidence |
| --- | --- | --- |
| A1 windowed binary smooth at cap | **FAIL — observed launch blocker** | Correct Windows release extracted; bootstrap Error title; no RPC after 60 s; no render/FPS evidence. |
| A2 Python connection, visible corridor, takeoff/hover/land | **FAIL — blocked by A1** | Client imports/construction pass; live client/flight not exercised after stop rule. No corridor screenshot exists. |
| A3 SITL arm/takeoff/hover | **FAIL — prerequisite blocker** | Installer exits 1 under root; installed Ubuntu bionic is also explicitly unsupported. No SITL build. |
| A4 GPS separation with visible drift | **FAIL — blocked by A3** | No runtime SIM_GPS listing, drift log or drift screenshot; no visible-drift claim. |
| A5 ALT_HOLD/LAND ACK + observed mode + latency | **FAIL — blocked by A3** | Neither command sent. ACK results/latencies unavailable. |
| A6 acceptable performance with ClickHouse | **FAIL — not measurable** | ClickHouse running throughout; Unreal never rendered. GPU baseline/final 0%, 0 MiB NVIDIA usage; no Unreal FPS/CPU flight measurement. |

No screenshots are delivered because no simulator scene was available.
No drift.csv, mode_changes.json or simpleflight.json is presented as live
evidence. The scripts will create them on a subsequent successful run.
`m4_out/launch_failure.json` records this session's blocker evidence.

Verified locally: both script syntax checks and `--help`, imports, RPC client
construction and `pip check` pass. The PowerShell resource sampler parses.
Its live performance sampling was not run because A1 failed.

## Problems and changes

- Selected Linux `v1.8.1` initially. Archive inspection showed LinuxNoEditor,
  no Windows executable. Corrected to `v1.8.1-windows`; removed only the
  mistakenly created Linux download/extraction folder to reclaim space.
- Python urllib HTTPS verification failed in one archive probe. Used native
  curl/PowerShell HTTPS, retaining certificate verification.
- Desktop capture helper repeatedly failed: native pipe unavailable, OS error
  2, including after resetting the JS kernel. Alternate desktop entry point
  returned the same error. AirSim camera/Unreal Shot are the remaining evidence
  sources; no visual UI claim is inferred merely from a running process.
- No Windows-level installation performed. Python packages are isolated.
- `.gitignore` now excludes `.venv-airsim`, download names and WindowsNoEditor.
  The working directory itself is not a Git repository (`git status` reports
  no repository), so no commit/diff against Git is available.

## Primary references

- [AirSim v1.8.1 Windows release](https://github.com/microsoft/AirSim/releases/tag/v1.8.1-windows)
- [ArduPilot SITL with AirSim](https://ardupilot.org/dev/docs/sitl-with-airsim.html)
- [ArduPilot prerequisites at the cloned commit](https://github.com/ArduPilot/ardupilot/blob/ed68f4e6aa8e8657f524dfa33469372694758793/Tools/environment_install/install-prereqs-ubuntu.sh)

## Attempt 2 — 2 December 2026, 07:14–07:16 Europe/Paris

### Status and decision

**Stopped at the user-required administrator approval boundary.** Neither
simulator mode is qualified yet. The current demonstrated fallback remains
the 2D map; Mode B can be reconsidered after DirectX installation and an A1/A2
rerun. This is an interrupted repair attempt, not a claim that the authorized
DirectX repair failed. Part 2 and its two-hour clock have not started because
A2 has not passed.

### Exact observed error

AbandonedPark was launched **VISIBLE**, using `-WindowStyle Normal`, with
`-ResX=960 -ResY=900 -windowed`. Launcher PID: **6624**. PowerShell UI Automation
read the dialog, title `Error`, and this exact text (including the blank lines):

```text
The following component(s) are required to run this program:

DirectX Runtime

```

The remaining control label is `OK`. The raw UI Automation names, types and
IDs are preserved in `m4_out/attempt2_error_dialog.json`. This confirms that
the bootstrap launcher reports a DirectX prerequisite; it does not yet prove
that installing it is sufficient for all later simulator checks.

### Authorized changes and prepared installer

- The requested `Engine\Extras\Redist\en-us\UE4PrereqSetup_x64.exe` is absent.
  The original Windows ZIP was also inspected: no bundled prerequisite
  installer is present. Its existing XAudio2_9 redist DLL is not that installer.
- Downloaded **DirectX End-User Runtimes (June 2010)**, Microsoft Download Center
  product version **9.29.1974.1**, from the official page:
  <https://www.microsoft.com/en-us/download/details.aspx?id=8109>.
- Exact binary source (Microsoft domain only):
  <https://download.microsoft.com/download/8/4/a/84a35bf1-dafe-4ae8-82af-ad2ae20b6b14/directx_Jun2010_redist.exe>.
- Saved to
  `C:\Users\mdibr\Downloads\M4-DirectX-June2010\directx_Jun2010_redist.exe`.
  Size **100,275,120 bytes**. Authenticode **Valid**, Microsoft Corporation.
  SHA256:
  `053F76DCBB28802E23341B6A787E3B0791C0FA5C8D4D011B1044172DBF89C73B`.
- Extracted with `/Q /T:C:\Users\mdibr\Downloads\M4-DirectX-June2010\extracted`.
  Extraction exit code **0**. The extractor manifest is `asInvoker`.
- **Not installed.** The extracted `DXSETUP.exe`, file version **4.9.0.0904**,
  also has a **Valid** Microsoft Corporation signature. Its embedded manifest
  explicitly requests **requireAdministrator**. The current process is not
  an administrator. Per the user's instruction, installation was not launched
  and no UAC prompt was triggered or automated.
- Set the explicitly authorized per-app preference under
  `HKCU\Software\Microsoft\DirectX\UserGpuPreferences`, value name
  `C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor\AbandonedPark\Binaries\Win64\AbandonedPark.exe`,
  REG_SZ value **`GpuPreference=2;`**. There was no prior value for this binary;
  the value was read back successfully. GPU use remains untested until launch.
  Prior/new values: `m4_out/attempt2_gpu_preference.json`.
- The four legacy DLL load probes still fail before installation. Exact
  exceptions: `m4_out/attempt2_dll_probe.json`.

Installer details/signatures/elevation evidence are preserved in
`m4_out/attempt2_prerequisites.json`. No Windows packages have been installed
in Attempt 2, and no WSL distro or firewall changes were made.

### Required user administrator step

Run the following file as administrator and approve the Windows UAC prompt
for the verified publisher **Microsoft Corporation**, then complete the
DirectX setup wizard:

```text
C:\Users\mdibr\Downloads\M4-DirectX-June2010\extracted\DXSETUP.exe
```

After the user reports completion, recheck all four DLLs, activate the saved
Mode B settings, relaunch visibly, allow 120 seconds for RPC, run
`Test-NetConnection 127.0.0.1 -Port 41451`, then run `sim_check.py` and the
requested second flight with concurrent `m4_resources.ps1 -Seconds 90`.
Part 2 is dependent on A2 passing; its installation/build was not started.

### Acceptance checks at this approval boundary

FAIL below means not demonstrated in this attempt; blocked checks were not
executed. None has been promoted to PASS from setup or source inspection.

| Check | Result | Attempt 2 evidence |
| --- | --- | --- |
| A1 | **FAIL — still blocked** | Visible launcher reports DirectX Runtime required. Repair awaits administrator step; post-repair 120 s test not yet run. |
| A2 | **FAIL — blocked by A1** | No client connection, flight or corridor screenshot attempted. |
| A3 | **FAIL — not started** | New Ubuntu-22.04 installation is gated on A2. Existing Ubuntu-18.04 untouched. |
| A4 | **FAIL — blocked by A3** | No GPS ramp, separation samples, drift screenshot or visible-drift observation. |
| A5 | **FAIL — blocked by A3** | ALT_HOLD/LAND commands not sent; ACK results and latencies unavailable. |
| A6 | **FAIL — not measured** | ClickHouse is running; no working Unreal scene for performance sampling. |

No drift summary or mode-change latency can be reported yet. No corridor or
drift screenshot exists. The existing probe scripts were not changed.

### Final service check

`docker ps` at approximately **07:16 Europe/Paris** reports `clickhouse Up 2
hours`, publishing 8123 and 9009. Both existing MinIO containers also remain
running. Full output: `m4_out/attempt2_docker_ps.txt`.
No `wsl --shutdown`, `.wslconfig` edit, data-venv/dataset change, or service
restart was performed.

## Attempt 3 — 2 December 2026, resumed 07:21 Europe/Paris

### DirectX repair verified

The user reported installation complete. All four DLLs now load successfully.
Observed System32 versions (`m4_out/attempt3_installed_runtimes.json`):

| DLL | File version |
| --- | --- |
| xinput1_3.dll | 9.18.944.0000 |
| X3DAudio1_7.dll | 9.28 (DXSDK_FEB10.100204-0932) |
| XAPOFX1_5.dll | 9.29 (DXSDK_JUN10.100602-0421) |
| D3DCompiler_43.dll | 9.29.952.3111 |

The installer name, Microsoft-only source URL, package version, signatures and
SHA256 remain recorded in Attempt 2. Installation was performed by the user,
not silently inferred from the downloaded file. No further Windows packages
were installed by this attempt.

### A1/A2: live SimpleFlight result

Activated the existing `m4_out/settings-mode-b.json` at
`C:\Users\mdibr\Documents\AirSim\settings.json`, then launched visibly:

```powershell
$binaryDir = 'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor'
Start-Process -FilePath "$binaryDir\AbandonedPark.exe" -ArgumentList '-ResX=960','-ResY=900','-windowed' -WorkingDirectory $binaryDir -WindowStyle Normal
Test-NetConnection 127.0.0.1 -Port 41451 -InformationLevel Detailed
```

Port 41451 opened within the 120-second window. `TcpTestSucceeded=True`.
Engine initialization completed in 12.90 s; the log explicitly selected
**NVIDIA GeForce RTX 3070 Laptop GPU**. Actual render initially used 1280x720;
`sim_check.py` now applies `r.SetRes 960x900w` after connecting. Saved viewport
images are 960x900 (with the environment's letterboxing).

Successful full run command:

```powershell
& .\.venv-airsim\Scripts\python.exe sim_check.py --out m4_out\attempt3-run7
# Concurrent sampler, in a separate PowerShell:
.\m4_resources.ps1 -Seconds 90 -OutputPath m4_out\attempt3-run7-resources.json
```

The final probe reports **PASS**, exit code 0. Evidence:
`m4_out/attempt3-run7/simpleflight.json` (also copied to
`m4_out/simpleflight.json`) and `m4_out/attempt3-run7-console.txt`.

| Event | Elapsed seconds | NED position / observation |
| --- | --- | --- |
| 20 m takeoff | 11.750 | x=0, y=0, z=-20.075 |
| Corridor height | 25.360 | x=0, y=0, z=-60.077 |
| 100 m endpoint | 49.344 | x=100.158, y approximately 0, z=-60.503 |
| Hover after 5 s | 54.344 | x=100.338, y approximately 0, z=-60.528 |
| Return home | 76.485 | x=-0.114, y approximately 0, z=-60.493 |
| Landing approach | 89.125 | z=-2.825 |
| Ground confirmed before disarm | 121.828 | x=-0.100, z=2.578, fresh ground contact and near-zero velocity |
| Landed after ground disarm | 122.828 | same position; landed_state=0 (Landed) |

Baseline settled ground z was 2.568. Ground contact is distinguished from a
collision during the aerial route. No new aerial collision was observed in
the successful run.

### Route and client problems fixed

The first low +X route hit **SM_Tree2** at x approximately 51.2, z approximately
-20.6. Its failure and image are retained in `attempt3-run1`. As authorized,
the route height was changed to **60 m**; the initial takeoff check remains
20 m. The route returns to the clear launch area before descending and landing,
instead of landing in the distant tree line. `--route-height` can override
the default. No collision setting, scene obstacle, or physics was disabled.

AirSim's collision report can retain a spawn/previous-contact record. The
probe now logs collision timestamps and object names and only treats contact
newer than flight start as a flight event. Actual endpoint errors still fail.
The probe also waits for spawn motion to settle before arming/takeoff.

**Landing limitation/workaround:** `landAsync` returned a successful result
while still above ground in earlier runs, then SimpleFlight kept
`landed_state=Flying` even when stationary on the ground while armed. The
final run logged three landing RPC results: true at 89.875 s, false at
110.375 s, true at 120.828 s. It uses bounded retries and requires fresh upward
ground-contact normal, height within 0.4 m of the settled launch ground, and
speed below 0.1 m/s before disarming. Only then does it require the reported
Landed state. It never counts an airborne disarm/drop as a passing landing.
Earlier failed runs and the transient reset-motion takeoff failure remain
under `attempt3-run1` through `attempt3-run6`.

The installed msgpack RPC Future `.join()` only waits; it does not propagate
RPC errors. Flight calls now use `.get()` and check observed position/state.
The final script completed a live flight after these changes.

Relevant upstream source inspected without building or changing AirSim:
[landing task](https://github.com/microsoft/AirSim/blob/v1.8.1/AirLib/src/vehicles/multirotor/api/MultirotorApiBase.cpp),
[SimpleFlight state detection](https://github.com/microsoft/AirSim/blob/v1.8.1/AirLib/include/vehicles/multirotor/firmwares/simple_flight/firmware/OffboardApi.hpp).
The measured behavior above is the acceptance evidence; source inspection
alone is not counted as a pass.

### Screenshots and performance

- `m4_out/corridor.png`: actual chase viewport with persistent green corridor;
  copied from the successful run's `corridor-viewport.png`.
- `m4_out/fps-viewport.png`: actual viewport showing **30.00 FPS / 33.33 ms**
  during the successful run. An earlier capped frame also shows 30 FPS in
  `attempt3-run4/corridor-viewport.png`.
- `attempt3-run7/corridor.png`: AirSim onboard camera image, separate from
  the chase viewport. No generated or synthetic evidence images were used.
- Resource sampler ran for the requested 90 s during the repeat flight:
  13 samples, 07:34:13–07:35:38. Summary in
  `m4_out/attempt3_resource_summary.json`.

| Resource | Minimum | Mean | Maximum |
| --- | --- | --- | --- |
| Total CPU | 35% | 55.2% | 76% |
| NVIDIA GPU | 26% | 57.8% | 100% |
| NVIDIA VRAM | 1016 MiB | 1016.8 MiB | 1017 MiB / 8192 |
| Unreal process working set | 442.0 MiB | 449.1 MiB | 465.8 MiB |

ClickHouse CPU samples ranged 5.42–45.89% in Docker's container CPU metric;
that is not directly the same scale as total host CPU. Docker reported
`RAM=0B / 0B`, which is treated as unavailable accounting, not zero usage.
Performance is acceptable for this 30 FPS SimpleFlight demo: the sampled
flight completed, capped frames were observed, and ClickHouse stayed running.
GPU reached 100% briefly; this does not establish performance headroom for
SITL or forecasting under simultaneous production-like load. Startup had one
GPU catch-up warning, before the capped flight.

The prebuilt scene displays `LIGHTING NEEDS TO BE REBUILT (10 unbuilt objects)`.
This is retained as a known visual warning; no Unreal source build was attempted.

### Mode A setup (in progress)

The two-hour Mode A time box began at approximately **07:36:27 Europe/Paris**,
deadline approximately **09:36:27**. After A2 passed, issued:

```powershell
wsl --install -d Ubuntu-22.04 --no-launch
```

Output is being preserved in `m4_out/attempt3_wsl_install.txt`. The existing
Ubuntu-18.04 and Docker distros have not been modified. No shutdown or global
networking change was requested.

Current acceptance status: A1 **PASS**, A2 **PASS**, A6 **PASS for measured
SimpleFlight workload**. A3–A5 are pending the new distro/setup, not passed.
No Mode A drift or mode-change latency is available yet. **Mode B is now a
working fallback**, described as a scripted workflow demo; the final A/B
decision is pending the bounded Mode A attempt.

Mode A setup progress through 07:54:

- `wsl --install -d Ubuntu-22.04 --no-launch` succeeded, no administrator/UAC
  prompt. New distro: Ubuntu 22.04.5, Python 3.10.12.
- Created `ardu` (UID 1000), with `ardu ALL=(ALL) NOPASSWD:ALL` in that
  distro's `/etc/sudoers.d/ardu` (0440; `visudo -cf` and `sudo -n true` passed).
  Set `[user] default=ardu` in its `/etc/wsl.conf`, preserving `[boot]`.
  Applied `wsl --manage Ubuntu-22.04 --set-default-user ardu`; a new
  `wsl -d Ubuntu-22.04 -- whoami` reports `ardu`. This is not `.wslconfig`.
- Recursive clone is `/home/ardu/ardupilot`, commit
  `ed68f4e6aa8e8657f524dfa33469372694758793`. The first checkout was interrupted;
  restored only this fresh task-created checkout with
  `git restore --source=HEAD --staged --worktree :/`, then completed
  `git submodule update --init --recursive`.
- `DO_AP_STM_ENV=0 Tools/environment_install/install-prereqs-ubuntu.sh -y`
  completed successfully. Only the unused STM32 hardware toolchain was
  skipped; GUI/MAVProxy and SITL dependencies were installed. Exact installed
  package inventories: `m4_out/attempt3_ubuntu22_packages.txt` and
  `m4_out/attempt3_ubuntu22_python.txt`. Installation transcript:
  `m4_out/attempt3_prerequisites.txt`. Cleared only this new distro's apt
  download cache after package installation to reuse space for compilation.
- NAT IPs remain Windows `172.17.240.1`, WSL `172.17.244.191`.
  Temporary Python UDP listeners on Windows received actual test datagrams
  from the new distro on **9002 and 14550**. Evidence:
  `m4_out/attempt3_udp_probe.txt`. Required ports were unoccupied and outside
  Windows' UDP exclusion ranges. No firewall changes were necessary for this
  test; no Private/Public profile was changed. WiFi is Public.
- One redundant WSL status command timed out (`Wsl/Service/0x8007274c`) during
  dependency unpacking. The running installer continued and subsequently
  completed; no WSL restart was used.
- Stopped only the completed, landed SimpleFlight simulator processes to
  free resources for the build. Active settings remain Mode B until the
  pending Mode A launch.
- Configuration passed using GCC **11.4.0**, native SITL toolchain; building
  ArduCopter with four jobs. Transcript: `m4_out/attempt3_sitl_build.txt`.

```bash
cd ~/ardupilot
. ~/.profile
./waf configure --board sitl
./waf copter -j4
```

### Mode A build/startup and user-requested pause — 08:08:53 Europe/Paris

**PAUSED at the user's explicit request: "can I pause for now and come back
later when possible?"** No autonomous continuation is scheduled. Resume only
when asked. The time box had used about **32 min 26 s**, leaving approximately
**87 min 34 s of active Mode A work**. The pre-pause 09:36 wall-clock deadline
is retained as history; do not count the requested pause as active work or
reset the remaining allowance to a fresh two hours on resume.

Build **PASS**, exit code 0, `copter finished successfully (9m5.861s)`.
Binary `/home/ardu/ardupilot/build/sitl/bin/arducopter`, approximately 6 MiB.
Commit remains `ed68f4e6aa8e8657f524dfa33469372694758793`.

Activated the Mode A settings with the rediscovered, unchanged NAT IPs, then
launched AirSim visibly before SITL. The first launch was unsuccessful:
the actual backend command included `--sim-address=172.17.240.1` followed by
`--sim-address=127.0.0.1`. Inspection of this ArduPilot commit shows that
sim_vehicle appends its top-level `--sim-address` after the `-A` arguments.
The archived documentation's `-A` example alone is insufficient on this build.
The nested PowerShell/bash invocation also did not preserve all intended port
arguments. MAVProxy then exited when its non-interactive input closed.

Fixed the launch using a reusable Bash script with preserved quoting,
top-level `--sim-address`, `--no-rebuild`, `--no-extra-ports`, and MAVProxy
`--daemon` (no interactive stdin needed, while the console module is loaded):

```powershell
wsl -d Ubuntu-22.04 -u ardu -- bash '/mnt/c/Users/mdibr/Desktop/French Defense Project/Mistral ClickHouse/mistral-pre-hack/m4_out/launch_mode_a.sh'
```

The script discovers the Windows gateway and runs:

```bash
Tools/autotest/sim_vehicle.py -v ArduCopter -f airsim-copter \
  --console --no-rebuild --no-extra-ports \
  --sim-address="$WINDOWS_SIM_IP" --out="udp:$WINDOWS_SIM_IP:14550" \
  -A "--sim-address=$WINDOWS_SIM_IP --sim-port-in=9003 --sim-port-out=9002" \
  --mavproxy-args="--daemon"
```

Second startup detected vehicle **1:1**, mode **STABILIZE**, and downloaded
**1,415 parameters**. SITL PID 415 bound UDP 9003 and TCP 5760; AirSim PID
16148 bound Windows `172.17.240.1:9002`. These task PIDs were subsequently stopped.
Transcripts: `m4_out/attempt3_mode_a_console.txt` (failed first launch) and
`m4_out/attempt3_mode_a_console2.txt` (connected second launch).

Read-only discovery **PASS**, exit code 0:

```powershell
& .\.venv-airsim\Scripts\python.exe sitl_check.py --out m4_out\attempt3-mode-a
```

Actual runtime names include **SIM_GPS1_GLTCH_X/Y/Z**, **SIM_GPS1_JAM**,
**SIM_GPS1_GLTV_X/Y/Z**, and GPS1 enable/type/rate/noise fields. GPS1 is enabled;
GPS2/3/4 are disabled. Glitch and jam initial values are zero. Full real listing:
`m4_out/attempt3-mode-a/sitl_gps_params.json`; console evidence:
`m4_out/attempt3_mode_a_discovery.txt`. These are runtime findings, superseding
the earlier source-only inference.

**Not yet demonstrated:** Mode A arming/takeoff/hover, GPS disturbance, visible
drift, ALT_HOLD/LAND ACKs and mode latencies, Mode A performance. No Mode A arm
or flight command was sent. The ad-hoc AirSim RPC readiness/cap/ground-truth
probe had not yielded a result before the pause, so it is not counted as passed.

Issues to investigate after resuming:

- MAVProxy repeatedly logged `Warning, time moved backwards. Restarting timer.`
  after the second connection. Check AirSim/SITL simulation-time progression
  before flight, and confirm sensing RPC is responsive.
- MAVProxy emitted a Matplotlib Axes3D import warning and an SRTM file-list
  decoding warning. Heartbeat and parameter discovery nevertheless worked.
  Do not assume these warnings are the cause of the timing problem.

Pause cleanup: stopped only task-created AirSim and new-distro SITL/MAVProxy/
xterm processes (AirSim first). No WSL shutdown or distro restart. The Mode A
configuration remains active in Documents; on resume start AirSim first, then
`launch_mode_a.sh`, or restore the saved Mode B settings if selecting fallback.
ClickHouse and both MinIO containers were confirmed running with `docker ps`;
output saved in `m4_out/attempt3_paused_docker_ps.txt`.

Acceptance at pause: **A1 PASS, A2 PASS, A6 PASS for measured SimpleFlight**;
**A3/A4/A5 PENDING (unexecuted, explicitly paused)**. Current usable demo is
**Mode B, scripted workflow demo**. Final Mode A decision awaits resumed tests.
No drift log or mode-change latency is claimed.

## Attempt 4 — resumed and explicitly retried, 2 December 2026 — FINAL

### Decision and acceptance

**MODE A is the demo. A1–A5 passed, and A6 passed for the measured workload.**
Use the same prebuilt AirSim environment with ArduCopter SITL as the controller.
Mode B remains a verified fallback; if used, call it a scripted workflow demo.
The forecast/agent/human-Approve application is outside this simulator spike;
these authorized probe scripts do not implement that application gate.

| Check | Result | Final evidence |
| --- | --- | --- |
| A1 | **PASS** | Visible windowed AbandonedPark on RTX 3070; actual viewport shows 29.99–30.00 FPS at the cap. `m4_out/drift.png` and earlier FPS viewport. |
| A2 | **PASS** | SimpleFlight complete run7 exit 0: takeoff, visible persistent green corridor, 100 m flight, hover, return and observed landing/disarm. `m4_out/simpleflight.json`, `m4_out/corridor.png`. |
| A3 | **PASS** | Normal arm ACK accepted, GUIDED takeoff to 20 m above launch, then actual LOITER hover. Corrected Mode A run6 exit 0; baseline true height 19.991–19.995 m. |
| A4 | **PASS** | Actual LOITER throughout all 30 ramp samples, RC3=1500, height 19.978–20.015 m; true drift 14.340 m, final fused separation 14.652 m; actual Unreal red/blue traces and CSV. |
| A5 | **PASS** | ALT_HOLD and LAND ACK result 0 plus new mode observed in HEARTBEAT; measured latencies below. Actual mode recorded in every sample. LAND touched raised scene geometry and disarmed. |
| A6 | **PASS, measured case only** | Mode A plus running ClickHouse, 90 s sampler: mean CPU 57.2%, mean GPU 38.0%, ~850 MiB VRAM, viewport 29.99 FPS. This is not a forecast/LLM concurrency load test. |

The final qualifying run is **`m4_out/attempt4-mode-a-run6`**, console
`m4_out/attempt4_mode_a_flight6.txt`, process exit code **0**. Earlier failed or
invalid exploratory runs are retained and are not used to qualify A4.

### Versions, configuration and reproducible commands

- AirSim **v1.8.1-windows**, prebuilt AbandonedPark, release commit `9623514`;
  same binary as Mode B, no AirSim/Unreal source compilation.
- ArduPilot commit **`ed68f4e6aa8e8657f524dfa33469372694758793`**, built natively
  in Ubuntu-22.04 as `ardu`, GCC **11.4.0**. Wire firmware version
  **0x04080000 (4.8.0 development)**. `git describe` returns
  `ArduPilot-4.6.0-beta1-10212-ged68f4e6aa`; that old reachable tag is not the
  running firmware's semantic version. Firmware reply is preserved in
  `m4_out/attempt4_final_state.json`.
- Linux Python **3.10.12**, MAVProxy **1.8.75**, pymavlink **2.4.50**. Full
  package inventories remain linked in Attempt 3.
- Windows Python **3.11.0**, separate `.venv-airsim`, airsim **1.8.1**,
  pymavlink **2.4.50**; `requirements-airsim.txt` records the full lock.
- NAT IPs verified unchanged: Windows **172.17.240.1**, WSL **172.17.244.191**.
  AirSim receives motor controls on Windows UDP **9002**, sends sensors to WSL
  UDP **9003**; Windows MAVLink listener UDP **14550**; AirSim RPC TCP **41451**.
- No Windows firewall rule or network-profile change was required. Actual UDP
  reachability and live telemetry were observed; no mirrored networking or
  `.wslconfig` change. Existing Ubuntu-18.04 was not modified.

**Final AirSim settings** are `m4_out/settings-mode-a.json` and
`m4_out/settings-mode-b.json`; their complete JSON is shown earlier in this
report. Mode A retains the explicit origin -35.363261, 149.165230, altitude
583, and Drone1 ArduCopter/NAT ports. Mode B retains SimpleFlight. The active
Documents settings are Mode A. Both use the same prebuilt environment.

Current ArduPilot timing configuration, saved as `m4_out/mode-a-timing.parm`:

```text
SCHED_LOOP_RATE 100
SIM_GPS1_HZ 10
GPS1_RATE_MS 100
GPS1_DELAY_MS 200
```

These are supported simulation/controller timing settings, not arming-check
bypasses. No force-arm value was used; no `ARMING_CHECK` disable was applied.
The default 300 Hz loop demanded a gyro feed above 540 Hz, while the bridge
supplied approximately 333 Hz and the initial main loop ran around 222 Hz.
Changing to 100 Hz cleared those errors. GPS still rejected arming until its
20 ms frame-default delay was aligned with measured message ages (mean ~93 ms,
peak ~232 ms in the diagnostic sample). Normal arm ACK then became accepted.
Actual final values were read back in `m4_out/attempt4_actual_timing_params.json`.
Diagnostic transcripts are retained as `attempt4_prearm_check.txt`,
`attempt4_prearm_100hz.txt`, `attempt4_gps_timing_log.txt`,
`attempt4_gps_delay_summary.txt`, and `attempt4_gps_delay_check.txt`.

Repeat from the project folder (rediscover IPs and update the JSON if changed):

```powershell
Copy-Item m4_out\settings-mode-a.json "$env:USERPROFILE\Documents\AirSim\settings.json"
$binaryDir = 'C:\Users\mdibr\Downloads\M4-AirSim-v1.8.1-windows\AbandonedPark\WindowsNoEditor'
Start-Process -FilePath "$binaryDir\AbandonedPark.exe" -ArgumentList '-ResX=960','-ResY=900','-windowed','-ExecCmds="t.MaxFPS 30,r.SetRes 960x900w"' -WorkingDirectory $binaryDir -WindowStyle Normal
# AirSim FIRST, then SITL. Do not wait indefinitely for RPC in lockstep mode.
wsl -d Ubuntu-22.04 -u ardu -- bash '/mnt/c/Users/mdibr/Desktop/French Defense Project/Mistral ClickHouse/mistral-pre-hack/m4_out/launch_mode_a.sh'
```

`launch_mode_a.sh` sources the new user's profile, discovers the Windows
gateway, copies the timing file to `/home/ardu/m4-mode-a-timing.parm`, and uses
the corrected top-level `--sim-address`, `--no-rebuild`, `--no-extra-ports`,
`--console`, `--mavproxy-args="--daemon"`, UDP output and `-A` ports. Allow
startup GPS/EKF health to settle; a too-early arm attempt is correctly rejected.
Do not bypass that rejection. A ready instance accepted normal arm requests.

In a second PowerShell, discovery first, then the authorized simulated flight:

```powershell
& .\.venv-airsim\Scripts\python.exe sitl_check.py --out m4_out\mode-a-new-run
& .\.venv-airsim\Scripts\python.exe sitl_check.py --out m4_out\mode-a-new-run --run-sitl-flight
# In another PowerShell while flying:
.\m4_resources.ps1 -Seconds 90 -OutputPath m4_out\mode-a-new-resources.json
```

Use a new output directory per run. Failed setup/arming must be diagnosed from
actual status text. Current scripts are simulation probes, not a generic
hardware flight client. For Mode B, copy settings-mode-b.json instead, launch
the same binary, then run `sim_check.py` as documented in Attempt 3.

### Corrected experiment and drift result

The final run contains **115 finite samples**, in `drift.csv`, plus per-sample
`drift_samples.jsonl` for interruption recovery and `experiment_config.json`.
Convenience copies: `m4_out/drift.csv`, `m4_out/mode_changes.json`, and
`m4_out/sitl_gps_params.json`. Summary: `m4_out/mode_a_summary.json`.

| Phase | Samples | Actual mode | True height above launch |
| --- | --- | --- | --- |
| Takeoff/hover | 30 | GUIDED | Reached approximately 20 m |
| Baseline | 5 | LOITER | 19.991–19.995 m |
| GPS ramp | 30 | LOITER | 19.978–20.015 m |
| Mode response | 5 | ALT_HOLD | 19.985–19.995 m |
| Descent/contact | 45 | LAND | Descended onto a raised ride platform |

During the baseline, mean true-to-fused horizontal separation was **0.016 m**.
The ramp applied **30 steps of 0.5 m**, nominally one per second; recorded ramp
samples span about 30.67 s. During it, the drone physically moved **14.340 m**
from its baseline position while holding height. Final true-to-fused separation
was **14.652 m**, and true-to-raw-GPS separation was **15.209 m**. The different
values reflect estimator filtering and sampling age, not identical signals.

True north moved from approximately -1.158 m at the end of baseline to
-15.498 m at the end of the ramp, while the fused reported position remained
near the baseline. This is visible in the actual Unreal traces and in the
measured plot. `GLOBAL_POSITION_INT` is explicitly the **fused global position**,
not raw GPS; `GPS_RAW_INT` is also logged and analysed separately.

**Important corrections to the original spike script:**

- This build's `SIM_GPS1_GLTCH_X/Y` are **latitude/longitude degree offsets**,
  while Z is metres. The initial script incorrectly treated X as metres. The
  invalid exploratory run produced excessive geographic jumps and is excluded
  from the qualifying result. The corrected X command is
  `degrees(offset_metres / 6378137)`, max approximately **0.0001347473 degrees**
  for 15 m, with strict float acknowledgement tolerance. Actual source applying
  offsets: `libraries/SITL/SIM_GPS.cpp` at the recorded commit.
- AirSim `getHomeGeoPoint` returns NaNs for this prebuilt ArduCopter API. The
  corrected probe uses the **actual server** `getSettingsString()` explicit
  `OriginGeopoint`, verifies finite values before arming, and records the source.
  It does not silently substitute a guessed home. Projection uses the same
  6,378,137 m local tangent-plane radius for the short test distances.
- LOITER and ALT_HOLD use pilot throttle for altitude. The SITL default RC3
  **1000** commanded descent in the earlier finite-data run. The qualifying
  run maintains **RC3=1500** through these phases, reads that value back from
  telemetry, then releases the override before LAND and on cleanup. This is
  neutral pilot throttle for the requested hover, not a flight-mode bypass.
- Samples record the **actual heartbeat mode**, so a commanded phase label
  alone is not taken as evidence that LOITER/ALT_HOLD persisted.

After the final run, `SIM_GPS1_GLTCH_X` was read back as **0.0**, the throttle
override was released, and HEARTBEAT confirmed **disarmed** in LAND. Exact
final state is `m4_out/attempt4_final_state.json`.

### Mode-change timings and observed behavior

Times below are **Europe/Paris (UTC+1), 2 December 2026**. ACK result **0** means
accepted. Receive latencies are measured at the Windows client, not internal
controller transition times.

| Mode | Command sent, local | ACK | Sent-to-ACK | Sent-to-observed HEARTBEAT |
| --- | --- | --- | --- | --- |
| ALT_HOLD | 16:30:44.434667 | 0 | **15.019 ms** | **16.019 ms** |
| LAND | 16:30:49.891273 | 0 | **57.577 ms** | **58.578 ms** |

These report values are differences between the recorded UTC sent/ACK/observed
timestamps. The original `time.monotonic()` fields in the raw JSON use Windows
GetTickCount64 with **15.625 ms resolution**; a raw zero means below that clock's
granularity, not zero network latency. Raw fields are retained. The final script
now uses high-resolution `time.perf_counter()` (QueryPerformanceCounter) for
future latency measurements; that diagnostic-only change was syntax checked
after the successful flight. No additional flight was needed to repeat the
already demonstrated mode transitions.

In ALT_HOLD, neutral throttle kept altitude near 20 m while lateral motion
continued: approximately **1.13 m** between the first and last of its five
logged samples. It did not recover the displaced horizontal track. LAND then
descended and contacted **`BP_DaisyTop_Rotating_536`**, a raised park ride surface,
at true NED z=-1.605 m (about **4.17 m above the original launch ground plane**).
The simulator became stationary and the autopilot subsequently disarmed.
This is an observed landing on scene geometry, **not** a claim of a touchdown
on the original terrain plane or guaranteed obstacle-free landing under bad GPS.

### Visual evidence and performance

- **`m4_out/drift.png`**: inspected actual Unreal chase viewport, red true trace
  versus blue fused-position trace, FPS overlay **29.99 / 33.34 ms**. Source
  `ScreenShot00010.png`, captured 16:30:44 during the final ramp. This is not a
  generated or composited picture.
- `m4_out/corridor.png`: verified SimpleFlight green-corridor chase screenshot.
- `m4_out/drift_plot.png` and `.svg`: plots computed from the measured CSV,
  with red true north and blue fused reported north plus separation over time.
  These are labelled data plots, separate from the actual simulator screenshot.
- `m4_out/attempt4-mode-a-run6/drift.png`: the lower-resolution onboard image.

Mode A's 90-second resource sample contains 13 observations, from
16:29:47–16:31:14, spanning takeoff/hover, GPS ramp, ALT_HOLD and LAND, with
ClickHouse running:

| Resource | Minimum | Mean | Maximum |
| --- | --- | --- | --- |
| Total host CPU | 32% | 57.2% | 95% |
| NVIDIA GPU | 32% | 38.0% | 42% |
| NVIDIA VRAM | 849 MiB | 849.8 MiB | 854 MiB / 8192 |
| Unreal process working set | 468.4 MiB | 480.5 MiB | 504.9 MiB |

Raw data: `m4_out/attempt4_mode_a_flight6_resources.json`. A6 is a pass for this
specific capped simulator + ClickHouse workload. Forecast inference, an LLM
agent and production-like database load were not all run concurrently, and
CPU headroom should not be inferred from the mean alone. Docker's 0B/0B memory
accounting remains unavailable data.

### Completion and service preservation

The user explicitly resumed after the earlier pause, and later explicitly
requested another retry. The final run's actual local timestamps are
16:29–16:32; it is not represented as completion before the earlier suspended
wall-clock deadline. No background continuation is pending now.

Verified final state: GPS offset restored, RC override released, autopilot
disarmed. Then stopped only task-created AirSim first, followed by new-distro
SITL/MAVProxy/xterm. Active AirSim settings remain Mode A for the next launch.
No WSL shutdown/restart, `.wslconfig` edit, firewall/profile change, security
disable, Visual Studio installation, Unreal/AirSim build, data-venv/dataset
modification, or Docker service restart was performed.

Final `docker ps` at **16:40:44 Europe/Paris** confirms `clickhouse Up 12 hours`,
ports 8123/9009, plus both original MinIO containers still running. Full output:
**`m4_out/final_docker_ps.txt`**. The simulator processes are stopped to leave
machine resources available. `M4_AGENT_HANDOFF.txt` is updated to this completed
state for future follow-up work.
