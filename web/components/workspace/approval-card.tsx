"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { Decision, Proposal } from "@/lib/api";

type Props = { proposal: Proposal; argsHash: string; canDecide: boolean; busy: boolean; onDecide: (d: Decision) => void };

/** The approval card: what will run, with its arguments editable. "Approve" covers exactly the shown
 *  arguments (their hash is sent); changed arguments can only go as "Edit & approve". */
export function ApprovalCard({ proposal, argsHash, canDecide, busy, onDecide }: Props) {
  const shown = JSON.stringify(proposal.args, null, 2);
  const [text, setText] = useState(shown);
  let edited: Record<string, unknown> | null = null;
  let invalid = false;
  try {
    const parsed: unknown = JSON.parse(text);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) edited = parsed as Record<string, unknown>;
    else invalid = true;
  } catch {
    invalid = true;
  }
  const changed = text.trim() !== shown.trim();

  return (
    <section aria-label="Approval needed" className="space-y-3 rounded-lg border border-amber-300 bg-amber-50/60 p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold">Approval needed</h2>
        <span className="rounded bg-red-50 px-1.5 py-0.5 text-xs font-medium text-red-800 ring-1 ring-inset ring-red-600/20">write</span>
      </div>
      <p className="text-sm">
        <span className="font-mono">{proposal.tool}</span>
        {proposal.reason && <span className="text-zinc-600"> — {proposal.reason}</span>}
      </p>
      <label className="block space-y-1 text-sm">
        <span className="text-zinc-700">Arguments</span>
        <Textarea
          aria-label="Arguments" value={text} onChange={(e) => setText(e.target.value)} readOnly={!canDecide}
          rows={8} className="font-mono text-xs" aria-invalid={invalid}
        />
      </label>
      {invalid && <p className="text-xs text-red-700">The arguments must be a JSON object.</p>}
      <p className="font-mono text-xs text-zinc-500">args hash {argsHash.slice(0, 16)}…</p>
      {canDecide ? (
        <div className="flex flex-wrap gap-2">
          <Button disabled={busy || changed} onClick={() => onDecide({ decision: "approve", args_hash: argsHash })}>Approve</Button>
          <Button variant="secondary" disabled={busy || !changed || invalid || !edited}
                  onClick={() => edited && onDecide({ decision: "edit", edited_args: edited })}>Edit &amp; approve</Button>
          <Button variant="outline" disabled={busy} onClick={() => onDecide({ decision: "reject" })}>Reject</Button>
        </div>
      ) : (
        <p className="text-sm text-zinc-600">Waiting for an approver. Switch to an approver to decide.</p>
      )}
    </section>
  );
}
