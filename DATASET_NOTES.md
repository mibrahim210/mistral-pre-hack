# FGI Jammertest 2025 - dataset notes

Inspection only. No dataset file was modified, moved or deleted. Everything below comes from reading RINEX headers, the first and last epochs, the JSON files, and a read-only streaming pass over S1C values. The largest file opened was 45.7 MB (the 1.8.1 `.25O`), so nothing exceeded the 50 MB threshold. The `.sbf` files (up to 82 MB) and `.rtcm3` files were not opened beyond the first bytes.

## 1. Inventory

103 files, 20 scenarios. Every scenario has 5 files in its own folder, and nothing is missing at the file level.

| Top-level folder | Scenarios | Sub-folders | Files |
|---|---|---|---|
| Jamming | 5 (1.2.1, 1.3.10, 1.4.5 in SF; 1.4.6, 1.8.1 in MF) | MF, SF | 25 |
| Meaconing | 2 (3.1.3, 3.3.1) | MF | 10 |
| Multiple_vectors | 5 (JammingMeaconing 3.1.4, 3.2.10; JammingSpoofing 2.2.2, 2.3.11; SpoofingMeaconing 3.4.4) | one per combination | 25 |
| Spoofing | 6 (2.1.1, 2.2.5, 2.3.5, 2.3.8, 2.3.10 in MF; 2.1.2 in SF) | MF, SF | 30 |
| Unintentional_RFI | 2 (1.18.13 MF, 1.18.7 SF) | MF, SF | 10 |
| root | - | - | `ground_truth_static.csv` (299 B), `JT_25_static_antenna.log` (1.6 KB), `m1_check.py` (7.6 KB, yours) |

Per-scenario file set, with sizes ranging as shown:

| Extension | What it is | Size range |
|---|---|---|
| `.25O` | RINEX 3.04 observation, uncompressed text (not `.crx`, not `.gz`) | 1.7 - 45.7 MB |
| `.25P` | RINEX 3.04 mixed navigation | 0.12 - 0.51 MB |
| `.sbf` | Septentrio Binary Format, raw receiver log (starts with `$@` sync bytes) | 19 - 82 MB |
| `_hascorr.rtcm3` | RTCM3 stream (starts with `0xD3`). The meaning of "hascorr" is not documented. | 0.6 - 1.3 MB |
| `.json` | Scenario metadata: test_id, description, start/end time, power, bands | under 1.1 KB |

No hatanaka-compressed files exist, so `hatanaka` is not needed. RINEX files were produced with `sbf2rin-16.2.0` from the SBF files (headers dated 2026-03 and 2026-08).

## 2. Naming convention

Pattern: `JT25_<test_id>_<attack>_<band-set>.<ext>`

- `JT25` = Jammertest 2025.
- `test_id` = `<category>.<subtest>.<run>`:
  - category 1 = jamming and unintentional RFI (1.18.x)
  - category 2 = spoofing (2.1 incoherent with synthetic ephemerides, 2.2 incoherent with broadcast ephemerides small jump, 2.3 coherent / simulated driving "route 1")
  - category 3 = meaconing (3.1 single receiver, 3.2 two receivers, 3.3 ramped power, 3.4 multiple emitters)
- Attack code: `J` jamming, `S` spoofing, `M` meaconing, `U` unintentional RFI, `JM`, `JS` and `MS` for combined vectors.
- Band-set code: `MF` multi-frequency, or `L1` for the single-frequency (`SF` folder) runs.
- Folder layout: `<Attack>/<MF|SF>/<test_id>/` (Multiple_vectors adds one level, e.g. `JammingSpoofing/2.2.2`).

Naming oddities:
- `Spoofing/SF/2.1.2/JT25_2.1.2_J_L1.*` is labelled `J` (jamming) but is a spoofing test; its JSON confirms spoofing.
- The 2.3.10 JSON description says "2.3.5 ... GPS only", a copy/paste error in the metadata.
- JSON key `Bands` vs `bands`, and `Position` vs `position`, vary between files.
- In 2.2.2 and 2.2.5 the spoofed latitude is written as `-69.27`, probably a sign typo (the antenna is at +69.275).

