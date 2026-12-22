// Client for the OpsPilot API. Requests go to /api/*, which next.config.ts rewrites to the FastAPI
// server (OPSPILOT_API_URL), so the browser never needs CORS. The demo user is sent as X-Demo-User.

export type Role = "viewer" | "operator" | "approver" | "admin";
export type DemoUser = { id: string; role: Role };
export type Tenant = { id: string; name: string; users: DemoUser[] };

// Mirrors configs/tenants.yaml (demo users stand in for real sign-in).
export const TENANTS: Tenant[] = [
  {
    id: "tenant_a", name: "Orbit Labs",
    users: (["viewer", "operator", "approver", "admin"] as Role[]).map((role) => ({ id: `orbit-${role}`, role })),
  },
  {
    id: "tenant_b", name: "Kestrel Pay",
    users: (["viewer", "operator", "approver", "admin"] as Role[]).map((role) => ({ id: `kestrel-${role}`, role })),
  },
];

const ORDER: Role[] = ["viewer", "operator", "approver", "admin"];
export const atLeast = (role: Role, minimum: Role) => ORDER.indexOf(role) >= ORDER.indexOf(minimum);

export type DocStatus = "current" | "deprecated" | "superseded" | "removed" | "withdrawn";
export type Citation = {
  doc_id: string; title: string; version: string | null; section: string | null; url: string;
  issue_date: string | null; status: DocStatus; status_note: string | null;
};
export type Proposal = { id: string; tool: string; args: Record<string, unknown>; reason?: string; evidence_refs?: string[] };
export type NodeData = { node: string; tool?: string; ok?: boolean; proposed?: string; t?: number; summary?: string | null };
export type DoneData = {
  answer: string; citations: Citation[]; grounded?: boolean | null; notes: string[]; abstain_reason?: string | null;
  // run details (added 2026-12; older recordings lack them)
  elapsed_s?: number; model?: string; tokens?: { input: number; output: number }; cost_usd?: number;
};
export type RunEvent =
  | { id: number; event: "node"; data: NodeData }
  | { id: number; event: "interrupt"; data: { proposal: Proposal; args_hash: string; requested_by?: string } }
  | { id: number; event: "done"; data: DoneData }
  | { id: number; event: "error"; data: { message: string } };

export type Decision =
  | { decision: "approve"; args_hash: string }
  | { decision: "edit"; edited_args: Record<string, unknown> }
  | { decision: "reject" };

/** The API's own explanation (FastAPI's {"detail": "..."}), when it gives one in words. */
function detailOf(body: string): string | null {
  try {
    const detail = (JSON.parse(body) as { detail?: unknown }).detail;
    return typeof detail === "string" ? detail : null;
  } catch {
    return null;
  }
}

async function call(path: string, user: string, init: RequestInit = {}): Promise<Response> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "content-type": "application/json", "x-demo-user": user, ...(init.headers ?? {}) },
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(detailOf(body) ?? `${res.status} ${res.statusText}${body ? `: ${body.slice(0, 200)}` : ""}`);
  }
  return res;
}

export async function startRun(user: string, ticket: string, asOf: string | null): Promise<string> {
  const res = await call("/runs", user, { method: "POST", body: JSON.stringify(asOf ? { ticket, as_of: asOf } : { ticket }) });
  return ((await res.json()) as { run_id: string }).run_id;
}

export async function decide(user: string, proposalId: string, decision: Decision): Promise<void> {
  await call(`/approvals/${encodeURIComponent(proposalId)}`, user, { method: "POST", body: JSON.stringify(decision) });
}

/** Parse server-sent event frames ("id:", "event:", "data:" lines, blank line between frames). */
export function parseFrames(text: string): RunEvent[] {
  return text
    .split(/\r?\n\r?\n/)
    .map((frame) => {
      const fields: Record<string, string> = {};
      for (const line of frame.split(/\r?\n/)) {
        const i = line.indexOf(":");
        if (i > 0) fields[line.slice(0, i)] = (fields[line.slice(0, i)] ?? "") + line.slice(i + 1).trimStart();
      }
      return fields.event && fields.data
        ? ({ id: Number(fields.id ?? 0), event: fields.event, data: JSON.parse(fields.data) } as RunEvent)
        : null;
    })
    .filter((e): e is RunEvent => e !== null);
}

/** Follow a run's events from `after`; the server closes the stream once the run pauses or ends. */
export async function followRun(user: string, runId: string, after: number, onEvent: (e: RunEvent) => void,
                                signal?: AbortSignal): Promise<void> {
  const res = await call(`/runs/${encodeURIComponent(runId)}/events?after=${after}`, user,
    { headers: { accept: "text/event-stream" }, signal });
  const reader = res.body?.getReader();
  if (!reader) return;
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
    const cut = buffer.lastIndexOf("\n\n");
    if (cut >= 0) {
      parseFrames(buffer.slice(0, cut)).forEach(onEvent);
      buffer = buffer.slice(cut + 2);
    }
    if (done) break;
  }
  parseFrames(buffer).forEach(onEvent);
}

/** True when the local API answers within `timeoutMs`; the hosted site has no API, so this is false there. */
export async function health(timeoutMs = 1500): Promise<boolean> {
  if (process.env.NEXT_PUBLIC_LIVE_API === "off") return false; // hosted build: replay only
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), timeoutMs);
  try {
    const res = await fetch("/api/health", { signal: abort.signal });
    return res.ok && ((await res.json()) as { ok?: boolean }).ok === true;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}
