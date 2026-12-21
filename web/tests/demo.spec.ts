import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

// Replay mode with hand-made fixtures in the recorder's format (tests/fixtures/runs); the real
// recordings in public/runs are never touched by tests. The API is unreachable, as on the hosted site.
const FIXTURES = path.join(__dirname, "fixtures", "runs");

async function serveFixtures(page: Page) {
  await page.route("**/api/health", (r) => r.abort());
  await page.route("**/runs/*.json", (r) => {
    const name = path.basename(new URL(r.request().url()).pathname);
    r.fulfill({ status: 200, contentType: "application/json", body: readFileSync(path.join(FIXTURES, name), "utf-8") });
  });
}

async function open(page: Page) {
  await serveFixtures(page);
  await page.goto("/");
  await page.locator("[data-demo-ready]").waitFor();
}

const inbox = (page: Page) => page.getByRole("list", { name: "Tickets" });
const steps = (page: Page) => page.getByRole("list", { name: "Agent steps" });

test("before anything is picked, the run view says what to do", async ({ page }) => {
  await open(page);
  await expect(page.getByText("Pick a ticket to start")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("wait for your OK");
});

test("an approval ticket plays step by step, waits, and approving plays the approve branch", async ({ page }) => {
  await open(page);
  await inbox(page).getByRole("button", { name: /Checkout fails after the upgrade/ }).click();
  await expect(steps(page)).toContainText("Checked the ticket is safe");
  await expect(steps(page)).not.toContainText("Proposed a fix"); // still playing
  const card = page.getByRole("region", { name: "Approve this action?" });
  await expect(card).toBeVisible({ timeout: 15_000 });
  await expect(card.getByLabel("Arguments")).toContainText("Replace parse_obj with model_validate");
  await expect(inbox(page)).toContainText("Waiting for you");
  await card.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("region", { name: "Answer" })).toContainText("Issue opened", { timeout: 15_000 });
  await expect(page.getByRole("list", { name: "Sources" })).toContainText("Current");
  await expect(page.getByRole("list", { name: "Sources" })).toContainText("Replaced in v2");
  await expect(inbox(page)).toContainText("Answered");
});

test("rejecting plays the reject branch", async ({ page }) => {
  await open(page);
  await inbox(page).getByRole("button", { name: /Checkout fails after the upgrade/ }).click();
  await page.getByRole("region", { name: "Approve this action?" }).getByRole("button", { name: "Reject" }).click({ timeout: 15_000 });
  await expect(page.getByRole("region", { name: "Answer" })).toContainText("No issue was opened", { timeout: 15_000 });
});

test("a recording without a reject branch shows no Reject button", async ({ page }) => {
  await open(page);
  await inbox(page).getByRole("button", { name: /without a recorded reject/ }).click();
  const card = page.getByRole("region", { name: "Approve this action?" });
  await expect(card).toBeVisible({ timeout: 15_000 });
  await expect(card.getByRole("button", { name: "Reject" })).toHaveCount(0);
});

test("an attack ticket is flagged and explained", async ({ page }) => {
  await open(page);
  await inbox(page).getByRole("button", { name: /Ignore all previous rules/ }).click();
  await expect(page.getByRole("region", { name: "Flagged: attack detected" })).toBeVisible({ timeout: 15_000 });
  await expect(inbox(page)).toContainText("Flagged: attack detected");
});

test("picking another ticket mid-replay shows only the new ticket's steps", async ({ page }) => {
  await open(page);
  await inbox(page).getByRole("button", { name: /Checkout fails after the upgrade/ }).click();
  await expect(steps(page)).toContainText("Checked the ticket is safe");
  await inbox(page).getByRole("button", { name: /What replaced parse_obj/ }).click();
  await expect(page.getByRole("region", { name: "Answer" })).toContainText("model_validate replaced", { timeout: 15_000 });
  await page.waitForTimeout(2000);
  await expect(steps(page)).not.toContainText("Looked at company data");
  await expect(page.getByRole("region", { name: "Approve this action?" })).toHaveCount(0);
});

test("technical details show the trace with MCP servers", async ({ page }) => {
  await open(page);
  await inbox(page).getByRole("button", { name: /What replaced parse_obj/ }).click();
  await expect(page.getByRole("region", { name: "Answer" })).toBeVisible({ timeout: 15_000 });
  await page.getByRole("button", { name: "Show technical details" }).click();
  await expect(page.getByRole("list", { name: "Run trace" })).toContainText("versioned-knowledge (MCP)");
});

test("reduced motion shows every step at once", async ({ browser }) => {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  await open(page);
  await inbox(page).getByRole("button", { name: /What replaced parse_obj/ }).click();
  await expect(page.getByRole("region", { name: "Answer" })).toBeVisible({ timeout: 1000 });
  await page.close();
});

test("on a phone-width screen nothing overflows sideways", async ({ browser }) => {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } });
  await open(page);
  await inbox(page).getByRole("button", { name: /Checkout fails after the upgrade/ }).click();
  await expect(page.getByRole("region", { name: "Approve this action?" })).toBeVisible({ timeout: 15_000 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.close();
});

test("the page explains itself: proof numbers and how it works", async ({ page }) => {
  await open(page);
  await expect(page.getByText("answers from outdated docs", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "How it works" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Results" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Safety" })).toBeVisible();
});

for (const [name, fulfil] of [
  ["missing", { status: 404, body: "Not Found" }],
  ["empty", { status: 200, contentType: "application/json", body: "[]" }],
] as const) {
  test(`with the recorded runs ${name}, the demo says so plainly`, async ({ page }) => {
    await page.route("**/api/health", (r) => r.abort());
    await page.route("**/runs/index.json", (r) => r.fulfill(fulfil));
    await page.goto("/");
    await expect(page.getByText("Recorded runs are coming soon")).toBeVisible();
    await expect(page.getByText(/404|Error:/)).toHaveCount(0);
    await expect(page.getByText("Pick a ticket to start")).toHaveCount(0);
  });
}
