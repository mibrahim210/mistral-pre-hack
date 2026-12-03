# M6 verification — 2 December 2026

## Summary

**M6 is not verified ready for a demo.** Reviewed working tree at HEAD `9ca860d`,
against baseline `ee9a438`. Runtime observations were taken on 2 December 2026,
including approximately 20:00–20:01 Europe/Paris. This is a read-only review:
this report is the only file intentionally written. No edits to implementation,
commits, installs, builds, replay starts, approvals, rejections, service restarts,
or data changes were performed.

| Item | Result | Evidence / qualification |
|---|---|---|
| A. History, protected files, tracked artifacts and secrets | **PASS** | Three M6 commits; protected paths unchanged in every commit and current diff. No forbidden generated paths or configured secret values found in tracked content. Working tree is not clean; see details. |
| B. Required placeholder search | **FAIL** under the specified literal rule | Three `28.0` matches in scheduler dependency metadata, not comments. No listed strings found in runtime UI source. These are dependency-version false positives, not fabricated UI metrics. |
| C. Every displayed number from an API field | **FAIL** | Most measurements use APIs, but operational settings have numeric fallbacks and policy/counter text contains literals. Component-by-component inventory below. |
| D. Operator token handling | **PASS** for inspected code and scanned artifacts | UI input → sessionStorage → X-Operator-Token header. No configured secret values found in scanned committed files/history or local logs. Live browser behavior was not exercised. |
| E. Backend endpoints, CSV parity and tests | **FAIL** overall | Committed JSON passes **168/168 exact field comparisons** against CSV. Deployed `/backtest`, series and record endpoints return 404; deployed source is older than working-tree source. Backend test execution **NOT VERIFIABLE**. |
| F. Build, TypeScript, Playwright and nine-case coverage | **FAIL** overall | Read-only TypeScript check exits 1: missing `@playwright/test`. Build and Playwright runs **NOT VERIFIABLE**. Nine cases declared, none execution-verified; coverage weaknesses below. |
| G. Modal and rejection safety behavior | **NOT VERIFIABLE** end to end | Static guards and semantic error messages are present; Reject does not invoke executor. No functioning UI or successful ClickHouse rejection query to confirm runtime behavior. |
| H. Screenshot/design comparison and justifications | **NOT VERIFIABLE** | Four reference PNGs inspected. `m6_out/` and `M6_UI_NOTES.md` are absent. Source-derived differences listed below are not screenshot verification. |
| I. Current safe/healthy state | **FAIL** overall | Root and deployed configuration use fake mode; `/runs/current` returns null. Backend is unhealthy, frontend is absent/unreachable, and ClickHouse was not consistently available. |

## Details

### A. Repository history and scope

`git log --oneline ee9a438..HEAD`:

```text
9ca860d Add frontend Docker service and console sign-in docs
ab01f5f Build Next.js 16 Forewarn web console (Mission Control, Backtest, Record, System)
cd9d511 Add M6 read-only backtest, run record, and health endpoints
```

`git diff --stat` produced no changed hunks; Git issued an LF/CRLF warning for
`.env.example`. `git diff --stat ee9a438..HEAD` reported **35 files changed,
7,825 insertions, 9 deletions**. The baseline comparison is important: the plain
unstaged diff does not describe the already committed M6 implementation.

**PASS — protected paths.** Both the baseline-to-working-tree diff and per-commit
`git diff-tree --name-only -r <commit> -- <protected paths>` were empty for:

```text
backend/app/store.py
backend/app/executor.py
backend/app/alerts.py
backend/app/engine.py
backend/app/agent.py
backend/app/drone.py
drone_bridge/
```

**PASS — tracked artifacts.** `git ls-files` contained no path components named
`m6_out`, `node_modules`, or `.next`, and no tracked `.env`/environment-specific
secret files or `.pem`/`.key` files. `.gitignore:1` excludes `.env`;
`.gitignore:7` and `.gitignore:8` exclude node_modules and .next;
`.gitignore:31` excludes m6_out. Docker exclusions additionally include design,
e2e, test output and `.env*` (`frontend/.dockerignore:1`).

