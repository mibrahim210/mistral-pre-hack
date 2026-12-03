import { expect, test, WebSocketRoute } from "@playwright/test";

const API = "http://localhost:8000";

const MOCK_HEALTH = {
  ok: true,
  clickhouse: true,
  agent_mode: "mistral",
  drone_mode: "fake",
  langfuse: false,
  langfuse_trace_url: null,
  operator_token_configured: true,
  allowed_actions: ["ALT_HOLD", "LAND"],
  settings: {
    context_s: 600,
    horizon_s: 60,
    step_s: 5,
    threshold_dbhz: 22.0,
    ttl_s: 30,
    model: "mistralai/Timestral-123M",
    forecast_consecutive: 2,
    signal_loss_s: 10,
    clear_sats_fraction: 0.8,
    capture_cn0_margin_db: 5.0,
    capture_max_sats: 5,
    capture_min_s: 20,
  },
};

const MOCK_RUN = {
  run_id: "run-mock-drafting-1",
  scenario_id: "2.1.1",
  speed: 2,
  status: "running",
  cutoff: "2025-09-17T07:15:30Z",
  replay_start: "2025-09-17T07:14:20Z",
  replay_end: "2025-09-17T07:44:48Z",
  window_start: "2025-09-17T07:00:18Z",
  alert_active: false,
  episode: 0,
  capture_suspected: false,
  baseline_cn0: 36.2,
  baseline_sats: 22,
  forecasts_made: 3,
  forecasts_skipped: 0,
  latest_forecast: null,
  latest_obs: null,
};

async function setupMockConsole(page: import("@playwright/test").Page) {
  let socket: WebSocketRoute | undefined;
  await page.route(`${API}/health`, (route) => route.fulfill({ json: MOCK_HEALTH }));
  await page.route(`${API}/scenarios`, (route) => route.fulfill({ json: [] }));
  await page.route(`${API}/runs/current`, (route) => route.fulfill({ json: MOCK_RUN }));
  await page.route(`${API}/runs/${MOCK_RUN.run_id}/telemetry*`, (route) => route.fulfill({ json: [] }));
  await page.route(`${API}/runs/${MOCK_RUN.run_id}/forecasts*`, (route) => route.fulfill({ json: [] }));
  await page.route(`${API}/runs/${MOCK_RUN.run_id}/events`, (route) => route.fulfill({ json: [] }));
  await page.route(`${API}/proposals*`, (route) => route.fulfill({ json: [] }));
  await page.route(`${API}/drone/state`, (route) =>
    route.fulfill({ json: { mode: "AUTO", armed: true, relative_alt_m: 35, simulated: true } })
  );
  await page.routeWebSocket("**/ws", (ws) => {
    socket = ws;
    ws.send(JSON.stringify({ type: "run", data: MOCK_RUN }));
  });

  await page.goto("/");
  await expect(page.getByTestId("ws-status")).toHaveText("Live");
  return () => socket!;
}

test("delayed proposal shows drafting banner with live seconds and disappears when proposal arrives", async ({ page }) => {
  const getSocket = await setupMockConsole(page);

  getSocket().send(
    JSON.stringify({
      type: "alert",
      data: {
        run_id: MOCK_RUN.run_id,
        kind: "alert_raised",
        episode: 1,
        ts: "2025-09-17T07:15:30Z",
        reason: "forecast",
      },
    })
  );

  const banner = page.getByTestId("proposal-drafting");
  await expect(banner).toBeVisible();
  await expect(banner).toContainText("Alert raised at 07:15:30 GPS · agent drafting proposal…");

  const secEl = page.getByTestId("proposal-drafting-seconds");
  await expect(secEl).toHaveText(/^\d+\.\d s$/);
  const t1 = parseFloat((await secEl.textContent())!.replace(" s", ""));

  await page.waitForTimeout(1100);
  const t2 = parseFloat((await secEl.textContent())!.replace(" s", ""));
  expect(t2).toBeGreaterThan(t1 + 0.5);

  const nowS = Date.now() / 1000;
  getSocket().send(
    JSON.stringify({
      type: "proposal",
      data: {
        id: "prop-delayed-mock-1",
        run_id: MOCK_RUN.run_id,
        vehicle_id: "drone1",
        episode: 1,
        origin: "agent",
        parent_id: null,
        action: "ALT_HOLD",
        state: "proposed",
        created_wall: nowS,
        ttl_s: 30,
        expires_wall: nowS + 30,
        evidence: {
          run_id: MOCK_RUN.run_id,
          scenario_id: "2.1.1",
          episode: 1,
          trigger: "forecast",
          evidence_cutoff: "2025-09-17T07:15:30Z",
          threshold_dbhz: 22.0,
        },
        rationale: "Mock delayed proposal after reasoning wait.",
        suggested_type: "jamming",
        type_confidence: 0.75,
        trace_id: "trace-mock-1",
        decided_by: null,
        decided_wall: null,
        updated_wall: nowS,
      },
    })
  );

  await expect(banner).toBeHidden();
  await expect(page.getByTestId("proposal-action")).toHaveText("ALT_HOLD");
});

test("alert cleared before proposal and agent error states render clearly", async ({ page }) => {
  const getSocket = await setupMockConsole(page);

  getSocket().send(
    JSON.stringify({
      type: "alert",
      data: {
        run_id: MOCK_RUN.run_id,
        kind: "alert_raised",
        episode: 1,
        ts: "2025-09-17T07:15:30Z",
        reason: "forecast",
      },
    })
  );
  await expect(page.getByTestId("proposal-drafting")).toBeVisible();

  getSocket().send(
    JSON.stringify({
      type: "alert",
      data: {
        run_id: MOCK_RUN.run_id,
        kind: "alert_cleared",
        episode: 1,
        ts: "2025-09-17T07:15:35Z",
      },
    })
  );
  await expect(page.getByTestId("proposal-drafting")).toBeHidden();
  await expect(page.getByTestId("proposal-alert-cleared")).toContainText("alert cleared before a proposal");

  getSocket().send(
    JSON.stringify({
      type: "alert",
      data: {
        run_id: MOCK_RUN.run_id,
        kind: "alert_raised",
        episode: 2,
        ts: "2025-09-17T07:16:00Z",
        reason: "forecast",
      },
    })
  );
  await expect(page.getByTestId("proposal-drafting")).toBeVisible();

  getSocket().send(
    JSON.stringify({
      type: "agent",
      data: {
        run_id: MOCK_RUN.run_id,
        error: "invalid agent output: timeout",
        trace_id: "trace-err-2",
      },
    })
  );
  await expect(page.getByTestId("proposal-drafting")).toBeHidden();
  await expect(page.getByTestId("proposal-agent-error")).toContainText("invalid agent output: timeout");
});
