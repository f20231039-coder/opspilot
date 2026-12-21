import type { Citation } from "./api";

export type StepLabel = { title: string; who: string; server?: string };

// Plain-English names for the graph's nodes (src/opspilot/agents/graph.py). Routing steps are hidden.
const LABELS: Record<string, StepLabel> = {
  input_guard: { title: "Checked the ticket is safe", who: "Guard" },
  triage: { title: "Sorted the ticket", who: "Triage" },
  knowledge: { title: "Read the docs", who: "Docs agent", server: "versioned-knowledge (MCP)" },
  data: { title: "Looked at company data", who: "Data agent", server: "company-data (MCP)" },
  action: { title: "Proposed a fix", who: "Action agent", server: "GitHub (MCP)" },
  policy_check: { title: "Checked the action is allowed", who: "Policy" },
  approval: { title: "Waiting for you", who: "You" },
  execute_tool: { title: "Carried out the approved action", who: "Action agent", server: "GitHub (MCP)" },
  rejected: { title: "Action rejected", who: "You" },
  synthesize: { title: "Wrote the answer", who: "Writer" },
  abstain: { title: "Declined to guess", who: "Writer" },
  grounding_check: { title: "Checked the answer against its sources", who: "Checker" },
};

export function stepLabel(node: string): StepLabel | null {
  return LABELS[node] ?? null;
}

export function sourceTag(c: Citation): string {
  if (c.status === "current") return "Current";
  if (c.status === "withdrawn") return "Withdrawn";
  return c.status_note || "Replaced in a newer version";
}