**PASS — scoped secret scan.** Configured nonempty credential values were loaded
privately in memory and compared against current tracked files, all changed
blobs in the three M6 commits, and two files under existing local log locations.
There were **zero matches**. Values were never emitted. This establishes absence
of the configured credentials in those artifacts; it cannot establish absence
of arbitrary unknown credentials or unavailable browser/remote logs.

Working-tree status before writing this report:

```text
 M .env.example
?? VERIFY_M5.md
?? frontend/design/code_4.html
?? frontend/e2e/
?? frontend/next-env.d.ts
?? frontend/playwright.config.ts
?? frontend/tsconfig.tsbuildinfo
```

The E2E suite/configuration are therefore **not part of the committed M6 work**.
The pre-existing files above were left unchanged. This report adds only
`?? VERIFY_M6.md`.

### B. Required string search

Search covered first-party frontend files, including untracked E2E/config files
and package-lock.json. Excluded the requested design directory and generated
dependency/build trees (`node_modules`, `.next`, tsconfig.tsbuildinfo). Searching
vendored dependencies is not a test of placeholder UI data.

| Literal | Result | Hits |
|---|---|---|
| `28 dB` | PASS | 0 |
| `28.0` | **FAIL** | 3, listed below |
| `120 m` | PASS | 0 |
| `Lindqvist` | PASS | 0 |
| `OP-04` | PASS | 0 |
| `412 ns` | PASS | 0 |
| `GNSS-INS` | PASS | 0 |
| `94.2` | PASS | 0 |
| `16.4` | PASS | 0 |
| `42 ` | PASS | 0 |
| `cryptographic` | PASS | 0 |
| `forewarn-cn0` | PASS | 0 |
| `1.84 km` | PASS | 0 |
| `googleusercontent` | PASS | 0 |
| `cdn.tailwindcss` | PASS | 0 |
| `fonts.googleapis` | PASS | 0 |

The three failures are `frontend/package-lock.json:1743` (`scheduler` dependency
range), `:1750` (scheduler version), and `:1751` (resolved package URL), each
containing **0.28.0**. They are genuine dependency metadata, not displayed
measurement data, but are not harmless comments; the requested rule therefore
requires FAIL. No reason was found to change a valid dependency merely to remove
this substring. Fonts are locally imported (`frontend/app/layout.tsx:2`).

### C. Displayed-number and data-field inventory

Sources: initial REST hydration and WebSocket updates are centralized in
`frontend/components/LiveProvider.tsx:193`, `:263`, `:299`, `:368`.
Display geometry, CSS pixel sizes, unit conversions, rounding and axis choices
are distinguished below from measured/API quantities.