## 3. RINEX observation headers

All 20 `.25O` files share these header facts:

- RINEX version 3.04, observation data, mixed (`M`).
- `INTERVAL` is 1.000 s in every file.
- Time system is GPS (the `TIME OF FIRST/LAST OBS` lines are labelled `GPS`), with `LEAP SECONDS` = 18.
- `REC # / TYPE / VERS` and `ANT # / TYPE` both say "Unknown". The site log supplies receiver (Septentrio PolaRx5) and antenna (Novatel GNSS-750).
- Marker name `SEPT`. The `APPROX POSITION XYZ` differs a few metres per file (about 1-3 m), so it is a per-file autonomous fix, not the surveyed position. Use the CSV for true position.
- Satellite systems present in the obs-type list: G, E, S, R, C (BeiDou), J (QZSS), I (NavIC). Some files omit J or I.

**C/N0 observables (S\*) per constellation, in the 10 files that have them** (1.4.6, 1.8.1, 1.3.10, 1.4.5, 3.1.3, 3.3.1, 2.2.2, 2.1.1, 2.2.5, 2.1.2; J absent in some):

| System | S\* codes |
|---|---|
| G | S1C, S1W, S2W, S2L, S5Q, S1L |
| E | S1C, S6C, S5Q, S7Q, S8Q |
| S (SBAS) | S1C, S5I (2.2.5 and 2.1.2: S1C only) |
| R | S1C, S1P, S2P, S2C, S3Q |
| C | S1P, S5P, S2I, S7I, S6I, S7D |
| J | S1C, S2L, S5Q, S1L, S1Z, S5P |
| I | S5A |

**S1C exists for GPS (G) and Galileo (E), in 10 of 20 files.** In the other 10 files the header lists only C and L observables, with no S or D at all, so there is no C/N0:

`1.2.1, 3.1.4, 3.2.10, 2.3.11, 3.4.4, 2.3.10, 2.3.5, 2.3.8, 1.18.13, 1.18.7`

That includes both Unintentional_RFI files and every driving-route spoofing run. It looks like an `sbf2rin` export setting, not a receiver limitation. The `.sbf` files should still hold the C/N0 (unverified, the SBF was not decoded).

First and last observation epochs per file are in the scenario table in section 5.

## 4. Ground truth and site log

### `ground_truth_static.csv`
One header line and one data row (2 lines total, 299 B). Columns:

`latitude_EUREF89_deg, longitude_EUREF89_deg, ellipsoidal_height_EUREF89_m, latitude_WGS84_deg, longitude_WGS84_deg, ellipsoidal_height_WGS84_m, North_EUREF89_UTM33, East_EUREF89_UTM33, physical_height_NN2000`

Single row:

`69.2753655, 15.9687079, 41.270, 69.275371277, 15.968720136, 41.270, 7685369.617, 538256.263, 5.424`

This is the surveyed true position of the static antenna (Bleik, Andøy, Norway) in EUREF89 and WGS84. It is not attack timing. Use it to measure position error, not for labelling interference.

### `JT_25_static_antenna.log`
A 54-line IGS site-log form, not a data log. First 60 lines are the whole file. Contents: site Bleik (Andøy, Nordland), receiver Septentrio PolaRx5, antenna Novatel GNSS-750, external cesium frequency standard, approximate ITRF XYZ and lat/lon/height, and one interference note: *"Radio Interferences: Jammertest 2025; Observed Degradations: All; Effective Dates: 2025-09-15/2025-09-19"*.

**It contains no scenario start/end times.** Only the overall campaign dates (day resolution, no time scale stated). The site-log position (69.275371277, 15.968720136, 41.270) equals the WGS84 values in the CSV.

## 5. Time scales (important)

