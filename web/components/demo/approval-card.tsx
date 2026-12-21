import type { Proposal } from "@/lib/api";

export function describeAction(p: Proposal): string {
  if (p.tool === "github.issue_write") {
    const repo = typeof p.args.repo === "string" ? p.args.repo : "the sandbox repo";
    return `Open a GitHub issue in ${repo}.`;
  }
  return `Run ${p.tool}.`;
}

/** What the agent wants to do, the exact arguments it will use, and the two buttons. */
export function ApprovalCard({ proposal, onDecide, canReject, busy = false }: {
  proposal: Proposal; onDecide: (d: "approve" | "reject") => void; canReject: boolean; busy?: boolean;
}) {
  return (
    <section aria-label="Approve this action?" className="rounded-xl border-[1.5px] border-sand bg-win-raised p-4">
      <h4 className="font-heading text-[17px] font-bold text-cream">Approve this action?</h4>
      <p className="mt-1 text-[14px] text-cream">{describeAction(proposal)} Nothing happens until you decide.</p>
      <pre aria-label="Arguments" className="mt-3 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-win-line bg-win-card p-3 font-mono text-[12px] text-cream">
        {JSON.stringify(proposal.args, null, 2)}
      </pre>
      <div className="mt-3 flex gap-2">
        <button type="button" disabled={busy} onClick={() => onDecide("approve")}
          className="rounded-lg bg-cream px-4 py-2 text-[14px] font-semibold text-ink disabled:opacity-60">Approve</button>
        {canReject ? (
          <button type="button" disabled={busy} onClick={() => onDecide("reject")}
            className="rounded-lg border border-win-line px-4 py-2 text-[14px] font-semibold text-cream disabled:opacity-60">Reject</button>
        ) : null}
      </div>
    </section>
  );
}
