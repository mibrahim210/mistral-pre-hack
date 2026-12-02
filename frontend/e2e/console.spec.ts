import fs from "node:fs";
import path from "node:path";
import { expect, test, Page } from "@playwright/test";

const ROOT = path.resolve(__dirname, "..", "..");
const M6_OUT = path.join(ROOT, "m6_out");
fs.mkdirSync(M6_OUT, { recursive: true });

function readOperatorToken(): string {
  const envPath = path.join(ROOT, ".env");
  const lines = fs.readFileSync(envPath, "utf-8").split(/\r?\n/);
  for (const line of lines) {
    const m = line.match(/^\s*OPERATOR_TOKEN\s*=\s*(.*)$/);
    if (m) {
      return m[1].trim().replace(/^["']|["']$/g, "");
    }
  }
  throw new Error("OPERATOR_TOKEN not found in .env");
}

async function signIn(page: Page, name = "ibrahim") {
  const token = readOperatorToken();
  await page.goto("/system");
  const signOutBtn = page.getByTestId("btn-sign-out");
  if (await signOutBtn.isVisible().catch(() => false)) {
    return;
  }
  await page.getByTestId("input-operator-name").fill(name);
  await page.getByTestId("input-operator-token").fill(token);
  await page.getByTestId("btn-sign-in").click();
  await expect(page.getByTestId("header-operator")).toContainText(name);
}

async function startScenario211Ui(page: Page) {
  await page.goto("/");
  await expect(page.getByTestId("ws-status")).toContainText("Live");
  await page.getByTestId("scenario-select").selectOption("2.1.1");
  await page.getByTestId("speed-select").selectOption("10");
  const cb = page.getByTestId("jump-checkbox");
  if (!(await cb.isChecked())) {
    await cb.check();
  }
  await page.getByTestId("btn-start-replay").click();
  await expect(page.getByTestId("run-status")).toContainText("running");
}

async function startScenario211NearAlert(page: Page) {
  await page.goto("/");
  await expect(page.getByTestId("ws-status")).toContainText("Live");
  const res = await page.request.post("http://localhost:8000/runs", {
    data: {
      scenario_id: "2.1.1",
      speed: 10,
      start: "2025-09-17T07:14:20Z",
    },
  });
  expect(res.ok()).toBe(true);
  await expect(page.getByTestId("run-status")).toContainText("running", {
    timeout: 15_000,
  });
}

async function stopActiveReplay(page: Page) {
  const stopBtn = page.getByTestId("btn-stop-replay");
  if ((await stopBtn.isVisible().catch(() => false)) && (await stopBtn.isEnabled().catch(() => false))) {
    await stopBtn.click();
    await expect(page.getByTestId("run-status")).not.toContainText("running", {
      timeout: 15_000,
    });
  }
}

test.describe.serial("SIEVAXIS Forewarn M6 E2E", () => {
  let approvedRunId = "";

  test("1. All 4 routes render with no console errors, tabs navigate, Live indicator on", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => consoleErrors.push(String(err)));

    await page.goto("/");
    await expect(page.getByTestId("ws-status")).toContainText("Live");

    await page.getByRole("link", { name: "Backtest" }).click();
    await expect(page).toHaveURL(/\/backtest$/);
    await expect(page.getByTestId("holdout-card-2.1.2")).toBeVisible();

    await page.getByRole("link", { name: "Assurance Record" }).click();
    await expect(page).toHaveURL(/\/record$/);
    await expect(page.getByTestId("record-run-select")).toBeVisible();

    await page.getByRole("link", { name: "System" }).click();
    await expect(page).toHaveURL(/\/system$/);
    await expect(page.getByRole("heading", { name: "System" })).toBeVisible();
    await page.screenshot({
      path: path.join(M6_OUT, "system.png"),
      fullPage: true,
    });

    await page.getByRole("link", { name: "Mission Control" }).click();
    await expect(page).toHaveURL(/\/$/);

    expect(consoleErrors).toEqual([]);
  });

  test("2. Start 2.1.1 at 10x, telemetry & forecast update, modal Esc/reopen/Approve -> Mode observed", async ({
    page,
  }) => {
    await signIn(page, "ibrahim");
    await startScenario211Ui(page);

    approvedRunId = (await page.getByTestId("active-run-id").textContent())?.trim() || "";
    expect(approvedRunId).toMatch(/^run-/);

    // Telemetry and forecast update
    await expect(page.getByTestId("kpi-cn0")).not.toHaveText("—", { timeout: 20_000 });
    await expect(page.getByTestId("forecast-status")).not.toHaveText(
      "waiting for first forecast",
      { timeout: 45_000 }
    );

    // Wait for proposal (2.1.1 from data_start at 10x takes ~110-140s to reach 07:15:45)
    await expect(page.getByTestId("btn-approve")).toBeVisible({ timeout: 200_000 });
    await expect(page.getByTestId("proposal-status-badge")).toContainText(
      "Pending approval"
    );

    // Open modal, screenshot modal, Esc closes it
    await page.getByTestId("btn-approve").click();
    await expect(page.getByTestId("approval-modal")).toBeVisible();
    await page.screenshot({
      path: path.join(M6_OUT, "approval_modal.png"),
      fullPage: true,
    });
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("approval-modal")).toBeHidden();

    // Reopen and Confirm
    await page.getByTestId("btn-approve").click();
    await expect(page.getByTestId("approval-modal")).toBeVisible();
    await page.getByTestId("btn-modal-confirm").click();
    await expect(page.getByTestId("modal-success")).toBeVisible({ timeout: 15_000 });
    await page.getByTestId("btn-modal-cancel").click();

    // Final state Mode observed + execution card latencies + event log
    await expect(page.getByTestId("proposal-status-badge")).toContainText(
      "Mode observed",
      { timeout: 15_000 }
    );
    await expect(page.getByTestId("exec-ack")).toContainText("ms");
    await expect(page.getByTestId("exec-observed")).toContainText("ms");

    await expect(page.getByTestId("event-log-body")).toContainText("Operator approved");
    await expect(page.getByTestId("event-log-body")).toContainText("Command dispatching");
    await expect(page.getByTestId("event-log-body")).toContainText("Autopilot ACK accepted");
    await expect(page.getByTestId("event-log-body")).toContainText("Mode observed");

    await page.screenshot({
      path: path.join(M6_OUT, "mission_control.png"),
      fullPage: true,
    });

    await stopActiveReplay(page);
  });

  test("3. Reject proposal -> state Rejected, no dispatching event", async ({
    page,
  }) => {
    await signIn(page, "ibrahim");
    await startScenario211NearAlert(page);

    await expect(page.getByTestId("btn-reject")).toBeVisible({ timeout: 60_000 });
    await page.getByTestId("btn-reject").click();
    await expect(page.getByTestId("approval-modal")).toBeVisible();
    await page.getByTestId("btn-modal-confirm").click();
    await expect(page.getByTestId("modal-success")).toBeVisible({ timeout: 15_000 });
    await page.getByTestId("btn-modal-cancel").click();

    await expect(page.getByTestId("proposal-status-badge")).toContainText("Rejected");
    await expect(page.getByTestId("event-log-body")).toContainText("Operator rejected");
    await expect(page.getByTestId("event-log-body")).not.toContainText("Command dispatching");

    await stopActiveReplay(page);
  });

  test("4. Override: LAND -> operator_override proposal reaches Mode observed with LAND", async ({
    page,
  }) => {
    await signIn(page, "ibrahim");
    await startScenario211NearAlert(page);

    await expect(page.getByTestId("btn-override-land")).toBeVisible({ timeout: 60_000 });
    await page.getByTestId("btn-override-land").click();
    await expect(page.getByTestId("approval-modal")).toBeVisible();
    await page.getByTestId("btn-modal-confirm").click();
    await expect(page.getByTestId("modal-success")).toBeVisible({ timeout: 15_000 });
    await page.getByTestId("btn-modal-cancel").click();

    await expect(page.getByTestId("proposal-status-badge")).toContainText(
      "Mode observed",
      { timeout: 15_000 }
    );
    await expect(page.getByTestId("proposal-action")).toHaveText("LAND");
    await expect(page.getByTestId("event-log-body")).toContainText("Operator override (LAND)");

    await stopActiveReplay(page);
  });

  test("5. Proposal expiry or alert-cleared 409 gate", async ({ page }) => {
    await signIn(page, "ibrahim");
    await startScenario211NearAlert(page);

    await expect(page.getByTestId("btn-approve")).toBeVisible({ timeout: 60_000 });
    // Wait up to 36 s for TTL expiry (30 s TTL) or alert-cleared state
    let outcome = "";
    const deadline = Date.now() + 36_000;
    while (Date.now() < deadline) {
      const badge =
        (await page.getByTestId("proposal-status-badge").textContent())?.trim() || "";
      if (badge.includes("Expired")) {
        outcome = "expired";
        break;
      }
      const clearedText = await page
        .getByText("alert cleared: approval will be refused")
        .isVisible()
        .catch(() => false);
      if (clearedText) {
        await page.getByTestId("btn-approve").click();
        await page.getByTestId("btn-modal-confirm").click();
        await expect(page.getByTestId("modal-error")).toContainText(
          "refused by the safety gate"
        );
        outcome = "alert_cleared_409";
        await page.getByTestId("btn-modal-cancel").click();
        break;
      }
      await page.waitForTimeout(1000);
    }

    expect(["expired", "alert_cleared_409"]).toContain(outcome);
    if (outcome === "expired") {
      await expect(page.getByTestId("btn-approve")).toBeHidden();
    }
    fs.writeFileSync(
      path.join(M6_OUT, "expiry_outcome.json"),
      JSON.stringify({ outcome }, null, 2)
    );

    await stopActiveReplay(page);
  });

  test("6. Without operator signed in, buttons are disabled and show System link", async ({
    page,
  }) => {
    await page.goto("/system");
    const signOutBtn = page.getByTestId("btn-sign-out");
    if (await signOutBtn.isVisible().catch(() => false)) {
      await signOutBtn.click();
    }
    await startScenario211NearAlert(page);
    await expect(page.getByTestId("btn-approve")).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId("btn-approve")).toBeDisabled();
    await expect(page.getByTestId("signin-link-in-proposal")).toBeVisible();
    await expect(page.getByTestId("signin-link-in-proposal")).toHaveAttribute(
      "href",
      "/system"
    );

    await stopActiveReplay(page);
  });

  test("7. /record shows timeline stages, event table, and valid JSON export", async ({
    page,
  }) => {
    expect(approvedRunId).toBeTruthy();
    await page.goto(`/record?run=${encodeURIComponent(approvedRunId)}`);
    await expect(page.getByTestId("chain-status-badge")).toContainText("Chain complete");
    await expect(page.getByTestId("record-timelines")).toContainText("1. Forecast / alert");
    await expect(page.getByTestId("record-timelines")).toContainText("5. Observed outcome");
    await expect(page.getByTestId("event-log-body")).toContainText("Mode observed");

    await page.screenshot({
      path: path.join(M6_OUT, "record.png"),
      fullPage: true,
    });

    const downloadPromise = page.waitForEvent("download");
    await page.getByTestId("btn-export-record").click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toBe(`forewarn-record-${approvedRunId}.json`);
    const dlPath = await download.path();
    expect(dlPath).toBeTruthy();
    const parsed = JSON.parse(fs.readFileSync(dlPath!, "utf-8")) as {
      events: unknown[];
      proposals: unknown[];
    };
    expect(Array.isArray(parsed.events) && parsed.events.length > 0).toBe(true);
    expect(Array.isArray(parsed.proposals) && parsed.proposals.length > 0).toBe(true);
  });

  test("8. /backtest shows both held-out cards matching final.csv and renders charts", async ({
    page,
  }) => {
    await page.goto("/backtest");
    const c212 = page.getByTestId("holdout-card-2.1.2");
    const c331 = page.getByTestId("holdout-card-3.3.1");
    await expect(c212).toBeVisible();
    await expect(c331).toBeVisible();

    await expect(c212).toContainText("21.0 s");
    await expect(c212).toContainText("1/1 (100.0%)");
    await expect(c212).toContainText("67.3%");
    await expect(c212).toContainText("2.61 dB");
    await expect(c212).toContainText("2.53 dB");

    await expect(c331).toContainText("331.0 s");
    await expect(c331).toContainText("2/6 (33.3%)");
    await expect(c331).toContainText("76.6%");
    await expect(c331).toContainText("0.86 dB");
    await expect(c331).toContainText("0.91 dB");

    // Charts render SVG polylines
    await expect(c212.locator("svg polyline").first()).toBeVisible({ timeout: 15_000 });
    await expect(c331.locator("svg polyline").first()).toBeVisible({ timeout: 15_000 });

    await page.screenshot({
      path: path.join(M6_OUT, "backtest.png"),
      fullPage: true,
    });
  });

  test("9. Copilot chip calls /copilot and shows answer or unavailable message", async ({
    page,
  }) => {
    await page.goto("/");
    await page.getByTestId("copilot-toggle").click();
    await page.getByRole("button", { name: "Why ALT_HOLD and not RTL?" }).click();
    await expect(page.getByTestId("copilot-messages")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("copilot-messages")).not.toHaveText("…", {
      timeout: 30_000,
    });
    const text = (await page.getByTestId("copilot-messages").textContent()) || "";
    expect(text.length).toBeGreaterThan(25);
  });
});
