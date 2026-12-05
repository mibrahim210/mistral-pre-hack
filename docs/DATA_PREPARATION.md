# Data preparation log

How the GNSS interference data was turned into the 1 Hz tables used for forecasting.
Keep this file updated whenever a processing step changes. Last update: 2026-12-02.

## 1. Source

- **Dataset:** FGI Jammertest 2025 GNSS interference dataset (Finnish Geospatial Research Institute),
  Etsin Fairdata: https://etsin.fairdata.fi/dataset/095782a8-4e31-456e-8719-7021b4c96362
- **Content:** 20 scenarios recorded at Bleik, Andøya, Norway, 15–17 Sept 2025, by a static
  Septentrio PolaRx5 receiver. Each scenario has 5 files: `.25O` (RINEX 3.04 observations, 1 Hz,
  GPS time), `.25P` (navigation), `.sbf` (raw), `_hascorr.rtcm3`, `.json` (metadata).
- **Also in the archive:** `ground_truth_static.csv` (surveyed antenna position, not attack timing)
  and `JT_25_static_antenna.log` (IGS site log, campaign dates only).
- The raw dataset folder is **never modified**. All outputs go to `m1_out/`, `m3_out/` and ClickHouse.
- Full inspection notes: `DATASET_NOTES.md`.

## 2. Time scale

- RINEX epochs are **GPS time** (UTC + 18 s).
- Scenario JSON start/end times are **Norwegian local time (UTC+2)**. This is not documented; it was
  inferred because, after conversion, measured C/N0 onsets land within 1–3 s of the window start
  in 7 scenarios.
- Conversion used everywhere: **GPS = local − 2 h + 18 s**. Window starts are treated as ±10 s labels.

## 3. Scenario selection

Only 10 of 20 RINEX files contain C/N0 (`S*`) observables; only those are usable.

| Scenario | Type | Split | Attack window (GPS) | Why |
|---|---|---|---|---|
| 2.1.1 | Spoofing, power ramp | tune | 2025-09-17 07:00:18 – 07:40:18 | Gradual decline 07:00–07:21, then spoofer capture 07:22–07:40 |
| 1.8.1 | Jamming, pyramid | tune | 2025-09-15 14:30:18 – 15:45:18 | Many ~5 min step dips, deepening then easing |
| 2.1.2 | Spoofing (L1; file named `J`) | holdout | 2025-09-17 08:20:18 – 08:35:18 | Fast onset (~32 s), never used for tuning |
| 3.3.1 | Meaconing, ramped | holdout | attack counted from 09:15:18 (JSON says 09:20:18) | Observed decline starts ~09:16; file ends ~09:51, 5 min before the JSON end |

Not used: the 10 files without C/N0 (both Unintentional_RFI files and the driving-route spoofing
runs), the other truncated files, and 3.1.3 (unexplained event in its pre-roll).
Clean baseline: the pre-attack stretch of each file (about 3–4 min).

## 4. Processing steps (`m1_check.py`)

1. **Header check:** RINEX version, interval, observables. Stop if `S1C` is missing.
2. **Load:** `georinex` reads only `S1C` for GPS (G) and Galileo (E).
3. **Per-epoch features:** across tracked satellites, `avg_cn0` (mean), `min_cn0`, `cn0_std`
   (spread), `sat_count`. Missing C/N0 stays missing (never 0).
4. **Epoch presence from the raw file:** epoch times are read from the RINEX `>` record lines,
   because georinex silently drops epochs that have no selected observable.
5. **1 Hz grid** over the file's full span, with two separate flags:
   - `gap = 1`: the receiver wrote no epoch in that second (`sat_count` empty).
   - `no_obs = 1`: an epoch exists but has no usable G/E `S1C` (`sat_count = 0`, C/N0 empty).
     This is **not** proof of receiver lock loss.
6. **Outputs:** `m1_out/<file>_m1.parquet` (1 Hz table) and `m1_out/<file>_m1.png`
   (C/N0, satellites, C/N0 spread, attack window shaded).
7. **Held-out discipline:** 2.1.2 and 3.3.1 were parsed without ground-truth arguments, their
   reports were written to `m1_out/holdout_logs/`, and their plots and C/N0 values were not viewed.

## 5. Load into ClickHouse (`load_clickhouse.py`)

- ClickHouse 26.11 in Docker (`clickhouse` container; HTTP 8123, native 9009 because MinIO uses 9000).
  Credentials in `.env` (git-ignored).
- **`gnss_telemetry`**: `ts` (GPS time, stored without shifting), `scenario_id`, `split`,
  `avg_cn0`, `min_cn0`, `cn0_std`, `sat_count` (all nullable), `no_obs`, `gap`.
- **`scenarios`**: attack type, split, attack window (GPS time), note.
- The loader drops and recreates both tables, then checks row, gap and no-obs counts against the
  parquet files.

## 6. Results of the checks

| Scenario | Split | Rows (1 Hz) | Gap s | No-obs s | Check |
|---|---|---|---|---|---|
| 2.1.1 | tune | 2849 | 3 | 864 | OK |
| 1.8.1 | tune | 4799 | 350 | 155 | OK |
| 2.1.2 | holdout | 1319 | 0 | 476 | OK |
| 3.3.1 | holdout | 2279 | 0 | 0 | OK |

Derived from tuning data only: demo review threshold **≈ 22 dB-Hz** (C/N0 when the satellite count
first stays below 80% of baseline in 2.1.1, at 07:15:28 GPS).

## 7. Known issues and decisions

- Spoofing can **raise** C/N0 (2.2.5, 2.2.2, and 2.1.1 after 07:22). C/N0 degradation alone misses it;
  high C/N0 with ≤5 satellites for ≥20 s is flagged as possible capture.
- Low `cn0_std` also occurs under heavy jamming, so it is not a spoofing signature.
- Six RINEX files end before their JSON window; the SBF files may hold the missing data (not decoded).
- 10 RINEX files lack C/N0; it may be recoverable from SBF (not done).

## 8. Reproduce

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install georinex xarray pandas numpy matplotlib pyarrow clickhouse-connect
.\.venv\Scripts\python.exe m1_check.py "Spoofing\MF\2.1.1\JT25_2.1.1_S_MF.25O" --gt-start 2025-09-17T07:00:18 --gt-end 2025-09-17T07:40:18 --out-dir m1_out
.\.venv\Scripts\python.exe m1_check.py "Jamming\MF\1.8.1\JT25_1.8.1_J_MF.25O" --gt-start 2025-09-15T14:30:18 --gt-end 2025-09-15T15:45:18 --out-dir m1_out
.\.venv\Scripts\python.exe m1_check.py "Spoofing\SF\2.1.2\JT25_2.1.2_J_L1.25O" --out-dir m1_out
.\.venv\Scripts\python.exe m1_check.py "Meaconing\MF\3.3.1\JT25_3.3.1_M_MF.25O" --out-dir m1_out
.\.venv\Scripts\python.exe load_clickhouse.py
```

Versions used: Python 3.11, georinex 1.16.2, xarray 2026.9.0, pandas 3.1.2, numpy 2.4.6,
clickhouse-connect 1.14.0, ClickHouse 26.11.7.10.
