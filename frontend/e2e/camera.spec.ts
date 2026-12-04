import { expect, test } from "@playwright/test";
import { projectNedToPixel } from "../lib/projection";

const API = "http://localhost:8000";

// Valid 1x1 PNG fixture (base64)
const PNG_BYTES = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
  "base64"
);

const MOCK_BRIDGE_HEALTH = {
  ok: true,
  clickhouse: true,
  agent_mode: "mistral",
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
};

const BASE_META = {
  ts: 1796330000,
  width: 960,
  height: 540,
  fov_deg: 90,
  camera: {
    position: [0, 0, -20] as [number, number, number],
    orientation: [1, 0, 0, 0] as [number, number, number, number],
  },
  points: {
    true: [10, 0, -20] as [number, number, number],       // straight ahead -> (480, 270)
    reported: [10, 3, -20] as [number, number, number],   // 3 m right -> (480 + 480*0.3 = 624, 270)
    ew_center: [20, 0, 0] as [number, number, number],    // 15 m above ground -> [20, 0, -15] -> (480, 270 + 480*5/20 = 390)
    ew_radius_m: 25,
    corridor_a: [10, 0, -20] as [number, number, number],
    corridor_b: [40, 0, -20] as [number, number, number],
  },
  separation_m: 3.0,
  relative_alt_m: 20.0,
  disturbance_active: true,
};

test.describe("pinhole projection unit checks", () => {
  test("straight ahead, right, above, behind, and real AirSim Step 1 quaternion", () => {
    const cam = {
      position: [0, 0, -20] as [number, number, number],
      orientation: [1, 0, 0, 0] as [number, number, number, number],
      width: 960,
      height: 540,
      fov_deg: 90,
    };
    const center = projectNedToPixel([10, 0, -20], cam)!;
    expect(center.u).toBeCloseTo(480, 1);
    expect(center.v).toBeCloseTo(270, 1);

    const right = projectNedToPixel([10, 2, -20], cam)!;
    expect(right.u).toBeGreaterThan(480);
    expect(right.v).toBeCloseTo(270, 1);

    const above = projectNedToPixel([10, 0, -22], cam)!;
    expect(above.u).toBeCloseTo(480, 1);
    expect(above.v).toBeLessThan(270);

    expect(projectNedToPixel([-5, 0, -20], cam)).toBeNull();

    // Real AirSim Step 1 captured camera pose (m8_out/step1-camera-info.json)
    const realCam = {
      position: [-12.0, 0.0, -2.4309916496276855] as [number, number, number],
      orientation: [0.9848077893257141, 0.0, -0.17364811897277832, 0.0] as [number, number, number, number],
      width: 960,
      height: 540,
      fov_deg: 89.90362548828125,
    };
    const dronePx = projectNedToPixel([0.0, 0.0, 2.5690081119537354], realCam)!;
    expect(dronePx).not.toBeNull();
    expect(Math.abs(dronePx.u - 480)).toBeLessThan(1.0);
    expect(Math.abs(dronePx.v - 292)).toBeLessThan(1.5);
  });
});

async function mockBridgeBase(page: import("@playwright/test").Page) {
  await page.route(`${API}/health`, (r) => r.fulfill({ json: MOCK_BRIDGE_HEALTH }));
  await page.route(`${API}/scenarios`, (r) => r.fulfill({ json: [] }));
  await page.route(`${API}/runs/current`, (r) => r.fulfill({ json: null }));
  await page.route(`${API}/drone/state`, (r) =>
    r.fulfill({
      json: {
        mode: "LOITER",
        armed: true,
        relative_alt_m: 20.0,
        true_ned: [10, 0, -20],
        reported_ned: [10, 3, -20],
        separation_m: 3.0,
        disturbance_active: true,
        simulated: false,
      },
    })
  );
  await page.routeWebSocket("**/ws", (ws) => {
    ws.send(JSON.stringify({ type: "run", data: null }));
  });
}

