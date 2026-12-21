import type { Step } from "@/lib/run";
import { stepLabel } from "@/lib/steps";

/** The engineer's view: every graph node (routing included), the MCP server it called, and its time. */
export function Trace({ steps }: { steps: Step[] }) {
  const total = Math.max(...steps.map((s) => s.t ?? 0), 0.01);
  return (
    <ol aria-label="Run trace" className="space-y-1 rounded-xl bg-[#2f2722] p-4 font-mono text-[12px] text-cream">
      <li className="mb-2 text-win-muted">Run trace · each graph step, what it called, and when it finished</li>
      {steps.map((s, i) => {
        const prev = i === 0 ? 0 : steps[i - 1].t ?? 0;
        const took = Math.max((s.t ?? prev) - prev, 0);
        const server = stepLabel(s.node)?.server;
        return (
          <li key={i} className="grid grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_56px] items-center gap-3">
            <span className="truncate">{s.node}{server ? <span className="text-win-muted"> · {server}</span> : null}</span>
            <span className="relative h-2 rounded bg-win-card">
              <i className="absolute top-0 h-2 rounded bg-sand" style={{ left: `${(prev / total) * 100}%`, width: `${Math.max((took / total) * 100, 1)}%` }} />
            </span>
            <span className="text-right text-win-muted">{s.t === undefined ? "" : `${took.toFixed(1)} s`}</span>
          </li>
        );
      })}
    </ol>
  );
}
