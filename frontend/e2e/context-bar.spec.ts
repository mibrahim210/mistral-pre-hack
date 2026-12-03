import { expect, test } from "@playwright/test";

const API = "http://localhost:8000";

const MOCK_HEALTH = {
  ok: true,
  clickhouse: true,
  agent_mode: "stub",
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

const MOCK_SCENARIOS = [
  {
    scenario_id: "2.1.1",
    attack_type: "jamming",
    split: "tune",
    data_start: "2025-09-17T07:03:00Z",
    data_end: "2025-09-17T07:35:00Z",
    window_start: "2025-09-17T07:15:00Z",
    window_end: "2025-09-17T07:25:00Z",
    drift_start: "2025-09-17T07:15:35Z",
  },
  {
    scenario_id: "2.1.2",
    attack_type: "jamming",
    split: "holdout",
    data_start: "2025-09-17T08:16:20Z",
    data_end: "2025-09-17T08:30:00Z",
    window_start: "2025-09-17T08:20:18Z",
    window_end: "2025-09-17T08:25:00Z",
    drift_start: "2025-09-17T08:20:51Z",
  },
];

const ACTIVE_RUN_212 = {
  run_id: "run-20261203T230000-test",
  scenario_id: "2.1.2",
  status: "running",
  speed: 1,
  cutoff: "2025-09-17T08:17:00Z",
  window_start: "2025-09-17T08:20:18Z",
  drift_start: "2025-09-17T08:20:51Z",
  baseline_cn0: 37.5,
  baseline_sats: 22,
  alert_active: false,
  latest_obs: null,
};

test("context bar reflects running run scenario, speed, and drift_start (disabled while running)", async ({
  page,
}) => {
  await page.route(`${API}/health`, (r) => r.fulfill({ json: MOCK_HEALTH }));
  await page.route(`${API}/scenarios`, (r) => r.fulfill({ json: MOCK_SCENARIOS }));
  await page.route(`${API}/runs/current`, (r) => r.fulfill({ json: ACTIVE_RUN_212 }));
  await page.route(`${API}/runs/${ACTIVE_RUN_212.run_id}/telemetry*`, (r) =>
    r.fulfill({ json: [] })
  );
  await page.route(`${API}/runs/${ACTIVE_RUN_212.run_id}/proposals`, (r) =>
    r.fulfill({ json: [] })
  );
  await page.route(`${API}/runs/${ACTIVE_RUN_212.run_id}/events`, (r) =>
    r.fulfill({ json: [] })
  );
  await page.route(`${API}/drone/state`, (r) =>
    r.fulfill({ json: { mode: "LOITER", armed: true, simulated: true } })
  );
  await page.routeWebSocket("**/ws", (ws) => {
    ws.send(JSON.stringify({ type: "run", data: ACTIVE_RUN_212 }));
  });

  await page.goto("/");

  // Even though default selectedScenario is 2.1.1 and default speed is 2,
  // the controls must reflect the active 2.1.2 run at 1x and be disabled.
  const scSelect = page.getByTestId("scenario-select");
  const spSelect = page.getByTestId("speed-select");
  await expect(scSelect).toHaveValue("2.1.2");
  await expect(scSelect).toBeDisabled();
  await expect(spSelect).toHaveValue("1");
  await expect(spSelect).toBeDisabled();

  // Drift chip must show 2.1.2's drift_start (08:20:51 GPS), never 2.1.1's 07:15:35
  await expect(page.getByTestId("drift-start-chip")).toContainText("08:20:51 GPS");
});

test("checkbox label and start=data_start payload match when idle", async ({ page }) => {
  let postedBody: Record<string, unknown> | null = null;
  await page.route(`${API}/health`, (r) => r.fulfill({ json: MOCK_HEALTH }));
  await page.route(`${API}/scenarios`, (r) => r.fulfill({ json: MOCK_SCENARIOS }));
  await page.route(`${API}/runs/current`, (r) => r.fulfill({ json: null }));
  await page.route(`${API}/drone/state`, (r) =>
    r.fulfill({ json: { mode: "LOITER", armed: true, simulated: true } })
  );
  await page.route(`${API}/runs`, async (route) => {
    if (route.request().method() === "POST") {
      postedBody = route.request().postDataJSON();
      await route.fulfill({ json: ACTIVE_RUN_212 });
    } else {
      await route.continue();
    }
  });
  await page.routeWebSocket("**/ws", (ws) => {
    ws.send(JSON.stringify({ type: "run", data: null }));
  });

  await page.goto("/");

  await expect(
    page.getByText("Start from data start (full forecast context)")
  ).toBeVisible();
  await expect(page.getByTestId("jump-checkbox")).toBeChecked();

  await page.getByTestId("scenario-select").selectOption("2.1.2");
  await expect(page.getByTestId("drift-start-chip")).toContainText("08:20:51 GPS");
  await page.getByTestId("speed-select").selectOption("1");
  await page.getByTestId("btn-start-replay").click();

  await expect.poll(() => postedBody).not.toBeNull();
  expect(postedBody).toMatchObject({
    scenario_id: "2.1.2",
    speed: 1,
    start: "2025-09-17T08:16:20.000Z",
  });
});