| Component | API fields used for displayed data | Evidence / result |
|---|---|---|
| Simulator | `/health.drone_mode`; `/drone/state.mode`, `armed`, `relative_alt_m`, `simulated`, `error`, `disturbance_active`; trail from `true_ned[0..2]`, `reported_ned[0..2]`; run alert_active/reason | `SimulatorViewport.tsx:21–35`, `:57–117`, `:122`. **PASS** for vehicle measurements. SVG bounds/grid spacing are local display calculations, not measured terrain dimensions. Fake mode explicitly shows no position plot. |
| Tactical map | `/drone/state.separation_m`, `disturbance_active` | `TacticalMapCard.tsx:14–23`, `:41`, `:236`. **PASS** for displayed GPS error. Marker placement uses a fixed schematic anchor plus a capped separation-based offset; it does not use actual N/E coordinates. Explicitly labelled fictional/not to scale. Do not describe it as a geographical tracking map. |
| KPIs | run.latest_obs or telemetry `avg_cn0`, `no_obs`, `sat_count`; run.baseline_sats; drone.separation_m; run.cutoff and alert event.recorded_ts/detail.ts | `app/page.tsx:123–157`, `:357–400`; alert hydration `LiveProvider.tsx:159`. **PASS** for the four measurements; since-alert is calculated in recorded time. Threshold coloring inherits the settings fallback problem below. |
| Forecast chart | telemetry `ts`, `avg_cn0`, `no_obs`; forecast `cutoff`, `q10`, `q50`, `q90`, `horizon_s`, `threshold`, `skipped`, `missing`, `latency_ms`; run forecast counts | `SignalForecastChart.tsx:26–32`, `:63–143`, `:338`. **FAIL** on strict API-only requirement: local 60-second horizon fallback and fixed displayed axes. Curves themselves use API arrays; missing observations split the line. |
| Proposal card | proposal `state`, `expires_wall`, `episode`, `origin`, `action`, `id`, `suggested_type`, `type_confidence`, `rationale`, `trace_id`; evidence `evidence_cutoff`, `trigger`, `threshold_dbhz`, forecast.q10_min/horizon_s, last_60s.cn0_mean_60s/sats_min_60s/no_obs_s_60s, baseline.cn0/sats, capture_suspected; health settings/trace URL | `ProposalCard.tsx:67`, `:123–205`, `:234–297`. **FAIL** for literal policy text/settings fallbacks: 2 forecasts, 10 seconds, ≤5 satellites and 60-second window labels are not all supplied as API policy fields. Confidence is correctly described as experimental. |
| Confirmation modal | proposal `expires_wall`, `action`, `id`, `episode`, evidence.evidence_cutoff; run.alert_active/episode; operator.name from UI session | `ApprovalModal.tsx:35`, `:52`, `:73`, `:77`, `:187–235`. **PASS** for proposal measurements. TTL is API expiry minus local wall clock; operator is deliberately UI-supplied, not an API field. |
| Execution card | events scoped by proposal_id: dispatching.wall_ts; ack_accepted/ack_rejected/mode_observed/outcome_unknown detail.ack_ms, observed_ms, error, simulated; proposal.action/state | `ExecutionCard.tsx:13–49`, `:52–113`. **PASS** for latency numbers. Values are not inferred from styling or hardcoded times. |
| Event log | events `wall_ts`, `recorded_ts`, `event`, `actor`, `proposal_id`; detail `scenario_id`, `speed`, `cn0`, `sats`, `episode`, `reason`, `action`, `suggested_type`, `parent`, `why`, `error`, `ack_ms`, `observed_ms`, `observed_mode`, `simulated`; displayed counts from event-array lengths | `EventLogTable.tsx:36–126`, `:140–155`, `:190–207`. **PASS** for displayed event numbers. |
| Backtest | `/backtest.frozen_before_holdout` model/context_s/horizon_s/step_s/threshold_dbhz/notes; rows run_id/scenario/split/profile/model/context_s/horizon_s/step_s/threshold/first_alert/crossing/lead_s/episodes/episodes_true/precision/coverage/mae_q50/mae_naive/false_alerts/made/skipped/latency_ms_median; series `t`, `cn0`; scenario attack_type/note/window_start | `app/backtest/page.tsx:22–101`, `:291–334`, `:392–512`, `:551–578`. **FAIL** on strict API-only wording: `:377` hardcodes the two held-out scenario IDs/count, `:458` prints nominal 80%, `:502` prints the 5-second bucket setting. Metrics and recorded curves use APIs. The 5-second series query is an explicit client request, not fabricated measurements. |
| Assurance record | `/runs` run_id/scenario_id/speed; `/runs/{id}/record.run.started_wall`; record.settings.threshold_dbhz/ttl_s/context_s/horizon_s; forecast_summary.count/median_latency_ms; record.proposals and events, including episode, timestamps, evidence.forecast.q10_min, ack_ms/observed_ms, simulated, actor; record.trace_url/provenance | `app/record/page.tsx:34–63`, `:110–147`, `:194–239`, `:279`, `:305–366`, `:469`, `:551`. **PASS** for field provenance, subject to historical-record issue below. Stage numbers 1–5 are layout labels, not measurements. |
| System | `/health.clickhouse`, agent_mode, drone_mode, langfuse, operator_token_configured, allowed_actions, settings model/context_s/horizon_s/step_s/threshold_dbhz/ttl_s; `/drone/state` JSON; local WebSocket connection flag; API_BASE configuration | `app/system/page.tsx:58`, `:169–216`, `:254–270`. **PASS** for health/settings numbers. Operator name is entered locally; no token value is rendered. |

