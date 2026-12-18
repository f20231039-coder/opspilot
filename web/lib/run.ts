import type { Citation, Proposal, RunEvent } from "./api";

export type Step = { node: string; tool?: string; ok?: boolean; proposed?: string };
export type RunView = {
  runId: string | null;
  status: "idle" | "running" | "waiting" | "done" | "failed";
  steps: Step[];
  lastId: number;
  approval: { proposal: Proposal; argsHash: string } | null;
  answer: string | null;
  citations: Citation[];
  notes: string[];
  error: string | null;
};

export const EMPTY: RunView = {
  runId: null, status: "idle", steps: [], lastId: 0, approval: null, answer: null, citations: [], notes: [], error: null,
};

export function applyEvent(view: RunView, e: RunEvent): RunView {
  if (e.id <= view.lastId) return view; // replayed frame
  const next = { ...view, lastId: e.id };
  switch (e.event) {
    case "node":
      return { ...next, steps: [...view.steps, e.data] };
    case "interrupt":
      return { ...next, status: "waiting", approval: { proposal: e.data.proposal, argsHash: e.data.args_hash } };
    case "done":
      return { ...next, status: "done", approval: null, answer: e.data.answer, citations: e.data.citations ?? [], notes: e.data.notes ?? [] };
    case "error":
      return { ...next, status: "failed", approval: null, error: e.data.message };
  }
}