- RINEX epochs and `TIME OF FIRST/LAST OBS` are **GPS time** (UTC + 18 s). Files start at `hh:mm:20` and end at `hh:mm:18`, consistent with that.
- JSON `start_time`/`end_time` are naive timestamps with no zone stated. **They match Norwegian local time (CEST, UTC+2).** I checked this against the data, not just by assumption: converting JSON local time to GPS with `GPS = local - 2 h + 18 s` puts the C/N0 onset within 1 to 3 s of the window start in 7 scenarios (see checks below). Without the conversion the windows would be off by 2 h and fall outside the files.
- Evidence (first S1C epoch where combined G+E mean falls 10% of the way to the trough, or 5 s moving mean):

  | Scenario | JSON start (local) | Converted to GPS | Observed onset (GPS) |
  |---|---|---|---|
  | 1.4.6 | 16:05:00 | 14:05:18 | 14:05:19 |
  | 1.4.5 | 15:40:00 | 13:40:18 | 13:40:19 |
  | 1.3.10 | 14:50:00 | 12:50:18 | 12:50:19 |
  | 2.1.2 | 10:20:00 | 08:20:18 | 08:20:21 |
  | 2.2.2 | 14:40:00 | 12:40:18 | 12:40:22 |
  | 2.2.5 | 14:20:00 | 12:20:18 | 12:20:18 (C/N0 rises) |
  | 2.1.1 | 09:00:00 | 07:00:18 | 07:00:36 |

- The JSON times are therefore "approximately when the operator started the transmission", good to a few seconds. They are not receiver-synchronised. Treat the window start as a label with maybe +/-10 s uncertainty.
- For `m1_check.py`, pass `--gt-start/--gt-end` in GPS time (converted as above).

## 6. Scenario table

Windows are JSON local time converted to GPS time. "Coverage" compares the converted window end with the RINEX last epoch. All 20 scenarios have `.25O`, `.25P`, `.sbf`, `.rtcm3` and `.json`.