The principal operational fallback failures are:

- `frontend/app/page.tsx:63–65`: health absent → **600 s context, 60 s horizon,
  22 dB-Hz threshold**, which can appear in the UI despite being unconfirmed.
- `frontend/components/ProposalCard.tsx:67–68`: threshold/horizon fallback.
- `frontend/components/SignalForecastChart.tsx:26`: 60-second horizon fallback.
- `frontend/components/LiveProvider.tsx:218`: hydration uses 22 when health is not
  loaded; `:60` also sets historical reconstructed missing fraction to 0 rather
  than obtaining a saved value.
- `frontend/app/page.tsx:410–411`: missing run counters become 0 made / 0 skipped.
- Wall clock is intentionally local `Date.now()` (`app/page.tsx:49–53`, `:238`),
  so the literal claim “every number comes from an API field” cannot be true.

**Additional record correctness concern — source evidence.**
`backend/app/main.py:213` supplies *current* `_health_settings()` as record.settings,
and `:222–223` supplies *current* drone/agent mode as record provenance. The actual
saved run.settings is separately parsed at `:196–201`. The UI labels current
settings “FROZEN GATE POLICY” (`frontend/app/record/page.tsx:548–551`). Historical
runs can consequently be shown with today's settings or fake/bridge provenance.
This is a source-derived defect; a deployed runtime reproduction was unavailable.

### D. Operator credential handling

**PASS — source inspection.**

- Password input: `frontend/app/system/page.tsx:117–124`.
- Submit requires both fields and clears the token input afterward: `:23–28`.
- Session-only persistence/load/removal: `frontend/lib/operator.ts:10–36`.
- Only application transmission of `operator.token` is
  `X-Operator-Token` in `frontend/components/ApprovalModal.tsx:85–93`.
  X-Operator-Name is a separate header; there is no token URL/body parameter.
- No frontend localStorage or token console logging was found. The application's
  public environment variable usage is NEXT_PUBLIC_API_URL (`lib/api.ts:1–3`).
- The untracked E2E helper reads the private root token and types it into the UI
  (`frontend/e2e/console.spec.ts:9–30`); it does not embed a credential literal.
  These tests were not run during this audit.

Configured credentials were absent from the scanned artifacts described in A.
Browser/session/network behavior and unavailable external logs remain **NOT
VERIFIABLE**; this PASS is not a claim that those sources were inspected.

### E. Backend endpoints and tests

**PASS — every CSV field in the committed payload.** Compared
`backend/app/backtest_results.json` rows to `m3_out/final.csv`, keyed by run_id.
There are eight rows and 21 CSV fields per row: **168 comparisons, zero
mismatches, zero missing/extra rows**. Strings compared exactly; numbers compared
as exact decimal values from their text representations, not a loose tolerance.

Checked fields:

```text
run_id, scenario, model, context_s, horizon_s, step_s, threshold, made, skipped,
first_alert, crossing, lead_s, false_alerts, episodes, episodes_true,
episodes_false, precision, coverage, mae_q50, mae_naive, latency_ms_median
```

JSON-only split/profile/frozen metadata are not CSV columns and are not covered
by that equality claim. Source `/backtest` returns this file
(`backend/app/main.py:67–71`, `:101–103`).

**FAIL — deployed endpoint availability.** Read-only HTTP probes returned:

```text
GET :8000/backtest                               HTTP 404
GET :8000/backtest/2.1.2/series?bucket_s=5          HTTP 404
GET :8000/backtest/3.3.1/series?bucket_s=5          HTTP 404
GET :8000/runs/run-20261202T172330-ad44/record     HTTP 404
GET :8000/runs                                  HTTP 500
GET :8000/health                                timeout (10 s, then 3 s)
GET :8000/runs/current                          HTTP 200, null
GET :3000/                                     connection refused
```

Deployed `/app/app/main.py` does **not** contain the M6 `/backtest` route. Its
SHA-256 starts `bd140b72`; working-tree `backend/app/main.py` starts `615522cd`.
This is evidence of stale deployed code, separate from database availability.

**PASS — source implementation present; runtime semantics NOT VERIFIABLE.**
The series endpoint aggregates recorded C/N0/satellites/no-observation counts,
clamps buckets to 1–300 seconds, rejects unknown scenarios, and sanitizes nonfinite
values (`main.py:106–129`). Record parses saved run settings, includes events and
proposals, and calculates count/median latency (`:191–225`). Health adds
operator_token_configured and optional langfuse_trace_url (`:74–98`) without
returning tokens. The historical-provenance concern in C still applies.

**NOT VERIFIABLE — backend test run.** The requested command installs pytest:

```text
docker compose run --rm --no-deps backend sh -c "pip install -q pytest && python -m pytest -q tests"
```

It was not run because this request forbids installs and writes outside this
report. The existing backend container reports pytest unavailable. Even a
no-install pytest run would create temporary SQLite/test files: existing
`backend/tests/test_flow.py` and `test_m6_endpoints.py` create temporary databases
at collection/import time. No claim is made that the M5 test pass covers M6.

Static AST inventory, **not collection or execution results**:

| File | Declared cases including parametrization |
|---|---:|
| test_core.py | 12 |
| test_drone_bridge.py | 13 |
| test_flow.py | 1 |
| test_m6_endpoints.py | 4 |
| Total | **30** |

M6's four tests check payload structure, mocked series/record behavior and health
additions (`backend/tests/test_m6_endpoints.py:18`). They do not compare all CSV
fields; the separate exact comparison above does.

### F. Frontend checks and nine-case coverage

| Check | Result | Count / evidence |
|---|---|---|
| npm run build | NOT VERIFIABLE | Not executed: writes .next/cache/type artifacts, conflicting with the explicit write limit. Existing BUILD_ID/standalone/routes artifacts are historical evidence, not a fresh pass. |
| npx tsc --noEmit | **FAIL**, equivalent read-only invocation | Ran `node frontend/node_modules/typescript/bin/tsc --noEmit --incremental false -p frontend/tsconfig.json`. Exit **1**, one diagnostic shown below. Incremental disabled to avoid tsconfig.tsbuildinfo writes. |
| npx playwright test | NOT VERIFIABLE | Not executed. `@playwright/test` is not installed or declared in package.json; test/config are untracked, :3000 is unreachable, and suite writes screenshots/downloads/replay/approval records. |

```text
frontend/playwright.config.ts(1,30): error TS2307:
Cannot find module '@playwright/test' or its corresponding type declarations.
```

An initial sandboxed Node attempt failed on parent-directory access; the
read-only compiler retry outside that sandbox produced the actual TS2307 above.
`frontend/tsconfig.json:33` includes all TS files, including the untracked
Playwright config; excluding e2e at `:41` does not exclude that config.
`frontend/package.json:19–26` has no Playwright dev dependency. This describes
the **current working tree**, not an unexecuted claim about a pristine HEAD build.

