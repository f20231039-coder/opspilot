import type { Citation, DoneData, NodeData, Proposal, RunEvent } from "./api";

export type Step = Omit<NodeData, "summary"> & { summary?: string | null };
export type RunMeta = { elapsedS: number; model: string; tokens: { input: number; output: number }; costUsd: number };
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
  meta: RunMeta | null;
};

export const EMPTY: RunView = {
  runId: null, status: "idle", steps: [], lastId: 0, approval: null, answer: null, citations: [], notes: [], error: null, meta: null,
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
      return {
        ...next, status: "done", approval: null, answer: e.data.answer, citations: e.data.citations ?? [],
        notes: e.data.notes ?? [], meta: metaOf(e.data),
      };
    case "error":
      return { ...next, status: "failed", approval: null, error: e.data.message };
  }
}

function metaOf(d: DoneData): RunMeta | null {
  if (d.elapsed_s === undefined || d.model === undefined) return null;
  return { elapsedS: d.elapsed_s, model: d.model, tokens: d.tokens ?? { input: 0, output: 0 }, costUsd: d.cost_usd ?? 0 };
}
