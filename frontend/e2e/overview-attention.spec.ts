import { test, expect } from "@playwright/test";
import { projectNedToPixel } from "../lib/projection";

const API = "http://localhost:8000";
const PNG_BYTES = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
  "base64"
);

const OVERVIEW_CAM = {
  position: [-50.0, 26.0, -48.0] as [number, number, number],
  orientation: [0.954, -0.0405, -0.2556, -0.1511] as [number, number, number, number],
  width: 960,
  height: 540,
  fov_deg: 72.0,
};

const OVERVIEW_META = {
  ts: 1733300000,
  width: 960,
  height: 540,
  fov_deg: 72.0,
  camera: {
    position: OVERVIEW_CAM.position,
    orientation: OVERVIEW_CAM.orientation,
  },
  points: {
    true: [10.0, 2.0, -17.4] as [number, number, number],
    reported: [22.0, 2.0, -17.4] as [number, number, number],
    ew_center: [40.0, 0.0, 2.5] as [number, number, number],
    ew_radius_m: 25.0,
    corridor_a: [0.0, 0.0, 2.2] as [number, number, number],
    corridor_b: [160.0, 0.0, 2.2] as [number, number, number],
  },
  separation_m: 12.0,
  relative_alt_m: 20.0,
  disturbance_active: true,
};

test("M8u overview default, SVG overlays (corridor/EW/true path/hollow reticle) align at expected pixels", async ({ page }) => {
  await page.route(`${API}/health`, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        clickhouse: true,
        agent_mode: "stub",
        drone_mode: "bridge",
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
      }),
    })
  );

  let stateCalls = 0;
  await page.route(`${API}/drone/state`, (route) => {
    stateCalls += 1;
    const x = Math.min(10, stateCalls * 2);
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        sitl_ok: true,
        mode: "LOITER",
        armed: true,
        relative_alt_m: 20.0,
        true_ned: [x, 2.0, -17.4],
        reported_ned: [x + 12.0, 2.0, -17.4],
        separation_m: 12.0,
        disturbance_active: true,
        scene: {
          corridor_a: [0.0, 0.0, 2.2],
          corridor_b: [160.0, 0.0, 2.2],
          ew_center: [40.0, 0.0, 2.5],
          ew_radius_m: 25.0,
        },
      }),
    });
  });

  const requestedCams: string[] = [];
  await page.route(`${API}/drone/camera/*/frame`, (route) => {
    requestedCams.push(route.request().url());
    route.fulfill({
      status: 200,
      contentType: "image/png",
      headers: {
        "X-Frame-Meta": JSON.stringify(OVERVIEW_META),
        "Access-Control-Expose-Headers": "X-Frame-Meta",
      },
      body: PNG_BYTES,
    });
  });
  await page.route(`${API}/drone/camera/front`, (route) =>
    route.fulfill({ status: 200, contentType: "image/png", body: PNG_BYTES })
  );

  await page.goto("/");

  // Overview is default
  await expect(page.getByTestId("btn-view-overview")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("btn-view-chase")).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByTestId("btn-view-track")).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByTestId("sim-chase-img")).toBeVisible();
  expect(requestedCams.some((u) => u.includes("/drone/camera/overview/frame"))).toBe(true);

  // Console-drawn overlays present
  await expect(page.getByTestId("overlay-corridor")).toBeVisible();
  await expect(page.getByTestId("overlay-ew-circle")).toBeVisible();
  await expect(page.getByTestId("overlay-connector")).toBeVisible();
  await expect(page.getByTestId("drone-reticle-label")).toHaveText("DRONE");

  // Hollow reticle ring (fill="none") at exact projected pixel
  const expectedTrue = projectNedToPixel(OVERVIEW_META.points.true, OVERVIEW_CAM)!;
  const transform = await page.getByTestId("dot-true").evaluate((el) => (el as HTMLElement).style.transform);
  const m = transform.match(/translate\(([-\d.]+)px,\s*([-\d.]+)px\)/);
  expect(m).not.toBeNull();
  expect(Math.abs(Number(m![1]) - expectedTrue.u)).toBeLessThan(1.0);
  expect(Math.abs(Number(m![2]) - expectedTrue.v)).toBeLessThan(1.0);
  const circleFill = await page.getByTestId("dot-true").locator("circle").first().getAttribute("fill");
  expect(circleFill).toBe("none");

  // Switch to Chase and back to Overview
  await page.getByTestId("btn-view-chase").click();
  await expect(page.getByTestId("btn-view-chase")).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => requestedCams.some((u) => u.includes("/drone/camera/chase/frame"))).toBe(true);
});