test("3D camera swaps without blanking, pins pills at projected pixels, toggles layers, and shows tooltip", async ({ page }) => {
  await mockBridgeBase(page);
  let frameCount = 0;
  await page.route(`${API}/drone/camera/{overview,chase}/frame`, (route) => {
    frameCount += 1;
    route.fulfill({
      status: 200,
      contentType: "image/png",
      headers: {
        "Cache-Control": "no-store",
        "X-Frame-Meta": JSON.stringify({ ...BASE_META, ts: BASE_META.ts + frameCount }),
        "Access-Control-Expose-Headers": "X-Frame-Meta",
      },
      body: PNG_BYTES,
    });
  });
  await page.route(`${API}/drone/camera/front`, (route) =>
    route.fulfill({ status: 200, contentType: "image/png", body: PNG_BYTES })
  );

  await page.goto("/");
  await expect(page.getByTestId("sim-chase-img")).toBeVisible();
  await expect(page.getByTestId("sim-front-img")).toBeVisible();

  // Wait for at least 2 frame swaps without blanking
  await expect.poll(() => frameCount, { timeout: 5000 }).toBeGreaterThanOrEqual(2);
  await expect(page.getByTestId("sim-chase-img")).toBeVisible();

  // Verify projected dot pixel positions (+/- 2 px) via SVG transform
  const parseTranslate = (t: string) => {
    const m = /translate\(([-\d.]+)px,\s*([-\d.]+)px\)/.exec(t);
    expect(m).toBeTruthy();
    return [parseFloat(m![1]), parseFloat(m![2])];
  };
  const [tu, tv] = parseTranslate(
    await page.getByTestId("dot-true").evaluate((el) => (el as HTMLElement).style.transform)
  );
  expect(Math.abs(tu - 480)).toBeLessThanOrEqual(2);
  expect(Math.abs(tv - 270)).toBeLessThanOrEqual(2);
  const [ru, rv] = parseTranslate(
    await page.getByTestId("dot-reported").evaluate((el) => (el as HTMLElement).style.transform)
  );
  expect(Math.abs(ru - 624)).toBeLessThanOrEqual(2);
  expect(Math.abs(rv - 270)).toBeLessThanOrEqual(2);

  await expect(page.getByTestId("pill-ew-zone")).toBeVisible();
  await expect(page.getByTestId("pill-gps-error")).toContainText("GPS error 3.0 m");

  // Legend toggle hides & shows EW zone layer
  const ewToggle = page.getByTestId("legend-toggle-ew");
  await expect(ewToggle).toHaveAttribute("aria-pressed", "true");
  await ewToggle.click();
  await expect(ewToggle).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByTestId("pill-ew-zone")).toBeHidden();
  await ewToggle.click();
  await expect(page.getByTestId("pill-ew-zone")).toBeVisible();

  // Hover/focus tooltip shows GPS error
  await page.getByTestId("dot-true").focus();
  await expect(page.getByTestId("dot-tooltip")).toBeVisible();
  await expect(page.getByTestId("dot-tooltip")).toContainText("GPS error: 3.0 m");
});

test("point behind camera renders no pill", async ({ page }) => {
  await mockBridgeBase(page);
  const behindMeta = {
    ...BASE_META,
    points: {
      ...BASE_META.points,
      true: [-5, 0, -20],
      reported: [-5, 2, -20],
      ew_center: [-10, 0, 0],
      corridor_b: [-20, 0, -20],
    },
  };
  await page.route(`${API}/drone/camera/chase/frame`, (route) =>
    route.fulfill({
      status: 200,
      contentType: "image/png",
      headers: {
        "X-Frame-Meta": JSON.stringify(behindMeta),
        "Access-Control-Expose-Headers": "X-Frame-Meta",
      },
      body: PNG_BYTES,
    })
  );
  await page.route(`${API}/drone/camera/front`, (route) =>
    route.fulfill({ status: 200, contentType: "image/png", body: PNG_BYTES })
  );

  await page.goto("/");
  await expect(page.getByTestId("sim-chase-img")).toBeVisible();
  await expect(page.getByTestId("dot-true")).toHaveCount(0);
  await expect(page.getByTestId("pill-ew-zone")).toHaveCount(0);
  await expect(page.getByTestId("pill-corridor")).toHaveCount(0);
});

