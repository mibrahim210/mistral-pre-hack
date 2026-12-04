import { test, expect } from "@playwright/test";
import { interpolateNedLinear } from "../lib/projection";

const API = "http://localhost:8000";
const PNG_BYTES = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
  "base64"
);

const OVERVIEW_META = {
  ts: 1733300000,
  width: 960,
  height: 540,
  fov_deg: 72.0,
  camera: {
    position: [-50.0, 26.0, -48.0] as [number, number, number],
    orientation: [0.954, -0.0405, -0.2556, -0.1511] as [number, number, number, number],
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
  heading_deg: 45.0,
  disturbance_active: true,
};

async function setupRoutes(page: import("@playwright/test").Page, disturbanceActive: boolean) {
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
        mode: disturbanceActive ? "ALT_HOLD" : "LOITER",
        armed: true,
        relative_alt_m: 20.0,
        heading_deg: 45.0,
        true_ned: [x, 2.0, -17.4],
        reported_ned: [x + (disturbanceActive ? 12.0 : 0.0), 2.0, -17.4],
        separation_m: disturbanceActive ? 12.0 : 0.1,
        disturbance_active: disturbanceActive,
        scene: {
          corridor_a: [0.0, 0.0, 2.2],
          corridor_b: [160.0, 0.0, 2.2],
          ew_center: [40.0, 0.0, 2.5],
          ew_radius_m: 25.0,
        },
      }),
    });
  });

  await page.route(`${API}/drone/camera/*/frame`, (route) =>
    route.fulfill({
      status: 200,
      contentType: "image/png",
      headers: {
        "X-Frame-Meta": JSON.stringify({ ...OVERVIEW_META, disturbance_active: disturbanceActive }),
        "Access-Control-Expose-Headers": "X-Frame-Meta",
      },
      body: PNG_BYTES,
    })
  );
  await page.route(`${API}/drone/camera/front`, (route) =>
    route.fulfill({ status: 200, contentType: "image/png", body: PNG_BYTES })
  );
}

test("M8v Part 1-3: EW magenta vs red true-path, onboard HUD fields, crossfade, heading arrow, and drift status", async ({ page }) => {
  await setupRoutes(page, true);
  await page.goto("/");

  // Part 1: EW stroke differs from true-path stroke (magenta vs red) + white halo + 2D tactical map magenta
  const ewStroke = await page.getByTestId("overlay-ew-stroke").getAttribute("stroke");
  const trueStroke = await page.getByTestId("overlay-true-path").getAttribute("stroke");
  expect(ewStroke).toBeTruthy();
  expect(trueStroke).toBeTruthy();
  expect(ewStroke).not.toBe(trueStroke);
  expect(ewStroke?.toUpperCase()).toBe("#D946EF");
  expect(trueStroke?.toUpperCase()).toBe("#D92D20");
  await expect(page.getByTestId("overlay-ew-halo")).toHaveAttribute("stroke", "#FFFFFF");
  await expect(page.getByTestId("tactical-ew-circle")).toHaveAttribute("stroke", "#C026D3");

  // Part 2: Onboard cam SVG HUD fields
  await expect(page.getByTestId("onboard-hud-svg")).toBeVisible();
  await expect(page.getByTestId("hud-crosshair")).toBeVisible();
  await expect(page.getByTestId("hud-eo-label")).toContainText("EO-SIM · simulated");
  await expect(page.getByTestId("hud-rec-ts")).toContainText(/REC \d{2}:\d{2}:\d{2}Z/);
  await expect(page.getByTestId("hud-mode")).toContainText("ALT_HOLD");
  await expect(page.getByTestId("hud-alt-hdg")).toContainText("ALT 20.0m · HDG 045°");
  await expect(page.getByTestId("hud-gps-err")).toContainText("ERR 12.0m");

  // Part 3: 300 ms crossfade transition, real heading arrow, and drift status label
  const chaseTransition = await page.getByTestId("sim-chase-img").evaluate((el) => el.style.transition);
  expect(chaseTransition).toContain("300ms");
  const frontTransition = await page.getByTestId("sim-front-img").evaluate((el) => el.style.transition);
  expect(frontTransition).toContain("300ms");
  await expect(page.getByTestId("drone-heading-arrow")).toBeVisible();
  await expect(page.getByTestId("drone-status-label")).toHaveText("GPS DRIFT ACTIVE (simulated)");
});

test("M8v Part 3: reticle status shows HOLDING · Checkpoint 2 when no disturbance is active", async ({ page }) => {
  await setupRoutes(page, false);
  await page.goto("/");
  await expect(page.getByTestId("drone-status-label")).toHaveText("HOLDING · Checkpoint 2");
  await expect(page.getByTestId("overlay-ew-stroke")).toHaveAttribute("stroke", "#C026D3");
});

test("M8v Part 3: interpolateNedLinear bounds (linear, max 1 s, no extrapolation)", () => {
  const from: [number, number, number] = [0, 0, -20];
  const to: [number, number, number] = [10, -4, -18];
  expect(interpolateNedLinear(from, to, -200, 1000)).toEqual(from);
  expect(interpolateNedLinear(from, to, 0, 1000)).toEqual(from);
  expect(interpolateNedLinear(from, to, 500, 1000)).toEqual([5, -2, -19]);
  expect(interpolateNedLinear(from, to, 1000, 1000)).toEqual(to);
  // No extrapolation past 1000 ms
  expect(interpolateNedLinear(from, to, 2500, 1000)).toEqual(to);
  // Duration capped at 1000 ms
  expect(interpolateNedLinear(from, to, 1000, 5000)).toEqual(to);
});

test("M8v Part 4d: display grade applies CSS filter + vignette + caption while keeping SVG overlays ungraded", async ({ page }) => {
  await setupRoutes(page, true);
  await page.goto("/?grade=on");
  await expect(page.getByTestId("sim-grade-vignette")).toBeVisible();
  await expect(page.getByTestId("viewport-caption")).toContainText("· display graded");
  const imgFilter = await page.getByTestId("sim-chase-img").evaluate((el) => el.style.filter);
  expect(imgFilter).toContain("saturate(0.65)");
  expect(imgFilter).toContain("contrast(1.15)");
  const svgFilter = await page.getByTestId("camera-overlay-svg").evaluate((el) => getComputedStyle(el).filter);
  expect(svgFilter).toBe("none");
});
