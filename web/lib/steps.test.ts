import { describe, expect, it } from "vitest";

import type { Citation } from "./api";
import { sourceTag, stepLabel } from "./steps";

const cite = (status: Citation["status"], status_note: string | null = null): Citation =>
  ({ doc_id: "d", title: "t", version: "2.x", section: null, url: "u", issue_date: null, status, status_note });

describe("stepLabel", () => {
  it("names every graph step in plain words", () => {
    expect(stepLabel("input_guard")).toEqual({ title: "Checked the ticket is safe", who: "Guard" });
    expect(stepLabel("triage")).toEqual({ title: "Sorted the ticket", who: "Triage" });
    expect(stepLabel("knowledge")).toEqual({ title: "Read the docs", who: "Docs agent", server: "versioned-knowledge (MCP)" });
    expect(stepLabel("data")).toEqual({ title: "Looked at company data", who: "Data agent", server: "company-data (MCP)" });
    expect(stepLabel("action")).toEqual({ title: "Proposed a fix", who: "Action agent", server: "GitHub (MCP)" });
    expect(stepLabel("approval")?.title).toBe("Waiting for you");
    expect(stepLabel("execute_tool")?.title).toBe("Carried out the approved action");
    expect(stepLabel("policy_check")?.title).toBe("Checked the action is allowed");
    expect(stepLabel("grounding_check")?.title).toBe("Checked the answer against its sources");
    expect(stepLabel("synthesize")?.title).toBe("Wrote the answer");
    expect(stepLabel("abstain")?.title).toBe("Declined to guess");
    expect(stepLabel("rejected")?.title).toBe("Action rejected");
  });

  it("hides the supervisor's routing steps and unknown nodes", () => {
    expect(stepLabel("supervisor")).toBeNull();
    expect(stepLabel("something_new")).toBeNull();
  });
});

describe("sourceTag", () => {
  it("says whether a source is current or replaced", () => {
    expect(sourceTag(cite("current"))).toBe("Current");
    expect(sourceTag(cite("removed", "Replaced in v2"))).toBe("Replaced in v2");
    expect(sourceTag(cite("superseded"))).toBe("Replaced in a newer version");
    expect(sourceTag(cite("deprecated"))).toBe("Replaced in a newer version");
    expect(sourceTag(cite("withdrawn"))).toBe("Withdrawn");
  });
});
