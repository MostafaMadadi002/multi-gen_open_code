import { test, expect } from "@playwright/test";
import fs from "fs";
import path from "path";

const shotDir = path.resolve("..", ".agent", "screenshots");

function ensureDir() {
  fs.mkdirSync(shotDir, { recursive: true });
}

test.describe("M1 console screenshots", () => {
  test.beforeAll(() => {
    ensureDir();
  });

  test("empty state", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByTestId("empty-state")).toBeVisible({ timeout: 30_000 });
    await page.screenshot({ path: path.join(shotDir, "01-empty-state.png"), fullPage: true });
  });

  test("approval prompt + in progress + finished + replay", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByTestId("empty-state")).toBeVisible({ timeout: 30_000 });

    // Use a tiny harmless task in agent/.agent/demo_project
    const demo = path.resolve("..", ".agent", "demo_project");
    fs.mkdirSync(demo, { recursive: true });
    fs.writeFileSync(path.join(demo, "sample.csv"), "item,amount\na,10\nb,25\nc,5\n");

    await page.getByTestId("project-dir").fill(demo);
    await page.getByTestId("prompt-input").fill(
      "Create hello.txt containing the word OK. Do nothing else."
    );
    await page.getByTestId("submit-btn").click();

    await expect(page.getByTestId("approval-prompt")).toBeVisible({ timeout: 30_000 });
    await page.screenshot({
      path: path.join(shotDir, "05-approval-prompt.png"),
      fullPage: true,
    });

    await page.getByTestId("approve-btn").click();

    // In progress: status running or timeline growing
    await expect
      .poll(async () => {
        const chips = await page.getByTestId("status-chip").allTextContents();
        return chips.join(" ");
      }, { timeout: 60_000 })
      .toMatch(/running|ok|finished|waiting/i);

    await page.waitForTimeout(2500);
    await page.screenshot({
      path: path.join(shotDir, "02-run-in-progress.png"),
      fullPage: true,
    });

    // Wait for finished (or error — still a real end state)
    await expect
      .poll(async () => {
        const chips = await page.getByTestId("status-chip").allTextContents();
        return chips.join(" ");
      }, { timeout: 160_000 })
      .toMatch(/finished|error|denied|aborted/i);

    await page.screenshot({
      path: path.join(shotDir, "03-finished-run.png"),
      fullPage: true,
    });

    // Replay: click same run in history (first button)
    const historyBtn = page.locator('[data-testid^="run-"]').first();
    await historyBtn.click();
    await expect(page.getByTestId("timeline-card").first()).toBeVisible();
    const cards = await page.getByTestId("timeline-card").count();
    expect(cards).toBeGreaterThan(0);
    await page.screenshot({
      path: path.join(shotDir, "04-replay-finished.png"),
      fullPage: true,
    });
  });
});
