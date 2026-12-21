import type { Step } from "@/lib/run";
import { stepLabel } from "@/lib/steps";

export type TrackerState = "running" | "waiting" | "done" | "failed";

/** The agents' steps as a vertical checklist: done (cream tick), working now, waiting for you (sand). */
export function StepTracker({ steps, state }: { steps: Step[]; state: TrackerState }) {
  const items = steps
    .map((s) => ({ s, label: stepLabel(s.node) }))
    .filter((x): x is { s: Step; label: NonNullable<ReturnType<typeof stepLabel>> } => x.label !== null);
  return (
    <ol aria-label="Agent steps" className="relative space-y-4">
      {items.map(({ s, label }, i) => {
        const last = i === items.length - 1;
        const flagged = s.node === "input_guard" && (s.summary ?? "").startsWith("Flagged");
        const now = last && state === "running";
        return (
          <li key={`${s.node}-${i}`} className="grid grid-cols-[28px_1fr] gap-x-3" data-state={flagged ? "flagged" : now ? "now" : "done"}>
            <span aria-hidden className={`mt-0.5 grid size-6 place-items-center rounded-full text-[12px] font-bold ${
              flagged ? "bg-cream text-ink" : now ? "bg-sand text-ink motion-safe:animate-pulse" : "bg-cream text-ink"}`}>
              {flagged ? "!" : now ? "" : "✓"}
            </span>
            <div>
              <b className="font-heading text-[15px] text-cream">{label.title}</b>
              <span className="ml-2 font-mono text-[12px] text-win-muted">{label.who}</span>
              {s.summary ? <div className="text-[13px] text-win-muted">{s.summary}</div> : null}
            </div>
          </li>
        );
      })}
      {state === "waiting" ? (
        <li className="grid grid-cols-[28px_1fr] gap-x-3" data-state="waiting">
          <span aria-hidden className="mt-0.5 grid size-6 place-items-center rounded-full bg-sand text-[11px] font-bold text-ink">II</span>
          <div>
            <b className="font-heading text-[15px] text-sand">Waiting for you</b>
            <span className="ml-2 font-mono text-[12px] text-win-muted">You</span>
            <div className="text-[13px] text-win-muted">Nothing happens until you decide.</div>
          </div>
        </li>
      ) : null}
    </ol>
  );
}
