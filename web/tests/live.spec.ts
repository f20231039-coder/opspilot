import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page, type Route } from "@playwright/test";

// Live mode: the local API is mocked in the browser (page.route), so no Python, models or keys are needed.
const FIXTURES = path.join(__dirname, "fixtures", "runs");
const HASH = "a".repeat(64);
const ARGS = { method: "create", owner: "example-owner", repo: "opspilot-sandbox", title: "Payments 5xx after 2.9.0" };

function sse(events: { id: number; event: string; data: unknown }[]): string {
  return events.map((e) => `id: ${e.id}\nevent: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`).join("");
}

async function fixtures(page: Page) {
  await page.route("**/runs/*.json", (r) => {
    const name = path.basename(new URL(r.request().url()).pathname);
    r.fulfill({ status: 200, contentType: "application/json", body: readFileSync(path.join(FIXTURES, name), "utf-8") });
  });
}

async function openLive(page: Page) {
  await fixtures(page);
  await page.route("**/api/health", (r) => r.fulfill({ status: 200, json: { ok: true } }));
  await page.goto("/");
  await page.locator("[data-demo-ready]").waitFor();
  await page.getByRole("switch", { name: "Run live" }).click();
}

test("with no API the page stays in replay mode and still works", async ({ page }) => {
  await fixtures(page);
  await page.route("**/api/health", () => { /* never answers */ });
  await page.goto("/");
  await page.locator("[data-demo-ready]").waitFor();
  await page.waitForTimeout(2000);
  await expect(page.getByRole("switch", { name: "Run live" })).toHaveCount(0);
  await page.getByRole("list", { name: "Tickets" }).getByRole("button", { name: /What replaced parse_obj/ }).click();
  await expect(page.getByRole("region", { name: "Answer" })).toBeVisible({ timeout: 15_000 });
});

test("a live run streams, pauses for approval, and the approver's decision resumes it", async ({ page }) => {
  const seen: { decision?: unknown; decider?: string | null; starter?: string | null; ticket?: unknown } = {};
  await page.route("**/api/runs", async (route: Route) => {
    seen.ticket = route.request().postDataJSON();
    seen.starter = await route.request().headerValue("x-demo-user");
    await route.fulfill({ status: 202, json: { run_id: "run-1" } });
  });
  await page.route("**/api/runs/run-1/events**", async (route: Route) => {
    const after = Number(new URL(route.request().url()).searchParams.get("after") ?? 0) > 0;
    const body = after
      ? sse([{ id: 4, event: "node", data: { node: "execute_tool", t: 2.1, summary: "Done" } },
             { id: 5, event: "done", data: { answer: "Payments 2.9.0 preceded the spike; issue filed.", citations: [], grounded: true,
                                             notes: [], elapsed_s: 3.0, model: "m", tokens: { input: 1, output: 1 }, cost_usd: 0 } }])
      : sse([{ id: 1, event: "node", data: { node: "input_guard", t: 0.1, summary: "No hidden instructions found" } },
             { id: 2, event: "node", data: { node: "action", t: 1.5, summary: "Wants to run github.issue_write" } },
             { id: 3, event: "interrupt", data: { args_hash: HASH, proposal: { id: "p-1", tool: "github.issue_write", args: ARGS } } }]);
    await route.fulfill({ status: 200, headers: { "content-type": "text/event-stream" }, body });
  });
  await page.route("**/api/approvals/p-1", async (route: Route) => {
    seen.decision = route.request().postDataJSON();
    seen.decider = await route.request().headerValue("x-demo-user");
    await route.fulfill({ status: 202, json: { run_id: "run-1", status: "resumed" } });
  });

  await openLive(page);
  await page.getByLabel("User").selectOption("orbit-operator");
  await page.getByLabel("Your ticket").fill("Payments are failing with 5xx. File an issue.");
  await page.getByRole("button", { name: "Run", exact: true }).click();
  const card = page.getByRole("region", { name: "Approve this action?" });
  await expect(card.getByLabel("Arguments")).toContainText("Payments 5xx after 2.9.0");
  await page.getByLabel("User").selectOption("orbit-approver");
  await card.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("region", { name: "Answer" })).toContainText("issue filed");
  expect(seen.starter).toBe("orbit-operator");
  expect(seen.decider).toBe("orbit-approver");
  expect(seen.ticket).toMatchObject({ ticket: "Payments are failing with 5xx. File an issue." });
  expect(seen.decision).toEqual({ decision: "approve", args_hash: HASH });
});

test("a viewer cannot start a live run", async ({ page }) => {
  await openLive(page);
  await page.getByLabel("User").selectOption("orbit-viewer");
  await page.getByLabel("Your ticket").fill("Anything");
  await expect(page.getByRole("button", { name: "Run", exact: true })).toBeDisabled();
});

test("API errors are shown, not swallowed", async ({ page }) => {
  await page.route("**/api/runs", (r) => r.fulfill({ status: 500, body: "boom" }));
  await openLive(page);
  await page.getByLabel("User").selectOption("orbit-operator");
  await page.getByLabel("Your ticket").fill("Anything");
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "The run failed" })).toContainText("500");
});

test("a live run that is left behind never writes into the next view", async ({ page }) => {
  await page.route("**/api/runs", (r) => r.fulfill({ status: 202, json: { run_id: "run-slow" } }));
  await page.route("**/api/runs/run-slow/events**", async (route: Route) => {
    await new Promise((res) => setTimeout(res, 9000));
    await route.fulfill({ status: 200, headers: { "content-type": "text/event-stream" },
      body: sse([{ id: 999, event: "done", data: { answer: "STALE ANSWER FROM THE OLD RUN", citations: [], grounded: true, notes: [] } }]) })
      .catch(() => { /* the page aborted the request: that is the point */ });
  });
  await openLive(page);
  await page.getByLabel("User").selectOption("orbit-operator");
  await page.getByLabel("Your ticket").fill("Slow one");
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await page.getByRole("switch", { name: "Run live" }).click(); // back to replays
  await page.getByRole("list", { name: "Tickets" }).getByRole("button", { name: /What replaced parse_obj/ }).click();
  await expect(page.getByRole("region", { name: "Answer" })).toBeVisible({ timeout: 15_000 });
  await page.waitForTimeout(9000);
  await expect(page.getByText("STALE ANSWER FROM THE OLD RUN")).toHaveCount(0);
});

test("a refused decision keeps the approval card so the approver can still decide", async ({ page }) => {
  await page.route("**/api/runs", (r) => r.fulfill({ status: 202, json: { run_id: "run-2" } }));
  await page.route("**/api/runs/run-2/events**", (r) => r.fulfill({ status: 200, headers: { "content-type": "text/event-stream" },
    body: sse([{ id: 1, event: "interrupt", data: { args_hash: HASH, proposal: { id: "p-2", tool: "github.issue_write", args: ARGS } } }]) }));
  await page.route("**/api/approvals/p-2", (r) => r.fulfill({ status: 403, body: "operators cannot approve" }));
  await openLive(page);
  await page.getByLabel("User").selectOption("orbit-operator");
  await page.getByLabel("Your ticket").fill("File an issue.");
  await page.getByRole("button", { name: "Run", exact: true }).click();
  const card = page.getByRole("region", { name: "Approve this action?" });
  await card.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText(/403/)).toBeVisible();
  await expect(card).toBeVisible();
  await expect(card.getByRole("button", { name: "Approve" })).toBeEnabled();
});
