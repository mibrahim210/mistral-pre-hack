# M8s progress

Timebox: started 2026-12-04 01:51 UTC (02:51 Europe/Paris); deadline 05:21 UTC (06:21 Paris). Base commit: 000677a. No protected backend edits, safety threshold changes, dataset/venv/MinIO changes, WSL shutdown/config changes or driver installs are authorized.

## Step 1 — read-only forensics

- Read the requested reports, bridge sources, crash signatures and bridge logs. Evidence: `m8_out/m8s/forensics.json`; repeatable extractor: `scripts/m8s_forensics.py`.
- Log ends: 23:22:45.518, 23:27:23.498, 23:32:07.713 UTC, all receiving-rotor-control errors. First run's final 10 s contain five ramp steps (9–11 m), then heartbeat-age 3.9647 s refusal at 23:22:43.518. The other windows contain only HTTP audit records.
- Existing logs lack AirSim RPC begin/end records. Exact in-flight RPCs and actual marker counts per second are not retrospectively verifiable. Source schedules two persistent trace segments per truth-loop iteration (nominal 1 Hz), while a ring-clear can redraw up to 500 stored pairs; this is a source bound, not a measured crash cause.
- The only CrashContext XML was modified at 20:40:09 UTC, predating these runs, and records an access violation at address 0x130. It is not a callstack for the three ucrtbase/0xc0000409 exits.
- Three matching WER archive directories exist but their contents are access-denied even from the approved execution context; permissions were left unchanged. Windows Application Error signatures remain available in `m8_out/verify-crashes.json`.
- No H1/H2/H3 cause is established yet. New transport-level method-only timings will distinguish overlap, plot rate and stalled calls prospectively.
