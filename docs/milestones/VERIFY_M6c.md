# M6 independent verification

## Part 1 - baseline (2026-12-03)

Only this report was edited during Part 1; command-generated build/test artifacts are ignored/untracked. Existing user changes were preserved.

| Check | Result | Evidence |
|---|---|---|
| Repository / protected files | PASS | `git diff --name-only ee9a438 --` all protected paths: empty; forbidden generated paths and .env not tracked. E2E/config committed, Playwright devDependency present. |
| Stack / HTTP / data | PASS | Three services healthy initially; deployed main.py SHA256 matches workspace. /health 0.451 s, /runs, /backtest, /backtest/2.1.2/series, existing run record, frontend all HTTP 200. Counts match all four required triples. Eleven healthy samples from 01:05:56 to 01:16:22 Europe/Paris (>10 minutes); no container restart, identical start times and hashes, modes stub/fake throughout. |
| Typecheck / build | PASS | npx tsc --noEmit and npm run build successful (Next 16.5.0, four routes). Initial sandbox EPERM resolved with authorized host execution. |
| Backend tests | PASS | Exact requested Docker command: 30 passed in 4.01 s. |
| Playwright twice | PASS | Run 1: 9 passed, 0 failed, 0 skipped (3.3 m). Run 2: 9 passed, 0 failed, 0 skipped (3.1 m). Both exit 0. |
| a - modal identity / invalidation | FAIL | frontend/app/page.tsx:48,434-438 stores action only and passes latestProposal. ApprovalModal.tsx lacks proposal-state guard and ID display. |
| b - modal accessibility | FAIL | ApprovalModal.tsx:41-55 focuses Confirm and handles Escape only; no focus trap or restoration. |
| c - settings authority | FAIL | page.tsx:64-66, ProposalCard.tsx:67-68, SignalForecastChart.tsx:26, LiveProvider.tsx:218 use numeric fallbacks. Policy prose hardcodes consecutive forecasts/loss/capture; /health omits these policy fields. |
| d - missing values | FAIL | page.tsx:411-412 invents zero counters; LiveProvider.tsx:60 invents missing=0; SignalForecastChart.tsx:122 renders missing=0 when absent. |
| e - recorded policy / provenance | FAIL | main.py:start_run omits run_config; run_record uses current _health_settings and current modes. record/page.tsx:548 says FROZEN GATE POLICY. |
| f - fake GPS | FAIL | page.tsx:147 uses fake separation_m=0; TacticalMapCard receives it and displays 0.0 m. |
| g - replay start | FAIL | page.tsx:305 Start disabled only by controlBusy, allowing replacement of a running replay. |
| h - System active tab | PASS | Shell.tsx:96-109 derives aria-current and primary styling from pathname; fresh baseline m6_out/system.png captured at 01:08:33 Europe/Paris and visually inspected: System highlighted. Final capture will assert aria-current first. |
| i - backtest honesty / errors | FAIL | backtest/page.tsx hardcodes header IDs/zero post-hoc tuning, catches series failures into empty arrays. Card selection already correctly filters split/profile. |
| j - E2E assertions | FAIL | console.spec.ts checks latency only for ms; reject only visible table; override lacks parent/exact dispatch checks; expiry accepts alternatives without open modal/API410; no 401/injected409/retarget tests; copilot assertion includes user bubble; record depends on approvedRunId from test 2. |
| k - secrets | PASS | Privately loaded OPERATOR_TOKEN/BRIDGE_TOKEN; 106 tracked/output/log/report files scanned including ZIP members, zero literal secret matches. Values never printed. |

### Evidence

Baseline commits since ee9a438: cd9d511 (read-only endpoints), ab01f5f (console), 9ca860d (Docker/docs), 1abf640 (hydration/E2E), f33c2d0 (notes).

Initial working tree: modified .env.example; untracked VERIFY_M5.md, VERIFY_M6.md, frontend/design/code_4.html, frontend/next-env.d.ts, frontend/tsconfig.tsbuildinfo. None staged or overwritten.

Baseline main.py SHA256: 615522cdd37e0ad077cf551f12f1f86b3e9746ae2086ad314db26a39bd96d3a9 (host and deployed).

ClickHouse `(rows,gap,no_obs)`: 2.1.1=(2849,3,864), 1.8.1=(4799,350,155), 2.1.2=(1319,0,476), 3.3.1=(2279,0,0).

Initial container restart counts: all 0; OOMKilled=false; ExitCode=0. ClickHouse started 2026-12-02T23:21:03Z, backend 23:21:17Z, frontend 23:22:50Z. Modes independently checked inside backend: stub/fake.

Recent Docker logs were also privately scanned: 31,961 bytes, zero token matches.

Health sample times (Europe/Paris): 01:05:56, 01:06:57, 01:08:12, 01:09:14, 01:10:16, 01:11:17, 01:12:18, 01:13:20, 01:14:21, 01:15:22, 01:16:22. All three services healthy at every sample; Docker command overhead introduced sampling drift. Final restart counts 0, OOMKilled=false, ExitCode=0. End-of-baseline replay stopped.


