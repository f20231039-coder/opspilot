import type { RunView } from "@/lib/run";

const LABEL: Record<string, string> = {
  input_guard: "input guard", triage: "triage", supervisor: "supervisor", knowledge: "knowledge", data: "data",
  action: "action", policy_check: "policy check", approval: "approval", execute_tool: "execute tool",
  rejected: "rejected", synthesize: "synthesize", grounding: "grounding check", abstain: "abstain",
};

export function Trace({ view }: { view: RunView }) {
  return (
    <section aria-labelledby="trace-h" className="space-y-2">
      <h2 id="trace-h" className="text-sm font-semibold text-zinc-700">Agent trace</h2>
      {view.steps.length === 0 ? (
        <p className="text-sm text-zinc-500">Steps appear here as the run moves through the agents.</p>
      ) : (
        <ol aria-label="Agent trace" className="space-y-1 text-sm">
          {view.steps.map((s, i) => (
            <li key={i} className="flex items-center justify-between gap-2 rounded px-2 py-1 odd:bg-zinc-50">
              <span>
                <span aria-hidden className={s.ok === false ? "text-red-600" : "text-emerald-600"}>{s.ok === false ? "✕" : "✓"}</span>{" "}
                {LABEL[s.node] ?? s.node}
              </span>
              {s.proposed && <span className="font-mono text-xs text-zinc-500">proposes {s.proposed}</span>}
            </li>
          ))}
          {view.status === "waiting" && (
            <li className="rounded px-2 py-1 text-amber-700"><span aria-hidden>⏸</span> waiting for approval</li>
          )}
        </ol>
      )}
    </section>
  );
}
