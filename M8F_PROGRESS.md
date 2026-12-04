# M8f Progress — Lock Demo Configuration & Final Verified Numbers

Timebox: 1.5 h (started 2026-12-04 16:50 Europe/Paris, deadline 18:20 Paris). Base commit: `8341890`.
User choices locked: `BRIDGE_SCENE_DRESSING=off`, `BRIDGE_SCENE_DEBRIS=off`, `NEXT_PUBLIC_SIM_GRADE=off` (grade chosen at recording time via `?grade=on|off`).

- **Step 1 (Backend event-loop pauses):** Tested `cpus: 3.0` (`2` pauses `> 5 s`, `30/30` ramp `exit 0`) and `cpus: 4.0` (starved host SITL, aborted). Locked `backend: cpus 3.0` (`cpu_quota: 300000`, `OMP/MKL=2`) in `docker-compose.yml`.
- **Step 2 (Clearer overview):** Captured 6 fog/dust × TOD screenshots + 6 `-graded.png` variants in `m8_out/m8f/`. Locked `BRIDGE_SCENE_FOG=0.02`, `BRIDGE_SCENE_DUST=0.02`, `BRIDGE_SCENE_TOD=off` (highest `luma_std=20.7`; live preflight `27.6`).
- **Step 3 (Overview reliability):** Fixed placeholder text in `SimulatorViewport.tsx` (`Connecting to AirSim ${activeCameraName} camera…`), documented startup timing + proxy failure rate during Timestral bursts.
- **Step 4 (Lock config):** Backed up `Documents\AirSim\settings.json` (`settings.json.bak-m8f`), installed overview profile, locked `.env` and recorded all non-secret values in `DEMO_RUNBOOK.md`.
- **Step 5 (Run A & Run B + 6.83 m forensics):** Completed 5 Run A attempts (`runA-1b` `exit 0` +8.55 s, `runA-2b` `cpus 4.0` abort, `runA-3` `exit 0` **-1.02 s before drift**, `runA-4` modal timeout, `runA-5` `exit 0` +1.21 s `hedge` won) + 1 Run B (`runB-2` `exit 0` **-3.61 s before drift**, `14.93 m` at +60 s, `30/30` ramp, `restore=True`). Explained `S4-pass3` `6.83 m` from hover/CSV evidence.
- **Step 6 (ClickHouse post-M8L latency):** `n=12` runs since `2026-12-04 13:02:00 UTC`: `min 4.52 s`, `median 12.55 s`, `p90 25.07 s`, `max 41.55 s`, `7` before drift / `5` after drift.
- **Step 7 (`SLIDE_NUMBERS.md`):** Written with strictly `exit 0` verified values, held-out `backtest_results.json`, physically accurate comparison sentence, and exclusions.
- **Step 8 (Fix stale docs):** Updated `DEMO_RUNBOOK.md` and `OPERATOR_TEST.md`.
- **Step 9 (Dry run, OBS, regressions, tag):** 60 s OBS 1080p30 NVENC verified (`m8_out/2026-12-04 18-20-34.mp4`, `0.94–1.98%` CPU); Bridge `27/27`, Backend `74/74`, Playwright `12/12` passed; `M8F_REPORT.md` written; committed and tagged `demo-freeze`; final stack fresh and `READY FOR OPERATOR`.