## Part 2 - fixes

| Item | Commit | Change |
|---|---|---|
| a | 4c949db | Pin modal state to kind/proposalId; show ID; invalidate decisions when proposal state changes. |
| b | ade8468 | Trap keyboard/programmatic focus and restore opening button on close. |
| c | d0996ab | Health supplies policy fields; remove numeric settings fallbacks; disable decisions during settings outage. |
| d | fe9b73b | Unknown counters show em dash; reconstructed forecasts do not invent missing fractions. |
| e | 8e7441f | Append run_config after engine.start; historical record reads snapshot; legacy config unknown; two regression tests. |
| f | 2d6e8ec | Fake GPS error is unmeasured, with notes and no tactical offset. |
| g | cdd07df | Disable Start while running, with a matching handler guard. |
| i | 10b3166 | Qualify held-out methodology, dynamic header count, visible series errors. |
| j | 5408ff5, 7c2569e, b0edb81, ef25028 | Seventeen independent replay tests; exact API-event assertions; 401/409/410, retargeting, state invalidation, focus, unknown data, assistant-only response; disable traces/videos. |

No product changes for h or k, which already passed. Protected files remain unchanged.

## Part 3 - re-verification

Rebuilt with `docker compose up -d --build`, preserving ClickHouse and all volumes. All three services healthy after rebuild. Host typecheck and production build pass; Docker frontend build also passes. Exact backend test command: **32 passed in 5.44 s**, zero failed/skipped. Health took **0.224 s**; all required endpoints HTTP 200; all four telemetry count triples unchanged.

Host/deployed main.py SHA256: ccb183caf46b639396596d0611c1be424c89e58e395945465899bb5a663b6d3a.

The initial 01:23:57 sampling window and browser pair were interrupted; see diagnostic history below. The final uninterrupted repeat began at 10:55:10 Europe/Paris.


Part 3 diagnostic E2E run: 15 passed, 2 failed, 0 skipped (3.1 m). Failures were an ECONNRESET on a read-only audit GET after retargeting succeeded, and a strict locator matching Next.js's hidden route announcer as well as the visible series error. The automatic next run was interrupted after two completed passes so the harness could be corrected. b0edb81 retries only idempotent reads for ECONNRESET (no HTTP failures, mutation requests, or whole tests), scopes the series-error assertion, and captures the modal at viewport size. Backend logs during this period: zero tracebacks/error lines, no secret matches. See the final successful pair below.


### Final checklist evidence

| Item | Result | Evidence |
|---|---|---|
| a | PASS | page.tsx:48,122,432,448 pins kind/proposalId and finds that ID; ApprovalModal.tsx:40,111,210,265,308 shows ID and disables non-proposed/expired decisions. Real external rejection and injected incoming newer proposal tested. |
| b | PASS | ApprovalModal.tsx:43-68 traps Tab/Shift+Tab and outside focus, restores opener. E2E confirms cycle and Escape restoration. |
| c | PASS | main.py:81-89 publishes policy fields; page.tsx:423 shows settings unavailable; ProposalCard gates absent health; E2E health outage keeps approval disabled. Static search finds no forbidden numeric settings fallbacks. |
| d | PASS | SignalForecastChart.tsx:124,346 shows unknown fraction/counters honestly; LiveProvider omits invented missing fraction. E2E injects missing counters and skipped forecast without fraction, verifies em dashes and unavailable text. |
| e | PASS | main.py:161 writes system run_config after engine.start; main.py:221-226 reads snapshot. record/page.tsx:543,549,553 discloses missing legacy config and uses recorded policy. Backend tests verify later settings changes cannot rewrite history. Legacy run run-20261202T233614-31fc independently checked via API and browser: config/settings/modes null and configuration not recorded visible. |
| f | PASS | page.tsx:152 and TacticalMapCard suppress fake GPS separation; live E2E and screenshots show em dash plus fake-mode note, no offset. |
| g | PASS | page.tsx:309 disables Start while running; handler also guards; E2E verifies Start disabled and Stop enabled, then Start re-enabled after stop. |
| h | PASS | Shell pathname-based aria-current; System screenshot independently retaken after computed background-color reached rgb(36,87,197), then visually inspected. |
| i | PASS | backtest/page.tsx:309 surfaces series error; :333 filters split/profile; :378 qualifies post-hoc loss-of-signal rule. E2E compares cards with actual final.csv by run metadata and injects failed series response. |
| j | PASS | console.spec.ts contains 17 independently provisioned tests with cleanup. API events checked by proposal ID; approval waits 3 s, numeric latency regex, rejected parent no dispatch, override exact child linkage/counts, open-modal TTL + real API410, real401, injected409, WS-retarget prevention, external state invalidation, and assistant bubble after Copilot response. No serial test dependency or skips. |
| k | PASS | Private token scans cover tracked files, m6_out, logs, Playwright report/trace ZIP members. No token values printed or committed. Final scan results below. |

### Screenshots

