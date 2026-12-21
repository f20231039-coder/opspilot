import { describe, expect, it } from "vitest";

import type { RunEvent } from "./api";
import { applyEvent, EMPTY } from "./run";

const done = (data: Record<string, unknown>): RunEvent =>
  ({ id: 2, event: "done", data: { answer: "a", citations: [], notes: [], ...data } }) as RunEvent;

describe("applyEvent", () => {
  it("keeps the run's time, model, tokens and cost from the done event", () => {
    const v = applyEvent(EMPTY, done({ elapsed_s: 4.2, model: "m", tokens: { input: 10, output: 2 }, cost_usd: 0 }));
    expect(v.meta).toEqual({ elapsedS: 4.2, model: "m", tokens: { input: 10, output: 2 }, costUsd: 0 });
    expect(v.status).toBe("done");
  });

  it("leaves meta empty when a done event has no run details", () => {
    expect(applyEvent(EMPTY, done({})).meta).toBeNull();
  });

  it("appends a step even without a time or summary (older recordings)", () => {
    const v = applyEvent(EMPTY, { id: 1, event: "node", data: { node: "triage" } });
    expect(v.steps).toEqual([{ node: "triage" }]);
  });

  it("keeps a step's time and summary", () => {
    const v = applyEvent(EMPTY, { id: 1, event: "node", data: { node: "data", t: 1.5, summary: "3 rows returned" } });
    expect(v.steps[0]).toMatchObject({ t: 1.5, summary: "3 rows returned" });
  });

  it("ignores an event it has already seen", () => {
    const once = applyEvent(EMPTY, { id: 1, event: "node", data: { node: "triage" } });
    expect(applyEvent(once, { id: 1, event: "node", data: { node: "triage" } })).toBe(once);
  });
});
