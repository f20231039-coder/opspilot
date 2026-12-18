import { expect, test, type Route } from "@playwright/test";

const ARGS = { method: "create", owner: "example-owner", repo: "opspilot-sandbox", title: "Payments 5xx after 2.9.0" };
const HASH = "a".repeat(64);

function sse(events: { id: number; event: string; data: unknown }[]): string {
  return events.map((e) => `id: ${e.id}\nevent: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`).join("");
}

test("a run streams its trace, pauses at an approval card, and resumes to a cited answer", async ({ page }) => {
  const seen: { decision?: unknown; user?: string | null; ticket?: unknown } = {};
  await page.route("**/api/runs", async (route: Route) => {
    seen.ticket = route.request().postDataJSON();
    seen.user = await route.request().headerValue("x-demo-user");
    await route.fulfill({ status: 202, json: { run_id: "run-1" } });
  });
  await page.route("**/api/runs/run-1/events**", async (route: Route) => {
    const after = Number(new URL(route.request().url()).searchParams.get("after") ?? 0) > 0;
    const body = after
      ? sse([
          { id: 6, event: "node", data: { node: "execute_tool" } },
          {
            id: 7, event: "done",
            data: {
              answer: "Payments 2.9.0 preceded the spike; issue filed.", grounded: true, notes: [],
              citations: [
                { doc_id: "pyd_2.x_migration", title: "Migration guide", version: "2.x", section: "Validators",
                  url: "https://docs.pydantic.dev/2.0/migration/", issue_date: null, status: "current", status_note: null },
                { doc_id: "pyd_1.10_validators", title: "Validators", version: "1.10", section: null,
                  url: "https://docs.pydantic.dev/1.10/", issue_date: null, status: "removed", status_note: "removed in v2.0" },
              ],
            },
          },
        ])
      : sse([
          { id: 1, event: "node", data: { node: "triage" } },
          { id: 2, event: "node", data: { node: "knowledge", tool: "knowledge", ok: true } },
          { id: 3, event: "node", data: { node: "data", tool: "data", ok: true } },
          { id: 4, event: "node", data: { node: "action", tool: "action", proposed: "github.issue_write" } },
          {
            id: 5, event: "interrupt",
            data: { run_id: "run-1", args_hash: HASH, requested_by: "orbit-operator", tenant: "tenant_a",
                    proposal: { id: "p-1", tool: "github.issue_write", args: ARGS, reason: "track it", evidence_refs: ["data"] } },
          },
        ]);
    await route.fulfill({ status: 200, headers: { "content-type": "text/event-stream" }, body });
  });
  await page.route("**/api/approvals/p-1", async (route: Route) => {
    seen.decision = route.request().postDataJSON();
    await route.fulfill({ status: 202, json: { run_id: "run-1", status: "resumed" } });
  });

  await page.goto("/");
  await page.locator("[data-ready]").waitFor();
  await expect(page.getByRole("heading", { name: "OpsPilot" })).toBeVisible();
  await page.getByLabel("User").selectOption("orbit-approver");
  await page.getByLabel("Ticket").fill("Payments are failing with 5xx. File an issue.");
  await page.getByRole("button", { name: "Run" }).click();

  const trace = page.getByRole("list", { name: "Agent trace" });
  for (const node of ["triage", "knowledge", "data", "action"]) await expect(trace).toContainText(node);
  const card = page.getByRole("region", { name: "Approval needed" });
  await expect(card).toContainText("github.issue_write");
  await expect(card.getByLabel("Arguments")).toHaveValue(/Payments 5xx after 2.9.0/);

  await card.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByRole("region", { name: "Answer" })).toContainText("issue filed");
  const sources = page.getByRole("list", { name: "Sources" });
  await expect(sources).toContainText("current");
  await expect(sources).toContainText("removed in v2.0");

  expect(seen.user).toBe("orbit-approver");
  expect(seen.ticket).toMatchObject({ ticket: "Payments are failing with 5xx. File an issue." });
  expect(seen.decision).toEqual({ decision: "approve", args_hash: HASH });
});

test("edited arguments are sent as an edit, and a viewer cannot start runs", async ({ page }) => {
  let decision: unknown;
  await page.route("**/api/runs", (r) => r.fulfill({ status: 202, json: { run_id: "run-2" } }));
  await page.route("**/api/runs/run-2/events**", (r) =>
    r.fulfill({
      status: 200, headers: { "content-type": "text/event-stream" },
      body: Number(new URL(r.request().url()).searchParams.get("after") ?? 0) > 0
        ? sse([{ id: 3, event: "done", data: { answer: "Edited issue filed.", citations: [], grounded: true, notes: [] } }])
        : sse([{ id: 1, event: "node", data: { node: "action" } },
               { id: 2, event: "interrupt", data: { args_hash: HASH, proposal: { id: "p-2", tool: "github.issue_write", args: ARGS } } }]),
    }));
  await page.route("**/api/approvals/p-2", async (r) => { decision = r.request().postDataJSON(); await r.fulfill({ status: 202, json: {} }); });

  await page.goto("/");
  await page.locator("[data-ready]").waitFor();
  await page.getByLabel("User").selectOption("orbit-viewer");
  await expect(page.getByRole("button", { name: "Run" })).toBeDisabled();

  await page.getByLabel("User").selectOption("orbit-approver");
  await page.getByLabel("Ticket").fill("File an issue");
  await page.getByRole("button", { name: "Run" }).click();
  const args = page.getByRole("region", { name: "Approval needed" }).getByLabel("Arguments");
  await args.fill(JSON.stringify({ ...ARGS, title: "Edited title" }));
  await page.getByRole("button", { name: "Edit & approve" }).click();
  await expect(page.getByRole("region", { name: "Answer" })).toContainText("Edited issue filed.");
  expect(decision).toEqual({ decision: "edit", edited_args: { ...ARGS, title: "Edited title" } });
});
