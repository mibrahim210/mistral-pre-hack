import fs from "node:fs";
import path from "node:path";
import { expect, test as base, Page, APIRequestContext, WebSocketRoute } from "@playwright/test";
import type { RunSummary, Proposal, ActionEvent } from "../lib/types";

const ROOT = path.resolve(__dirname, "..", "..");
const OUT = path.join(ROOT, "m6_out");
const API = "http://localhost:8000";
fs.mkdirSync(OUT, { recursive: true });

function operatorToken() {
  const line = fs.readFileSync(path.join(ROOT, ".env"), "utf8").split(/\r?\n/)
    .find((line) => /^\s*OPERATOR_TOKEN\s*=/.test(line));
  if (!line) throw new Error("Operator token is not configured");
  return line.slice(line.indexOf("=") + 1).trim().replace(/^["']|["']$/g, "");
}
// Retry only idempotent reads when Docker's keep-alive connection is reset.
// Mutating decision requests and HTTP failures are never retried.
function read(request: APIRequestContext, url: string) {
  return request.get(url, { maxRetries: 2 });
}
function headers() {
  return { "X-Operator-Token": operatorToken(), "X-Operator-Name": "m6-verifier" };
}
async function stop(request: APIRequestContext) {
  const r = await (await read(request, `${API}/runs/current`)).json();
  if (r?.status === "running") expect((await request.post(`${API}/runs/${r.run_id}/stop`)).ok()).toBe(true);
}
// Every test owns a fresh real replay. Cleanup runs even when an assertion fails.
const test = base.extend<{ replay: RunSummary }>({
  replay: async ({ request }, use) => {
    const health = await (await read(request, `${API}/health`)).json();
    expect(health.agent_mode).toBe("stub");
    expect(health.drone_mode).toBe("fake");
    await stop(request);
    const response = await request.post(`${API}/runs`, {
      data: { scenario_id: "2.1.1", speed: 10, start: "2025-09-17T07:14:20Z" },
    });
    expect(response.ok()).toBe(true);
    const run = await response.json();
    try { await use(run); } finally { await stop(request); }
  },
});
test.beforeEach(async ({ replay }) => { expect(replay.run_id).toMatch(/^run-/); });

async function signIn(page: Page, token = operatorToken()) {
  // No trace recording: the credential lives only in sessionStorage and decision headers.
  await page.goto("/system");
  await page.evaluate(({ token }) => {
    sessionStorage.setItem("forewarn_operator_name", "m6-verifier");
    sessionStorage.setItem("forewarn_operator_token", token);
  }, { token });
  await page.reload();
  await expect(page.getByTestId("header-operator")).toContainText("m6-verifier");
  await page.getByRole("link", { name: "Mission Control", exact: true }).click();
  await expect(page.getByTestId("ws-status")).toHaveText("Live");
}
async function pending(page: Page) {
  await expect(page.getByTestId("btn-approve")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("proposal-status-badge")).toContainText("Pending approval");
  const id = (await page.getByTestId("agent-proposal-card").locator("span").allTextContents())
    .map((s) => s.trim()).find((s) => /^prop-/.test(s));
  expect(id).toBeTruthy();
  return id!;
}
async function open(page: Page, button = "btn-approve") {
  await page.getByTestId(button).click();
  await expect(page.getByTestId("approval-modal")).toBeVisible();
  return (await page.getByTestId("modal-proposal-id").textContent())!.trim();
}
async function events(request: APIRequestContext, run: string): Promise<ActionEvent[]> {
  const res = await read(request, `${API}/runs/${run}/events`);
  expect(res.ok()).toBe(true);
  return res.json();
}
async function proposals(request: APIRequestContext, run: string): Promise<Proposal[]> {
  return (await read(request, `${API}/proposals?run_id=${run}`)).json();
}
function count(rows: ActionEvent[], pid: string, event: string) {
  return rows.filter((e) => e.proposal_id === pid && e.event === event).length;
}
async function capture(page: Page, name: string) {
  await page.screenshot({ path: path.join(OUT, name), fullPage: name !== "approval_modal.png" });
}
async function activeProposal(request: APIRequestContext, replay: RunSummary) {
  await expect.poll(async () => (await proposals(request, replay.run_id)).some((p) => p.state === "proposed"),
    { timeout: 60_000 }).toBe(true);
  return (await proposals(request, replay.run_id)).find((p) => p.state === "proposed")!;
}

test("routes render without console errors; settled System tab and idle capture", async ({ page, request }) => {
  await stop(request);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto("/");
  await expect(page.getByTestId("ws-status")).toHaveText("Live");
  await expect(page.getByTestId("run-status")).not.toContainText("running");
  await capture(page, "mission_control_idle.png");
  for (const [label, url] of [["Backtest", "/backtest"], ["Assurance Record", "/record"], ["System", "/system"]]) {
    const tab = page.getByRole("link", { name: label, exact: true });
    await tab.click();
    await expect(page).toHaveURL(new RegExp(`${url}$`));
    await expect(tab).toHaveAttribute("aria-current", "page");
  }
  await expect(page.getByRole("heading", { name: "System", exact: true })).toBeVisible();
  await capture(page, "system.png");
  expect(errors).toEqual([]);
});

test("UI start updates telemetry and forecasts, locks Start, enables Stop; fake GPS is unmeasured", async ({ page, request }) => {
  await stop(request);
  await page.goto("/");
  await expect(page.getByTestId("btn-start-replay")).toBeEnabled();
  await page.getByTestId("scenario-select").selectOption("2.1.1");
  await page.getByTestId("speed-select").selectOption("10");
  await page.getByTestId("jump-checkbox").check();
  await page.getByTestId("btn-start-replay").click();
  await expect(page.getByTestId("run-status")).toHaveText("running");
  await expect(page.getByTestId("btn-start-replay")).toBeDisabled();
  await expect(page.getByTestId("btn-stop-replay")).toBeEnabled();
  await expect(page.getByTestId("kpi-cn0")).toHaveText(/\d+\.\d+|no obs/);
  await expect(page.getByTestId("forecast-status")).not.toHaveText("waiting for first forecast", { timeout: 45_000 });
  await expect(page.getByTestId("kpi-gps-error")).toHaveText("\u2014");
  await expect(page.getByTestId("tactical-map")).toContainText("GPS error: \u2014");
  await expect(page.getByTestId("tactical-map")).toContainText("Fake mode");
  await capture(page, "mission_control_live.png");
  await page.getByTestId("btn-stop-replay").click();
  await expect(page.getByTestId("run-status")).toHaveText("stopped");
  await expect(page.getByTestId("btn-start-replay")).toBeEnabled();
});

test("approval waits for Confirm; focus trapped/restored; numeric latencies and exact dispatch", async ({ page, request, replay }) => {
  await signIn(page);
  await pending(page);
  await capture(page, "mission_control_pending.png");
  const id = await open(page);
  const confirm = page.getByTestId("btn-modal-confirm");
  await expect(confirm).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Close confirmation dialog" })).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(confirm).toBeFocused();
  await page.waitForTimeout(3000);
  expect(count(await events(request, replay.run_id), id, "approved")).toBe(0);
  expect((await read(request, `${API}/proposals/${id}`).then((r) => r.json())).state).toBe("proposed");
  await capture(page, "approval_modal.png");
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("approval-modal")).toBeHidden();
  await expect(page.getByTestId("btn-approve")).toBeFocused();
  expect(await open(page)).toBe(id);
  await expect(page.getByTestId("modal-error")).toBeHidden();
  await confirm.click();
  await expect(page.getByTestId("modal-success")).toBeVisible();
  await page.getByTestId("btn-modal-cancel").click();
  await expect(page.getByTestId("proposal-status-badge")).toHaveText("Mode observed");
  await expect(page.getByTestId("exec-ack")).toHaveText(/^\d+(\.\d+)? ms$/);
  await expect(page.getByTestId("exec-observed")).toHaveText(/^\d+(\.\d+)? ms$/);
  await expect.poll(async () => count(await events(request, replay.run_id), id, "dispatching")).toBe(1);
  await capture(page, "mission_control.png");
});

test("reject records that proposal ID without dispatching", async ({ page, request, replay }) => {
  await signIn(page);
  await pending(page);
  const id = await open(page, "btn-reject");
  await page.getByTestId("btn-modal-confirm").click();
  await expect(page.getByTestId("modal-success")).toBeVisible();
  expect(count(await events(request, replay.run_id), id, "rejected")).toBe(1);
  expect(count(await events(request, replay.run_id), id, "dispatching")).toBe(0);
});

test("LAND override links child to original and dispatches child exactly once", async ({ page, request, replay }) => {
  await signIn(page);
  await pending(page);
  const parent = await open(page, "btn-override-land");
  await page.getByTestId("btn-modal-confirm").click();
  await expect(page.getByTestId("modal-success")).toBeVisible();
  const children = (await proposals(request, replay.run_id)).filter((p) => p.parent_id === parent);
  expect(children).toHaveLength(1);
  expect(children[0].origin).toBe("operator_override");
  expect(children[0].action).toBe("LAND");
  const rows = await events(request, replay.run_id);
  expect(count(rows, children[0].id, "dispatching")).toBe(1);
  expect(count(rows, parent, "dispatching")).toBe(0);
});

test("open modal disables Confirm at TTL zero and API returns 410", async ({ page, request, replay }) => {
  await signIn(page);
  await pending(page);
  const id = await open(page);
  await expect(page.getByTestId("approval-modal")).toContainText("00:00", { timeout: 40_000 });
  await expect(page.getByTestId("btn-modal-confirm")).toBeDisabled();
  await expect(page.getByTestId("modal-unavailable")).toContainText("no longer proposed");
  const response = await request.post(`${API}/proposals/${id}/approve`, { headers: headers() });
  expect(response.status()).toBe(410);
  expect((await response.json()).detail).toContain("time-to-live");
  expect(count(await events(request, replay.run_id), id, "dispatching")).toBe(0);
  fs.writeFileSync(path.join(OUT, "expiry_outcome.json"), JSON.stringify({ outcome: "expired_api_410", proposal_id: id }));
});

test("wrong operator token shows 401; reopening resets error state", async ({ page }) => {
  await signIn(page, "deliberately-wrong-m6-token");
  await pending(page);
  await open(page);
  const response = page.waitForResponse((r) => r.url().endsWith("/approve") && r.request().method() === "POST");
  await page.getByTestId("btn-modal-confirm").click();
  expect((await response).status()).toBe(401);
  await expect(page.getByTestId("modal-error")).toHaveText("operator token missing or wrong");
  await page.getByTestId("btn-modal-cancel").click();
  await open(page);
  await expect(page.getByTestId("modal-error")).toBeHidden();
});

test("409 safety-gate refusal is shown", async ({ page, request, replay }) => {
  await signIn(page);
  await pending(page);
  const id = await open(page);
  await page.route(`${API}/proposals/${id}/approve`, (route) => route.fulfill({
    status: 409, contentType: "application/json", body: JSON.stringify({ detail: "alert cleared (injected 409)" }),
  }));
  await page.getByTestId("btn-modal-confirm").click();
  await expect(page.getByTestId("modal-error")).toHaveText("refused by the safety gate: alert cleared (injected 409)");
  expect(count(await events(request, replay.run_id), id, "approved")).toBe(0);
});

test("new incoming proposal never retargets an open confirmation", async ({ page, request, replay }) => {
  let socket: WebSocketRoute | undefined;
  await page.routeWebSocket("**/ws", (ws) => { socket = ws; ws.connectToServer(); });
  await signIn(page);
  await pending(page);
  const id = await open(page);
  const original = await (await read(request, `${API}/proposals/${id}`)).json();
  const newer = { ...original, id: `prop-retarget-${Date.now()}`, created_wall: original.created_wall + 1 };
  socket!.send(JSON.stringify({ type: "proposal", data: newer }));
  await expect(page.getByTestId("agent-proposal-card")).toContainText(newer.id);
  await expect(page.getByTestId("modal-proposal-id")).toHaveText(id);
  const requested: string[] = [];
  page.on("request", (r) => { if (r.method() === "POST" && r.url().endsWith("/approve")) requested.push(r.url()); });
  await page.getByTestId("btn-modal-confirm").click();
  await expect(page.getByTestId("modal-success")).toBeVisible();
  expect(requested).toEqual([`${API}/proposals/${id}/approve`]);
  const rows = await events(request, replay.run_id);
  expect(count(rows, id, "approved")).toBe(1);
  expect(count(rows, newer.id, "approved")).toBe(0);
  expect(count(rows, newer.id, "dispatching")).toBe(0);
});

test("proposal decided elsewhere disables an already open modal", async ({ page, request, replay }) => {
  await signIn(page);
  await pending(page);
  const id = await open(page);
  expect((await request.post(`${API}/proposals/${id}/reject`, { headers: headers() })).ok()).toBe(true);
  await expect(page.getByTestId("modal-unavailable")).toContainText("no longer proposed (rejected)");
  await expect(page.getByTestId("btn-modal-confirm")).toBeDisabled();
  expect(count(await events(request, replay.run_id), id, "dispatching")).toBe(0);
});

test("signed-out operator cannot decide", async ({ page }) => {
  await page.goto("/");
  await pending(page);
  await expect(page.getByTestId("btn-approve")).toBeDisabled();
  await expect(page.getByTestId("signin-link-in-proposal")).toHaveAttribute("href", "/system");
});

test("health outage shows settings unavailable and disables approval", async ({ page }) => {
  await page.route(`${API}/health`, (route) => route.abort());
  await signIn(page);
  await pending(page);
  await expect(page.getByTestId("settings-unavailable")).toHaveText("settings unavailable");
  await expect(page.getByTestId("btn-approve")).toBeDisabled();
});

test("absent forecast counters and missing fraction remain unknown", async ({ page, replay }) => {
  let socket: WebSocketRoute | undefined;
  // Keep REST hydration consistent with the missing-counter WebSocket fixture.
  // Otherwise its valid real counters can overwrite the injected unknown values.
  const unknownCounters = { ...replay, forecasts_made: undefined, forecasts_skipped: undefined };
  await page.route(`${API}/runs/current`, (route) => route.fulfill({ json: unknownCounters }));
  const hydratedForecast = page.waitForResponse((response) =>
    response.url().includes(`/runs/${replay.run_id}/forecasts?`));
  await page.routeWebSocket("**/ws", (ws) => {
    socket = ws;
    const server = ws.connectToServer();
    server.onMessage((message) => {
      const msg = JSON.parse(String(message));
      if (msg.type !== "run" && msg.type !== "forecast") ws.send(message);
    });
  });
  await page.goto("/");
  await expect(page.getByTestId("ws-status")).toHaveText("Live");
  await (await hydratedForecast).finished();
  await page.evaluate(() => new Promise<void>((resolve) => requestAnimationFrame(() => resolve())));
  socket!.send(JSON.stringify({ type: "run", data: unknownCounters }));
  await expect(page.getByTestId("forecast-chart-card")).toContainText("Forecasts: \u2014 made \u00b7 \u2014 skipped");
  socket!.send(JSON.stringify({ type: "forecast", data: { run_id: replay.run_id, cutoff: replay.replay_start, skipped: true } }));
  await expect(page.getByTestId("forecast-status")).toHaveText("forecast skipped: missing fraction unavailable");
  await expect(page.getByTestId("forecast-chart-card")).not.toContainText("0% missing");
});

test("record uses this test's run, complete timeline, recorded config and JSON export", async ({ page, request, replay }) => {
  const proposal = await activeProposal(request, replay);
  const response = await request.post(`${API}/proposals/${proposal.id}/approve`, { headers: headers() });
  expect(response.ok()).toBe(true);
  await page.goto(`/record?run=${replay.run_id}`);
  await expect(page.getByTestId("chain-status-badge")).toContainText("Chain complete");
  await expect(page.getByTestId("record-timelines")).toContainText("1. Forecast / alert");
  await expect(page.getByTestId("record-timelines")).toContainText("5. Observed outcome");
  await expect(page.getByText("Policy recorded for this run", { exact: true })).toBeVisible();
  await expect(page.getByText(/drone_mode=fake/)).toContainText("agent_mode=stub");
  const record = await (await read(request, `${API}/runs/${replay.run_id}/record`)).json();
  expect(record.events.filter((e: ActionEvent) => e.event === "run_config")).toHaveLength(1);
  expect(record.settings).toEqual(record.run_config.settings);
  await capture(page, "record.png");
  const downloading = page.waitForEvent("download");
  await page.getByTestId("btn-export-record").click();
  const download = await downloading;
  expect(download.suggestedFilename()).toBe(`forewarn-record-${replay.run_id}.json`);
  const parsed = JSON.parse(fs.readFileSync((await download.path())!, "utf8"));
  expect(parsed.run.run_id).toBe(replay.run_id);
  expect(parsed.events.length).toBeGreaterThan(0);
  expect(parsed.proposals.some((p: Proposal) => p.id === proposal.id)).toBe(true);
  expect(parsed.settings).toEqual(record.run_config.settings);
});

test("backtest held-out cards match final.csv and chart data, with qualified methodology", async ({ page, request }) => {
  await page.goto("/backtest");
  await expect(page.getByText(/no tuning after the held-out run; the loss-of-signal rule was added afterwards and is not in these numbers/)).toBeVisible();
  const csv = fs.readFileSync(path.join(ROOT, "m3_out", "final.csv"), "utf8").trim().split(/\r?\n/);
  const columns = csv[0].split(",");
  const rows = csv.slice(1).map((line) => Object.fromEntries(line.split(",").map((v, i) => [columns[i], v])));
  const backtest = await (await read(request, `${API}/backtest`)).json();
  const heldOut = backtest.rows.filter((r: { split: string; profile: string }) => r.split === "holdout" && r.profile === "REVIEW");
  expect(heldOut.length).toBeGreaterThan(0);
  for (const expected of heldOut) {
    const sid = expected.scenario;
    const card = page.getByTestId(`holdout-card-${sid}`);
    const row = rows.find((r) => r.run_id === expected.run_id)!;
    expect(row).toBeTruthy();
    await expect(card).toContainText(`${Number(row.lead_s).toFixed(1)} s`);
    await expect(card).toContainText(`${row.episodes_true}/${row.episodes} (${(Number(row.precision) * 100).toFixed(1)}%)`);
    await expect(card).toContainText(`${(Number(row.coverage) * 100).toFixed(1)}%`);
    await expect(card).toContainText(`${Number(row.mae_q50).toFixed(2)} dB`);
    await expect(card).toContainText(`${Number(row.mae_naive).toFixed(2)} dB`);
    await expect(card.locator("svg polyline").first()).toBeVisible();
  }
  await capture(page, "backtest.png");
});

test("failed backtest series request displays an error", async ({ page }) => {
  await page.route("**/backtest/2.1.2/series?*", (route) => route.fulfill({
    status: 503, contentType: "application/json", body: JSON.stringify({ detail: "series unavailable" }),
  }));
  await page.goto("/backtest");
  await expect(page.getByRole("alert").filter({ hasText: "Series 2.1.2: series unavailable" })).toBeVisible();
});

test("copilot assistant bubble gets response text after POST completes", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("copilot-toggle").click();
  const responded = page.waitForResponse((r) => r.url() === `${API}/copilot` && r.request().method() === "POST");
  await page.getByRole("button", { name: "Why ALT_HOLD and not RTL?" }).click();
  const response = await responded;
  expect(response.ok()).toBe(true);
  await response.finished();
  await expect(page.getByTestId("copilot-assistant").last()).toHaveText(/\S.{10,}/);
  await expect(page.getByTestId("copilot-assistant").last()).not.toHaveText("Why ALT_HOLD and not RTL?");
});
