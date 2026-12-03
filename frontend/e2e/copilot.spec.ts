import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

const ROOT = path.resolve(__dirname, "..", "..");
const API = "http://localhost:8000";

test("copilot assistant gets real text via LibreChat agent", async ({ page }) => {
  const env = fs.readFileSync(path.join(ROOT, ".env"), "utf8");
  for (const name of ["LIBRECHAT_API_KEY", "LIBRECHAT_AGENT_ID"]) {
    const value = env.split(/\r?\n/).find((line) => line.startsWith(`${name}=`))?.split("=").slice(1).join("=").trim();
    if (!value) throw new Error(`M7 requires ${name} in .env; finish the LibreChat browser setup. This live test cannot be skipped.`);
  }
  await page.goto("/");
  await page.getByTestId("copilot-toggle").click();
  const copilotBox = await page.getByTestId("copilot-drawer").boundingBox();
  const proposalBox = await page.getByTestId("agent-proposal-card").boundingBox();
  expect(copilotBox && proposalBox).toBeTruthy();
  const overlaps =
    copilotBox!.x < proposalBox!.x + proposalBox!.width &&
    copilotBox!.x + copilotBox!.width > proposalBox!.x &&
    copilotBox!.y < proposalBox!.y + proposalBox!.height &&
    copilotBox!.y + copilotBox!.height > proposalBox!.y;
  expect(overlaps).toBe(false);
  const responded = page.waitForResponse((r) => r.url() === `${API}/copilot` && r.request().method() === "POST", { timeout: 120_000 });
  await page.getByRole("button", { name: "Why ALT_HOLD and not RTL?" }).click();
  const response = await responded;
  expect(response.ok()).toBe(true);
  expect(response.headers()["x-copilot-backend"]).toBe("librechat");
  await response.finished();
  await expect(page.getByTestId("copilot-backend").last()).toHaveText("via LibreChat agent");
  await expect(page.getByTestId("copilot-content").last()).toHaveText(/\S.{10,}/);
  await expect(page.getByTestId("copilot-assistant").last()).not.toContainText(/copilot unavailable|LibreChat unavailable|STUB/i);
});
