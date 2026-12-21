"use client";

import { useState } from "react";

import type { RunView as View } from "@/lib/run";

import { Answer } from "./answer";
import { ApprovalCard } from "./approval-card";
import { FlaggedNote } from "./flagged-note";
import { StepTracker, type TrackerState } from "./step-tracker";
import { Trace } from "./trace";

/** The right-hand side of the app window: ticket, steps, then the approval card or the answer. */
export function RunView({ view, ticket, onDecide, canReject, busy = false }: {
  view: View; ticket: string; onDecide?: (d: "approve" | "reject") => void; canReject: boolean; busy?: boolean;
}) {
  const [details, setDetails] = useState(false);
  const flagged = view.steps.some((s) => s.node === "input_guard" && (s.summary ?? "").startsWith("Flagged"));
  const state: TrackerState = view.status === "waiting" ? "waiting" : view.status === "done" ? "done"
    : view.status === "failed" ? "failed" : "running";
  const usedData = view.steps.some((s) => s.node === "data" && (s.summary ?? "").includes("rows returned"));
  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-win-line bg-win-card p-3 text-[14px] text-cream">
        <small className="block font-mono text-[12px] text-win-muted">Ticket</small>{ticket}
      </div>
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <StepTracker steps={view.steps} state={state} />
        <div className="space-y-3" aria-live="polite">
          {flagged && view.status !== "running" ? <FlaggedNote /> : null}
          {view.approval && onDecide ? (
            <ApprovalCard proposal={view.approval.proposal} onDecide={onDecide} canReject={canReject} busy={busy} />
          ) : null}
          {view.status === "done" ? (
            <Answer answer={view.answer ?? ""} citations={view.citations} notes={view.notes} usedData={usedData} />
          ) : null}
          {view.status === "running" ? <p className="text-[14px] text-win-muted">The agents are working…</p> : null}
          {view.status !== "failed" && view.error ? <p role="alert" className="text-[14px] text-cream">{view.error}</p> : null}
          {view.status === "failed" ? <p role="alert" className="text-[14px] text-cream">The run failed: {view.error}</p> : null}
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-win-line pt-3 text-[12px] text-win-muted">
        <span>
          {view.meta
            ? `${view.meta.model} · ${view.steps.length} steps · ${view.meta.elapsedS.toFixed(1)} s · ${
                view.meta.costUsd > 0 ? `$${view.meta.costUsd.toFixed(4)}` : "free tier"}`
            : `${view.steps.length} steps`}
        </span>
        <button type="button" className="text-cream underline underline-offset-2" aria-expanded={details}
          onClick={() => setDetails((d) => !d)}>{details ? "Hide technical details" : "Show technical details"}</button>
      </div>
      {details ? <Trace steps={view.steps} /> : null}
    </div>
  );
}