**Counts:** backend tests executed here **0**; Playwright tests executed here
**0**; Playwright cases declared **9**; explicit skip/fixme/only declarations
**0**. Actual pass/fail/skip execution counts are **not measured**. No
playwright-report, test-results or m6_out evidence exists. Serial mode
(`frontend/e2e/console.spec.ts:57`) can automatically skip later tests after an
earlier failure; absence of explicit skip statements does not establish nine
executed cases. The original M6 prompt was not available in the repository or
the attachment-text search, so exact correspondence to its wording is **NOT
VERIFIABLE**. The available nine numbered cases were inspected as follows.

| Case in available suite | Source | Coverage assessment (execution NOT VERIFIABLE for all) |
|---|---|---|
| 1. Four routes, navigation, console errors, Live | console.spec.ts:60–92 | **PASS — declared assertions:** route navigation, console/page errors and initial Live state. No runtime result. |
| 2. Replay/telemetry/forecast/modal/approve/outcome | :94–153 | **FAIL — incomplete assertions:** nonempty KPI/status is not an update-over-time check; `exec-ack`/`exec-observed` merely containing `ms` also accepts `— ms`. No explicit assertion that opening/waiting in the modal sends nothing. Esc/reopen/outcome assertions do exist. |
| 3. Reject/no dispatch | :155–174 | **FAIL — audit coverage:** checks current DOM text, not authoritative ClickHouse rows scoped to the rejected proposal ID. Does not prove no later dispatching event. |
| 4. Override LAND | :176–198 | **PASS — declared assertions:** mode_observed, LAND action and override event. Does not independently check child-parent lineage or dispatch count. |
| 5. Expiry or alert-cleared gate | :200–242 | **FAIL — incomplete coverage:** accepts *either* branch, so both TTL and 409 need not run. It never asserts an already-open modal's Confirm is disabled at TTL 0; no HTTP 410 message test. |
| 6. No operator | :244–262 | **PASS — limited assertion:** Approve disabled and sign-in link checked. No direct modal Confirm assertion, nor explicit Reject/Override disabled checks. |
| 7. Record/export | :264–291 | **PASS — partial declared coverage:** first/last stage labels, event table and nonempty exported arrays. Does not validate all five stages' contents or historical settings/provenance. |
| 8. Backtest cards/charts | :293–322 | **PASS — partial declared coverage:** selected held-out metric strings and SVG polylines. Does not compare every CSV field or chart coordinates; CSV parity was independently checked in E. |
| 9. Copilot | :324–336 | **FAIL — false-positive check:** container includes question plus loading ellipsis (`CopilotDrawer.tsx:151–165`). That pending text is 26 characters, already greater than 25 and not equal to just `…`, so this test can pass before any assistant answer. No /copilot request/response assertion. |

No case tests the 401 UI error meaning. Case 5 tests a 409 only conditionally;
no case forces a 410 response. Nine numbered titles are not nine verified
acceptance cases.

### G. Modal and Reject safety

| Requirement | Result | Evidence |
|---|---|---|
| Never auto-approves | **PASS — static** | Effects only focus Confirm and install Escape handler (`ApprovalModal.tsx:38–50`). Decision fetch exists only in handleConfirm (`:80–94`), called by button click (`:268`). No timer/effect submits it. Runtime not exercised. |
| Confirm disabled at TTL 0 | **PASS — static** | TTL from proposal.expires_wall minus clock (`:35–36`); button disabled and handler guarded (`:81`, `:267`). Clock updates every 250 ms (`app/page.tsx:52`). No E2E execution proof. |
| No operator cannot confirm | **PASS — static gating** | Card actions disabled when !operatorSignedIn (`ProposalCard.tsx:127`, `:387` etc.). Modal is not rendered without operator (`app/page.tsx:433`). Signed-out UI has no enabled Confirm; the modal itself relies on this parent guard. |
| 401/409/410 meanings displayed | **PASS — static** | `ApprovalModal.tsx:103–110`: missing/wrong token; refused by safety gate plus detail; stale evidence/time-to-live passed. No runtime response injection was performed. |
| Reject calls no command path | **PASS — static** | UI posts reject route (`ApprovalModal.tsx:86`); `backend/app/main.py:291–296` calls _decided(False) and returns the proposal, without execute/drone calls. |
| No dispatching event in ClickHouse for rejected proposal | **NOT VERIFIABLE** | Native SELECT attempt failed because the ClickHouse container was reported stopped; independent HTTP read-only SELECT subsequently failed with URLError. No rejection was created during this read-only audit. DOM assertion is not a substitute for this query. |