| ID | Attack | Folder | C/N0 | RINEX first (GPS) | last | Duration (min) | JSON window (local) | Window (GPS) | Coverage | Power |
|---|---|---|---|---|---|---|---|---|---|---|
| 1.4.6 | jamming | Jamming/MF | S1C | 09-15 14:02:20 | 14:17:18 | 15.0 | 16:05 to 16:15 | 14:05:18-14:15:18 | full | constant |
| 1.8.1 | jamming (pyramid) | Jamming/MF | S1C | 09-15 14:27:20 | 15:47:18 | 80.0 | 16:30 to 17:45 | 14:30:18-15:45:18 | full | "constant" (see note) |
| 1.2.1 | jamming | Jamming/SF | **none** | 09-15 11:57:20 | 12:13:18 | 16.0 | 14:00 to 14:10 | 12:00:18-12:10:18 | full | constant |
| 1.3.10 | jamming (sweep) | Jamming/SF | S1C | 09-15 12:47:20 | 13:03:18 | 16.0 | 14:50 to 15:00 | 12:50:18-13:00:18 | full | constant |
| 1.4.5 | jamming | Jamming/SF | S1C | 09-15 13:37:20 | 13:52:18 | 15.0 | 15:40 to 15:50 | 13:40:18-13:50:18 | full | constant |
| 3.1.3 | meaconing | Meaconing/MF | S1C | 09-16 08:17:20 | 08:33:18 | 16.0 | 10:30 to 10:40 | 08:30:18-08:40:18 | **ends 7 min early** | constant |
| 3.3.1 | meaconing | Meaconing/MF | S1C | 09-16 09:13:20 | 09:51:18 | 38.0 | 11:20 to 11:56 | 09:20:18-09:56:18 | **ends 5 min early** | ramped |
| 3.1.4 | jam + meacon | Multiple_vectors/JammingMeaconing | **none** | 09-16 08:42:20 | 09:02:18 | 20.0 | 10:55 to 11:05 | 08:55:18-09:05:18 | **ends 3 min early** | constant |
| 3.2.10 | jam + meacon | Multiple_vectors/JammingMeaconing | **none** | 09-16 11:57:20 | 12:38:18 | 41.0 | 14:00 to 14:45 | 12:00:18-12:45:18 | **ends 7 min early** | switching |
| 2.2.2 | jam + spoof | Multiple_vectors/JammingSpoofing | S1C | 09-17 12:37:20 | 12:58:18 | 21.0 | 14:40 to 14:55 | 12:40:18-12:55:18 | full | constant |
| 2.3.11 | jam + spoof | Multiple_vectors/JammingSpoofing | **none** | 09-17 14:08:20 | 14:28:18 | 20.0 | 16:10 to 16:25 | 14:10:18-14:25:18 | full | constant |
| 3.4.4 | spoof + meacon | Multiple_vectors/SpoofingMeaconing | **none** | 09-16 14:57:20 | 15:30:18 | 33.0 | 17:00 to 17:28 | 15:00:18-15:28:18 | full | in sequence |
| 2.1.1 | spoofing | Spoofing/MF | S1C | 09-17 06:57:20 | 07:44:48 | 47.5 | 09:00 to 09:40 | 07:00:18-07:40:18 | full | **ramp** |
| 2.2.5 | spoofing | Spoofing/MF | S1C | 09-17 12:18:20 | 12:37:18 | 19.0 | 14:20 to 14:35 | 12:20:18-12:35:18 | full | constant |
| 2.3.10 | spoofing | Spoofing/MF | **none** | 09-17 13:53:20 | 14:08:18 | 15.0 | 15:55 to 16:05 | 13:55:18-14:05:18 | full | constant |
| 2.3.5 | spoofing | Spoofing/MF | **none** | 09-17 13:38:20 | 13:53:18 | 15.0 | 15:40 to 15:50 | 13:40:18-13:50:18 | full | constant |
| 2.3.8 | spoofing | Spoofing/MF | **none** | 09-17 13:22:20 | 13:38:18 | 16.0 | 15:25 to 15:35 | 13:25:18-13:35:18 | full | constant |
| 2.1.2 | spoofing | Spoofing/SF | S1C | 09-17 08:16:20 | 08:38:18 | 22.0 | 10:20 to 10:35 | 08:20:18-08:35:18 | full | **ramp** |
| 1.18.13 | unintentional RFI | Unintentional_RFI/MF | **none** | 09-16 13:53:20 | 14:12:18 | 19.0 | 16:00 to 16:15 | 14:00:18-14:15:18 | **ends 3 min early** | sweep |
| 1.18.7 | unintentional RFI | Unintentional_RFI/SF | **none** | 09-16 13:23:20 | 13:42:18 | 19.0 | 15:35 to 15:50 | 13:35:18-13:50:18 | **ends 8 min early** | sweep |

### What the S1C data shows (measured, GPS+Galileo S1C, 1 Hz)

Pre-window clean time, onset speed and shape for the 10 usable scenarios. "Onset 10%-90%" is my emulation of the `m1_check.py` ramp logic (see section 8), not the script's own output.

| ID | Clean pre-roll | Baseline to trough (dB-Hz) | Onset 10%-90% | Observed shape |
|---|---|---|---|---|
| 1.4.6 | 2.9 min | 39.5 to 19.4 | 4 s | Step |
| 1.4.5 | 2.9 min | 39.3 to 19.0 | 11 s | Step |
| 1.3.10 | 2.9 min | 38.4 to 19.0 | 4 s | Step |
| 1.8.1 | 2.9 min | 39.7 to 21.3 | 1439 s, but this is the staging effect (below) | Repeated 5-min cycles, each deeper than the last |
| 2.1.1 | 2.9 min | 37.7 to 20.2 | 900 s | **Smooth decline** over ~20 min, then GPS tracking lost 07:22-07:40 |
| 2.1.2 | 3.9 min | 38.5 to 19.0 | 32 s | Fast drop, GPS tracking lost for the rest of the window |
| 2.2.2 | 2.9 min | 38.1 to 26.1 (then up to 50.3) | 2 s | Jam step, 4 min of no epochs, then C/N0 jumps to ~50 dB |
| 2.2.5 | 1.9 min | 39.4 to 48.6 | 0 s | C/N0 **rises** about 10 dB (spoofer stronger than the real signals) |
| 3.3.1 | 6.9 min (but see note) | 35.3 to 22.6 | 362 s | **Smooth decline** over ~10 min, recovery over ~15 min |
| 3.1.3 | 12.9 min (not clean) | 40.9 to 35.7 | 2 s | Not a clean onset (see open questions) |