test("M8u decision attention: countdown, banner focus (no auto-approve), tab flash, chime toggle, expired fail-safe", async ({ page }) => {
  const nowS = Date.now() / 1000;
  let proposalState = "proposed";
  let expiresWall = nowS + 24;
  let approveCalled = false;

  await page.route(`${API}/proposals*`, (route) => {
    if (route.request().method() === "POST") {
      approveCalled = true;
      return route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
    }
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          id: "prop-m8u-attn",
          run_id: "run-m8u",
          vehicle_id: "Drone1",
          episode: 1,
          origin: "agent",
          parent_id: null,
          action: "ALT_HOLD",
          state: proposalState,
          created_wall: nowS - 6,
          ttl_s: 30,
          expires_wall: expiresWall,
          evidence: { trigger: "forecast", threshold_dbhz: 22.0 },
          rationale: "Predicted interference below floor.",
          suggested_type: "spoofing",
          type_confidence: 0.75,
          trace_id: null,
          decided_by: null,
          decided_wall: null,
          updated_wall: nowS - 6,
        },
      ]),
    });
  });

  await page.route(`${API}/runs/current`, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        run_id: "run-m8u",
        scenario_id: "2.1.2",
        speed: 1,
        status: "running",
        cutoff: "2025-09-17T08:20:30Z",
        replay_start: "2025-09-17T08:16:20Z",
        replay_end: "2025-09-17T08:25:00Z",
        window_start: "2025-09-17T08:20:51Z",
        drift_start: "2025-09-17T08:20:51Z",
        alert_active: true,
        episode: 1,
        capture_suspected: false,
        baseline_cn0: 37.5,
        baseline_sats: 22,
        latest_forecast: null,
        latest_obs: null,
      }),
    })
  );

  await page.goto("/");

  // Chime toggle defaults ON in header
  const chimeBtn = page.getByTestId("btn-chime-toggle");
  await expect(chimeBtn).toHaveAttribute("aria-pressed", "true");
  await chimeBtn.click();
  await expect(chimeBtn).toHaveAttribute("aria-pressed", "false");
  await chimeBtn.click();
  await expect(chimeBtn).toHaveAttribute("aria-pressed", "true");

  // Pending countdown + aria-live + viewport banner
  const countdown = page.getByTestId("proposal-decision-countdown");
  await expect(countdown).toBeVisible();
  await expect(countdown).toHaveAttribute("aria-live", "polite");
  await expect(countdown).toContainText(/Decision required · expires in \d+ s/);

  const banner = page.getByTestId("viewport-decision-banner");
  await expect(banner).toBeVisible();
  await expect(banner).toHaveAttribute("aria-live", "assertive");
  await expect(banner).toContainText(/DECISION REQUIRED: ALT_HOLD · \d+ s/);

  // Clicking Review proposal focuses the card and NEVER approves
  await page.getByTestId("btn-jump-proposal").click();
  await expect(page.getByTestId("agent-proposal-card")).toBeFocused();
  expect(approveCalled).toBe(false);

  // Browser tab title flashes "(!) Decision required"
  await expect.poll(() => page.title()).toBe("(!) Decision required");

  // Expired state shows fail-safe message
  proposalState = "expired";
  expiresWall = nowS - 2;
  await page.reload();
  const expired = page.getByTestId("proposal-expired-notice");
  await expect(expired).toBeVisible();
  await expect(expired).toHaveText("Expired - no command sent (fail-safe)");
  await expect(page.getByTestId("viewport-decision-banner")).toHaveCount(0);
});