The attempted read-only audit query was:

```sql
SELECT run_id, proposal_id,
       countIf(event = 'rejected') AS rejected,
       countIf(event = 'dispatching') AS dispatching
FROM action_events
WHERE proposal_id != ''
GROUP BY run_id, proposal_id
HAVING rejected > 0
FORMAT JSON
```

Credentials were supplied privately, never printed. A successful zero-row result
would itself be insufficient to prove a rejection case; here no result was
obtained at all.

**Additional source-derived confirmation risk:** Mission Control stores only
modalAction and passes the *current latestProposal* into the open modal
(`app/page.tsx:48`, `:119`, `:421`, `:433–444`). Live updates reorder proposals
(`LiveProvider.tsx:483–491`). A new proposal while the dialog is open can retarget
the confirmation to a different proposal ID, or an old success message can remain
in the reused component. This is an inference from the code, not a reproduced
runtime failure; pin the proposal ID or close/reset the dialog on changes and
test that case before relying on the human confirmation UX.

### H. Layout and screenshot comparison

**NOT VERIFIABLE — requested screenshot comparison.** `m6_out/` does not exist.
`M6_UI_NOTES.md` does not exist either, so no difference can be verified as
justified there. The four reference images under frontend/design were opened
and visually inspected. Below are differences established between those
references and the implementation source, not a claim about rendered M6 pixels.

| Area | Reference PNG vs source-defined implementation | Justified in M6_UI_NOTES.md? |
|---|---|---|
| Mission simulator | Reference has large 3D terrain and onboard-camera inset. Source uses a top-down SVG trail plot, or an explicit fake/unavailable-state panel; no onboard-camera inset (`SimulatorViewport.tsx:134`, `:259`). | **NOT VERIFIABLE — file absent** |
| Mission layout/controls | Reference has a single compact context strip. Source adds a second replay-control row; uses a 3:2 desktop split with responsive KPI wrapping (`app/page.tsx:244`, `:337`, `:357`). This changes height and vertical alignment. | **NOT VERIFIABLE — file absent** |
| KPI/map content | Off-corridor distance and route progress/remaining-distance imagery are replaced by actual GPS separation and a labelled fictional schematic (`TacticalMapCard.tsx:48`, `:235`). No invented progress/distance numbers. | **NOT VERIFIABLE — file absent** |
| Proposal/modal | Real evidence/status/sign-in handling replaces reference placeholder rows/operator. Modal retains centered max-width 540 px but adds alert-episode status and error/success panels (`ApprovalModal.tsx:145`, `:217–244`). | **NOT VERIFIABLE — file absent** |
| Event log | Adds recorded-GPS timestamp column alongside UTC, altering table width/layout (`EventLogTable.tsx:162–175`). | **NOT VERIFIABLE — file absent** |
| Backtest | Reference has interference/clean-baseline example cards and forecast fans. Source uses actual 2.1.2/3.3.1 REVIEW rows, six metric tiles, recorded C/N0 plots without invented forecast bands, plus full table/methodology below (`app/backtest/page.tsx:390`, `:435–519`). | **NOT VERIFIABLE — file absent** |
| Assurance record | Keeps 2:1 timeline/provenance split but adds run selection, multiple proposal timelines and full event table; removes the reference's unsupported cryptographic-link claim (`app/record/page.tsx:388`, `:455`, `:488`, `:559`). | **NOT VERIFIABLE — file absent** |
| Shared header/System | Header adds Live/operator sign-in controls (`Shell.tsx:52–75`). System page implements credential/settings/connectivity cards; there is no System reference PNG among the supplied four. | **NOT VERIFIABLE — no System reference / notes** |

