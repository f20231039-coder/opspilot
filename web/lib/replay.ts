import type { RunEvent } from "./api";

// A run recorded by `python -m opspilot.demo.record` (src/opspilot/demo/record.py) and served from /runs.
export type RunKind = "answer" | "approval" | "flagged";
export type RecordedRun = {
  id: string; title: string; subtitle: string; tenant: string; user: string; ticket: string; as_of: string | null;
  kind: RunKind; recorded_at: string; events: RunEvent[];
  branches: { approve: RunEvent[]; reject?: RunEvent[] } | null;
};
export type RunSummary = Pick<RecordedRun, "id" | "title" | "subtitle" | "tenant"> & { kind?: RunKind };

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText} for ${path}`);
  return (await res.json()) as T;
}

export const loadIndex = () => getJson<RunSummary[]>("/runs/index.json");
export const loadRun = (id: string) => getJson<RecordedRun>(`/runs/${encodeURIComponent(id)}.json`);