test("3 failed frames switch automatically to Track view with camera unavailable notice", async ({ page }) => {
  await mockBridgeBase(page);
  await page.route(`${API}/drone/camera/chase/frame`, (route) =>
    route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "down" }) })
  );
  await page.route(`${API}/drone/camera/front`, (route) =>
    route.fulfill({ status: 503 })
  );

  await page.goto("/");
  await expect(page.getByTestId("camera-unavailable-notice")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByTestId("camera-unavailable-notice")).toContainText("camera unavailable");
  await expect(page.getByTestId("btn-view-track")).toHaveAttribute("aria-pressed", "true");
});

test("flag off preserves old Track-only behaviour with zero camera requests", async ({ page }) => {
  await page.addInitScript(() => {
    (window as unknown as { __SIM_CAMERA_FLAG__?: string }).__SIM_CAMERA_FLAG__ = "off";
  });
  await mockBridgeBase(page);
  let camCalls = 0;
  await page.route(`${API}/drone/camera/**`, (route) => {
    camCalls += 1;
    route.fulfill({ status: 503 });
  });

  await page.goto("/");
  await expect(page.getByTestId("simulator-viewport-card")).toBeVisible();
  await expect(page.getByTestId("btn-view-overview")).toHaveCount(0);
  await expect(page.getByTestId("btn-view-chase")).toHaveCount(0);
  await page.waitForTimeout(800);
  expect(camCalls).toBe(0);
});

test("colliding pills (two dots 10 px apart + EW pill on top) never intersect and keep leader line", async ({
  page,
}) => {
  await mockBridgeBase(page);
  // Camera at [0, 0, -20], fov=90 => fx=480. At x=10 m: 10 px right = 10/48 m = 0.2083 m.
  // EW center at [10, 0, -5] => 15 m above ground is [10, 0, -20] -> projects right on top of (480, 270)!
  // Corridor b also at [10, 0, -20] -> stacks all pills at the same pixel!
  const crowdedMeta = {
    ...BASE_META,
    points: {
      true: [10, 0, -20] as [number, number, number],
      reported: [10, 10 / 48, -20] as [number, number, number], // 10 px right of true
      ew_center: [10, 0, -5] as [number, number, number],       // ewAbove = [10, 0, -20] -> (480, 270)
      ew_radius_m: 25,
      corridor_a: [10, 0, -20] as [number, number, number],
      corridor_b: [10, 0, -20] as [number, number, number],     // (480, 270)
    },
    separation_m: 0.2,
    disturbance_active: true,
  };
  await page.route(`${API}/drone/camera/chase/frame`, (route) =>
    route.fulfill({
      status: 200,
      contentType: "image/png",
      headers: {
        "X-Frame-Meta": JSON.stringify(crowdedMeta),
        "Access-Control-Expose-Headers": "X-Frame-Meta",
      },
      body: PNG_BYTES,
    })
  );
  await page.route(`${API}/drone/camera/front`, (route) =>
    route.fulfill({ status: 200, contentType: "image/png", body: PNG_BYTES })
  );

  await page.goto("/");
  await expect(page.getByTestId("pill-ew-zone")).toBeVisible();
  await expect(page.getByTestId("pill-true-eq-gps")).toBeVisible();
  await expect(page.getByTestId("pill-corridor")).toBeVisible();

  // Wait for CSS transform transition to settle
  await page.waitForTimeout(400);

  const pills = page.locator('[data-testid^="pill-"]');
  const count = await pills.count();
  expect(count).toBeGreaterThanOrEqual(3);

  const boxes: Array<{ id: string; x: number; y: number; width: number; height: number }> = [];
  for (let i = 0; i < count; i += 1) {
    const el = pills.nth(i);
    const id = (await el.getAttribute("data-testid")) ?? String(i);
    const box = await el.boundingBox();
    expect(box).not.toBeNull();
    boxes.push({ id, ...box! });
  }

  for (let i = 0; i < boxes.length; i += 1) {
    for (let j = i + 1; j < boxes.length; j += 1) {
      const a = boxes[i];
      const b = boxes[j];
      const overlaps =
        a.x < b.x + b.width &&
        a.x + a.width > b.x &&
        a.y < b.y + b.height &&
        a.y + a.height > b.y;
      expect(overlaps, `${a.id} intersects ${b.id}`).toBe(false);
    }
  }

  // Shifted pill keeps its leader line to the dot
  await expect(page.getByTestId("leader-true-eq-gps")).toHaveCount(1);
});
