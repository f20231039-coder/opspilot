import type { RunSummary } from "@/lib/replay";

export type TicketStatus = "new" | "working" | "waiting" | "answered" | "flagged" | "failed";

const STATUS: Record<TicketStatus, { text: string; cls: string }> = {
  new: { text: "New", cls: "border border-win-line text-win-muted" },
  working: { text: "Agents working", cls: "border border-sand text-sand" },
  waiting: { text: "Waiting for you", cls: "bg-sand text-ink" },
  answered: { text: "Answered", cls: "border border-win-line text-cream" },
  flagged: { text: "Flagged: attack detected", cls: "bg-cream text-ink" },
  failed: { text: "Run failed", cls: "border border-cream text-cream" },
};

export function Inbox({ runs, selected, statuses, onPick }: {
  runs: RunSummary[]; selected: string | null; statuses: Record<string, TicketStatus>; onPick: (id: string) => void;
}) {
  return (
    <div className="border-win-line md:border-r">
      <div className="px-4 pt-3 pb-2 font-mono text-[12px] uppercase tracking-wide text-win-muted">Tickets</div>
      <ul aria-label="Tickets">
        {runs.map((r) => {
          const st = STATUS[statuses[r.id] ?? "new"];
          const on = r.id === selected;
          return (
            <li key={r.id}>
              <button type="button" onClick={() => onPick(r.id)} aria-current={on ? "true" : undefined}
                className={`block w-full border-t border-win-line px-4 py-3 text-left transition-colors hover:bg-win-raised ${
                  on ? "bg-win-raised shadow-[inset_3px_0_0_var(--sand)]" : ""}`}>
                <span className="block font-heading text-[15px] font-semibold text-cream">{r.title}</span>
                <span className="block text-[13px] text-win-muted">{r.subtitle}</span>
                <span className={`mt-2 inline-block rounded-md px-2 py-0.5 font-mono text-[12px] uppercase tracking-wide ${st.cls}`}>{st.text}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