Notes on shape:
- **1.8.1 pyramid:** JSON says constant 50 W and "pyramid" over bands in sequence. The GPS L1 C/N0 shows 5-minute cycles from 14:35 to 15:40 GPS, each dipping deeper (about 36, 34, 32, 21 dB, then no GPS tracking, then 22 dB) and recovering in between. That is a staged pattern, which is why the lead time is non-zero. Not a smooth ramp.
- **2.1.1:** matches the JSON (5 dB steps every 3 min, 3.16e-7 to 0.316 W). It is the cleanest gradual onset in the whole dataset. The individual 5 dB steps are not visible in the 60 s averages (not checked at 1 Hz).
- **3.3.1:** the decline starts at about 09:16-09:17 GPS, 4 min before the JSON start (09:20:18). The JSON start is therefore not the true onset for this run.
- Missing epochs: 1.8.1 has 350 s with no epoch, 2.2.2 has 210 s, 2.1.1 has 3 s, all others 0. Epochs where the receiver outputs rows but no GPS S1C (no-obs) are common during heavy interference (for example 598 s in 1.3.10, 1136 s in 2.1.1).

## 7. Recommendations (4 scenarios)

| Role | Scenario | Why |
|---|---|---|
| Tuning, jamming | **1.8.1** (Jamming/MF, `JT25_1.8.1_J_MF.25O`) | The only jamming run with a staged pattern, which is the only real source of lead time among the jamming files. 75 min window, has S1C, 45.7 MB, no coverage problems. Window 14:30:18-15:45:18 GPS. Caveat: it has 350 missing seconds and the JSON calls it "constant", so verify visually before tuning. Fallback if you want a single clean event: 1.4.6 (MF, step, 10 min, constant 50 W). |
| Tuning, spoofing | **2.1.1** (Spoofing/MF) | The only run with a documented power ramp (5 dB every 3 min), and the data confirm a smooth ~20 min C/N0 decline. Window 07:00:18-07:40:18 GPS. Caveat: late in the ramp GPS S1C disappears completely, so the pipeline must handle no-obs seconds. |
| Held-out backtest | **2.1.2** (Spoofing/SF) | Spoofing again, but different band set (L1 only), different time of day (08:20 vs 07:00), and never used in tuning. Onset about 32 s, so lead time is short and it is a harder test than 2.1.1. Window 08:20:18-08:35:18 GPS. Alternative if you prefer a jamming hold-out: 1.3.10 (sweep jamming, a different waveform from the PRN/pyramid used in tuning), but it is a step onset (4 s). Note the file is named `..._J_L1` despite being spoofing. |
| Clean baseline | **Pre-roll segments**, starting with 2.1.2 (08:16:20-08:20:13 GPS, 3.9 min, median 38.4 dB-Hz, no gaps) | The dataset has no dedicated clean file and no clean stretch over about 4 min. The clean data is the 3-4 min before each attack window. To get a longer baseline, concatenate pre-rolls from the files you do not use for tuning. Do not use Unintentional_RFI (interference, and no S1C anyway). 3.1.3 looks long (12.9 min pre-roll) but contains an unexplained event from 08:20 to 08:30 GPS, so it is not clean. |

Optional lead-time stress test (not jamming or spoofing, so outside your brief): 3.3.1 meaconing with ramped power shows a gradual ~6 min onset, the best-shaped decline after 2.1.1.

**How to check ramp shape for any scenario without the JSON:** plot 1 Hz mean S1C (G+E) around the window with a 5 s moving mean, then measure the time from 10% to 90% of the drop (this is exactly what the `Ramp:` line in `m1_check.py` does). Under about 5 s it is a step. Also check the satellite count: a staged or ramped attack often shows satellites dropping out one by one.

## 8. `m1_check.py`

I ran it, unmodified, on the recommended tuning jamming file:

```
python m1_check.py Jamming/MF/1.8.1/JT25_1.8.1_J_MF.25O --gt-start 2025-09-15T14:30:18 --gt-end 2025-09-15T15:45:18
```

It failed immediately:

```
  File "...\m1_check.py", line 13, in <module>
    import georinex as gr
ModuleNotFoundError: No module named 'georinex'
```

**Cause:** `georinex` is not installed (nor `hatanaka`). `matplotlib`, `pyarrow` and `xarray` were also not found on `pip list`. `pandas` 2.2.3 and `numpy` 2.4.6 are present. I did not install anything. You said to ask first.

**Two more problems to know about before you do install:**
1. The script writes `<file>_m1.png` and `<file>_m1.parquet` **next to the input file**. That would put new files inside the dataset folder. Run it on a copy of the `.25O` in a scratch folder (or let me change the output path, which means editing the script, which I was told not to do).
2. It will `STOP` on the 10 files that have no S1C (for example 1.2.1) because `--meas S1C` is not in the header.

**Substitute, clearly not the script's output:** I replicated the `Ramp:` logic in a stand-alone script on my own S1C pass (GPS+Galileo, 5 s rolling mean, 60 s baseline, 5th percentile trough). For 1.8.1: baseline 39.7, trough 21.3 dB-Hz, drop 18.4 dB, 10% crossing at 14:31:25, 90% crossing at 14:55:24, so 1439 s, which `m1_check.py` would label **GRADUAL onset (good for forecasting)**. Read that label with care: it comes from the staged cycles, not from one smooth ramp. I could not produce its span, gap, no-observation seconds or C/N0 range lines, since those need georinex. My own pass found no missing epochs before 14:30 and 350 missing epochs overall in 1.8.1.

## 9. Open questions

1. **JSON time scale is inferred, not documented.** Local time (UTC+2) fits 7 scenarios to within seconds, but nothing in the dataset or the site log says so. Worth confirming with FGI or the dataset's Etsin description.
2. **10 of 20 RINEX files have no S\* observables.** Is that intentional? Can the SBF be re-converted with `sbf2rin`/RxTools including C/N0, or should C/N0 be decoded from SBF `MeasEpoch` blocks? I did not open the SBF. That would also restore 1.18.x Unintentional RFI, 2.3.x driving spoofing, and 1.2.1.
3. **Six RINEX files end before their JSON window does:** 3.1.3 (7 min), 3.2.10 (7 min), 3.3.1 (5 min), 3.1.4 (3 min), 1.18.13 (3 min), 1.18.7 (8 min). Either the RINEX conversion truncated them or the JSON windows are wrong. Does the SBF cover the full window?
4. **3.1.3 contents.** The file starts at 08:17:20 GPS, but C/N0 dips at 08:20 and rises to ~43 dB from 08:23 to 08:29 before the JSON start (08:30:18). That looks like a different, earlier test captured in this file. Not resolved.
5. **1.8.1 is described as "constant" 50 W, but the data show staged cycles.** Is the pyramid a power ramp, a band sequence, or both? The ordering in the JSON comment (E6, E5b, L5, G2, L2, B1I, G1, L1) puts L1 last, yet GPS L1 already degrades from 14:35.
6. **Meaning of `_hascorr.rtcm3`.** Probably RTCM corrections from a reference, possibly irrelevant for this task. Not opened.
7. **Receiver and antenna are "Unknown" in every RINEX header**; the site log is the only source.
8. **No clean reference stretch** longer than about 4 min exists in this folder. Is a separate quiet-day recording available elsewhere in the Etsin dataset (the log lists 2025-09-15 to 2025-09-19, but only 15-17 September are here)?
9. **Spoofing C/N0 can go up, not down** (2.2.5, 2.2.2 reach 50 dB-Hz). If the forecast target is "C/N0 degradation", these runs will not behave as expected. Decide whether to use `cn0_std`, `sat_count` or position error for spoofing.

Scratch outputs (header dumps, per-epoch S1C CSVs) are in the session scratchpad, not in this repo.