Several changes have a reasonable data-availability rationale visible in code,
particularly avoiding fabricated measurements. That is not equivalent to a
documented justification or a completed visual comparison. Font sizing, wrapping,
overflow, modal focus behavior and actual viewport fidelity remain unverified.

### I. Current state

- **PASS:** private comparison of root DRONE_MODE and deployed container
  DRONE_MODE both confirmed fake, without displaying the environment file.
  Deployed AGENT_MODE was confirmed stub.
- **PASS:** repeated GET `/runs/current` returned null: no current replay in
  the inspected backend process. No replay was started or stopped in this audit.
- **FAIL:** `docker compose ps -a` listed backend as **running (unhealthy)**,
  ClickHouse as running without a healthy indication, and **no frontend service**.
  Port 3000 refused connections. Optional copilot-profile services were not
  required for the default stack and were not started.
- A separate Docker inspect showed backend health failingStreak **86**, with
  recent health-check exit codes -1, and ClickHouse **exited/unhealthy**; native
  query failed “container is not running.” A later compose listing again showed
  ClickHouse running. Those observations demonstrate inconsistent availability,
  not a healthy stable stack. No start/stop/restart was performed by this audit.
- `/health` timed out and `/runs` returned 500. The available evidence does not
  establish the cause; no service or data repair was attempted.

## Must fix before demo

1. Make the actual M6 stack available and stable: deployed backend must contain
   the new routes, frontend must answer on 3000, ClickHouse must be reachable,
   and all default Compose services must report healthy. Preserve existing data;
   do not infer that a deployment or database reset was authorized by this audit.
2. Resolve the missing Playwright dependency/configuration and include the E2E
   files in the reproducible M6 delivery. The current tree fails TypeScript.
   Then obtain fresh successful build, backend-test and Playwright results in a
   separately authorized test window that permits generated/test writes.
3. Strengthen acceptance evidence: actual metric updates, valid numeric latency
   values, no approval before explicit Confirm, open-modal TTL-zero behavior,
   401/409/410 messages, assistant-only Copilot response, and an authoritative
   rejected-proposal ClickHouse no-dispatch check. Record all nine executed
   results and actual skip counts; do not treat serial-suite declarations as passes.
4. Resolve operational numeric fallbacks and hardcoded policy/count displays
   identified in C, or explicitly label unavailable/current/client configuration
   values. API failures must not silently look like confirmed settings or zero
   measurements. Display coordinates and axis ticks need a documented exception
   if the literal “every number” rule is retained.
5. Correct or explicitly label historical-record settings/provenance, which
   currently use present process configuration. Do not label current settings as
   the frozen policy for an arbitrary historical run.
6. Resolve/test the source-derived modal-retargeting risk: confirmation should
   stay attached to the proposal the operator opened, or require reopening after
   a proposal/run change.
7. Produce m6_out screenshots of the actual rendered states and M6_UI_NOTES.md
   with measured test counts, failures and explicit design-change justifications.
   Complete the visual comparison once those artifacts exist.

## Nice to have

- Explicitly scope the placeholder rule to UI source, or document the scheduler
  version exception. The lockfile matches must remain FAIL under the current
  instruction, but changing a valid dependency to remove a substring would not
  improve the UI.
- Make the E2E cases independent rather than serially dependent on one earlier
  approvedRunId; a single failure currently suppresses evidence for later cases.
- Add visible series-load errors instead of silently turning a failed chart
  request into an empty array (`app/backtest/page.tsx:308–309`).
- Make backend docs/LibreChat links derive from configured endpoints rather than
  hardcoded localhost ports (`app/system/page.tsx:234`, `:243`).
- Record accessibility checks for modal focus trapping/restoration and keyboard
  navigation. Escape/focus-on-open exists, but no focus trap is apparent in the
  modal source and no browser accessibility test was run.
