# M6 independent verification

## Part 1 ? baseline (2026-12-03)

Only this report was edited during Part 1; command-generated build/test artifacts are ignored/untracked. Existing user changes were preserved.

| Check | Result | Evidence |
|---|---|---|
| Repository / protected files | PASS | `git diff --name-only ee9a438 --` all protected paths: empty; forbidden generated paths and .env not tracked. E2E/config committed, Playwright devDependency present. |
| Stack / HTTP / data | PASS | Three services healthy initially; deployed main.py SHA256 matches workspace. /health 0.451 s, /runs, /backtest, /backtest/2.1.2/series, existing run record, frontend all HTTP 200. Counts match all four required triples. Eleven healthy samples from 01:05:56 to 01:16:22 Europe/Paris (>10 minutes); no container restart, identical start times and hashes, modes stub/fake throughout. |
| Typecheck / build | PASS | npx tsc --noEmit and npm run build successful (Next 16.5.0, four routes). Initial sandbox EPERM resolved with authorized host execution. |
| Backend tests | PASS | Exact requested Docker command: 30 passed in 4.01 s. |
| Playwright twice | PASS | Run 1: 9 passed, 0 failed, 0 skipped (3.3 m). Run 2: 9 passed, 0 failed, 0 skipped (3.1 m). Both exit 0. |
| a ? modal identity / invalidation | FAIL | frontend/app/page.tsx:48,434-438 stores action only and passes latestProposal. ApprovalModal.tsx lacks proposal-state guard and ID display. |
| b ? modal accessibility | FAIL | ApprovalModal.tsx:41-55 focuses Confirm and handles Escape only; no focus trap or restoration. |
| c ? settings authority | FAIL | page.tsx:64-66, ProposalCard.tsx:67-68, SignalForecastChart.tsx:26, LiveProvider.tsx:218 use numeric fallbacks. Policy prose hardcodes consecutive forecasts/loss/capture; /health omits these policy fields. |
| d ? missing values | FAIL | page.tsx:411-412 invents zero counters; LiveProvider.tsx:60 invents missing=0; SignalForecastChart.tsx:122 renders missing=0 when absent. |
| e ? recorded policy / provenance | FAIL | main.py:start_run omits run_config; run_record uses current _health_settings and current modes. record/page.tsx:548 says FROZEN GATE POLICY. |
| f ? fake GPS | FAIL | page.tsx:147 uses fake separation_m=0; TacticalMapCard receives it and displays 0.0 m. |
| g ? replay start | FAIL | page.tsx:305 Start disabled only by controlBusy, allowing replacement of a running replay. |
| h ? System active tab | PASS | Shell.tsx:96-109 derives aria-current and primary styling from pathname; fresh baseline m6_out/system.png captured at 01:08:33 Europe/Paris and visually inspected: System highlighted. Final capture will assert aria-current first. |
| i ? backtest honesty / errors | FAIL | backtest/page.tsx hardcodes header IDs/zero post-hoc tuning, catches series failures into empty arrays. Card selection already correctly filters split/profile. |
| j ? E2E assertions | FAIL | console.spec.ts checks latency only for ms; reject only visible table; override lacks parent/exact dispatch checks; expiry accepts alternatives without open modal/API410; no 401/injected409/retarget tests; copilot assertion includes user bubble; record depends on approvedRunId from test 2. |
| k ? secrets | PASS | Privately loaded OPERATOR_TOKEN/BRIDGE_TOKEN; 106 tracked/output/log/report files scanned including ZIP members, zero literal secret matches. Values never printed. |

### Evidence

Baseline commits since ee9a438: cd9d511 (read-only endpoints), ab01f5f (console), 9ca860d (Docker/docs), 1abf640 (hydration/E2E), f33c2d0 (notes).

Initial working tree: modified .env.example; untracked VERIFY_M5.md, VERIFY_M6.md, frontend/design/code_4.html, frontend/next-env.d.ts, frontend/tsconfig.tsbuildinfo. None staged or overwritten.

Baseline main.py SHA256: 615522cdd37e0ad077cf551f12f1f86b3e9746ae2086ad314db26a39bd96d3a9 (host and deployed).

ClickHouse `(rows,gap,no_obs)`: 2.1.1=(2849,3,864), 1.8.1=(4799,350,155), 2.1.2=(1319,0,476), 3.3.1=(2279,0,0).

Initial container restart counts: all 0; OOMKilled=false; ExitCode=0. ClickHouse started 2026-12-02T23:21:03Z, backend 23:21:17Z, frontend 23:22:50Z. Modes independently checked inside backend: stub/fake.

Recent Docker logs were also privately scanned: 31,961 bytes, zero token matches.

Health sample times (Europe/Paris): 01:05:56, 01:06:57, 01:08:12, 01:09:14, 01:10:16, 01:11:17, 01:12:18, 01:13:20, 01:14:21, 01:15:22, 01:16:22. All three services healthy at every sample; Docker command overhead introduced sampling drift. Final restart counts 0, OOMKilled=false, ExitCode=0. End-of-baseline replay stopped.