All eight inspected; modal is viewport-sized, others full-page, 1440 x 1024 browser viewport:

- m6_out/mission_control_idle.png (stopped replay, idle controls)
- m6_out/mission_control_live.png
- m6_out/mission_control_pending.png
- m6_out/approval_modal.png
- m6_out/mission_control.png (mode observed)
- m6_out/backtest.png
- m6_out/record.png
- m6_out/system.png (final active color explicitly checked)


### Interrupted host window and clean repeat

The first corrected full suite passed 17/17 (2.6 m). Its following run completed 16 passes and one chart timeout over an anomalous 1.1-hour elapsed interval; the captured page showed WebSocket offline and series fetch failure. The sampling process also jumped from 01:32:57 to 02:34:15 instead of completing a contiguous minute-by-minute window. Windows System power events confirm sleep at 02:34:20 and resume at 10:52:03. These interrupted results are not counted as the required final verification.

No product change was made for host suspension. At 10:55 Europe/Paris, all Part 1 steps 2-4 were repeated. A process-scoped Windows sleep-prevention lease holds the system awake during this ten-minute sample and is automatically released in finally; no permanent power settings changed. The repeated typecheck/build passes, backend **32 passed in 5.44 s**, /health **0.224 s**, all required endpoints HTTP 200, counts unchanged, deployed hash unchanged. The successful final pair and uninterrupted window are recorded below.


The first awake repeat completed 16 passed / 1 failed / 0 skipped (4.1 m): the unknown-counter WebSocket fixture raced with the initial REST response, which supplied valid real counts. The following run was interrupted after five completed passes to correct that inconsistency. ef25028 supplies unknown counters through both REST and WebSocket and waits for initial forecast hydration before injecting the missing-fraction case. Product behavior was already correctly displaying the valid REST data. The final complete pair below passed against the unchanged deployed application; the uninterrupted ten-minute stack window also passed.


### Final uninterrupted stability window

Eleven samples at exactly one-minute targets, Europe/Paris: 10:55:10, 10:56:10, 10:57:10, 10:58:10, 10:59:10, 11:00:10, 11:01:10, 11:02:10, 11:03:10, 11:04:10, 11:05:10. All three services healthy at every sample; every deployed main.py hash matched ccb183caf46b639396596d0611c1be424c89e58e395945465899bb5a663b6d3a; every mode check stub/fake. Sampling completed with exit 0 and released its temporary sleep lease. Browser verification holds its own process-scoped lease until both test runs finish.

Final E2E run 1: **17 passed, 0 failed, 0 skipped (2.5 m)**, exit 0. Run 2: **17 passed, 0 failed, 0 skipped (2.4 m)**, exit 0. Both final runs used ef25028 and no test retries; all temporary sleep leases released at process completion.


### Final summary

| Check | Result | Exact outcome |
|---|---|---|
| Checklist a-k | PASS | Every row in the final evidence table passed. |
| Frontend typecheck / build | PASS | npx tsc --noEmit and npm run build, exit 0; all four routes. Docker build also passed. |
| Backend tests | PASS | 32 passed, 0 failed, 0 skipped (5.44 s). |
| Final Playwright run 1 | PASS | 17 passed, 0 failed, 0 skipped (2.5 m), exit 0. |
| Final Playwright run 2 | PASS | 17 passed, 0 failed, 0 skipped (2.4 m), exit 0. |
| Contiguous ten-minute stability | PASS | Eleven healthy samples, 10:55:10-11:05:10 Europe/Paris. |
| Deployed code / modes | PASS | Matching SHA256 at every sample; AGENT_MODE=stub, DRONE_MODE=fake throughout. |
| Required endpoints | PASS | HTTP 200; /health 0.224 s on repeat, 0.010 s at end. |
| ClickHouse data | PASS | All four required rows/gap/no_obs triples unchanged, checked again after final suites. |
| Protected / forbidden tracked files | PASS | Protected diff vs ee9a438 empty; no .env, m6_out, node_modules, .next or tsconfig.tsbuildinfo tracked. |
| Secret scan | PASS | 110 tracked/output/log/report files plus ZIP contents; zero literal matches for privately loaded OPERATOR_TOKEN/BRIDGE_TOKEN. Docker logs privately scanned too. |
| Final state | PASS | Replay stopped; three services healthy; all RestartCount=0, OOMKilled=false, ExitCode=0. |

Final container start times (UTC): ClickHouse 2026-12-02T23:21:03.439947867Z; backend 2026-12-03T00:23:13.747748541Z; frontend 2026-12-03T00:23:24.86493733Z. No ClickHouse restart occurred, including through the host suspension, so no restart investigation was necessary. No AirSim or SITL was started; all data volumes preserved.

All eight screenshots were retaken in the final pair (System separately retaken after settled color), with final timestamps 11:04:31-11:06:51 Europe/Paris, and inspected. No remaining failures. Existing unrelated working-tree changes were preserved.

Final Docker log scan: 278,090 bytes, zero token matches, zero tracebacks (scan exit 0).
