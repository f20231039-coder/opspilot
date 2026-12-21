"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { RunEvent } from "@/lib/api";
import { playEvents, type Playback } from "@/lib/player";
import { loadIndex, loadRun, type RecordedRun, type RunSummary } from "@/lib/replay";
import { applyEvent, EMPTY, type RunView as View } from "@/lib/run";

import { Inbox, type TicketStatus } from "./inbox";
import { RunView } from "./run-view";

const reducedMotion = () =>
  typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function statusOf(view: View, run: RecordedRun): TicketStatus {
  if (view.status === "waiting") return "waiting";
  if (view.status === "failed") return "failed";
  if (view.status === "done") return run.kind === "flagged" ? "flagged" : "answered";
  return "working";
}

export function HowTo({ step }: { step: 1 | 2 | 3 }) {
  const items = ["Pick a ticket", "Watch the agents work", "Approve or reject"];
  return (
    <ol aria-label="How to use this demo" className="inline-flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border border-page-line bg-white px-4 py-2.5 text-[14px]">
      {items.map((text, i) => (
        <li key={text} className="flex items-center gap-2" aria-current={i + 1 === step ? "step" : undefined}>
          <b className={`grid size-6 place-items-center rounded-full text-[12px] ${i + 1 <= step ? "bg-ink text-cream" : "bg-page-line text-ink"}`}>{i + 1}</b>
          <span className={i + 1 === step ? "font-semibold" : "text-page-muted"}>{text}</span>
          {i < 2 ? <span aria-hidden className="text-page-muted">→</span> : null}
        </li>
      ))}
    </ol>
  );
}

/** The product in a window: recorded runs replayed through the same view the live API feeds. */
export function Demo() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [run, setRun] = useState<RecordedRun | null>(null);
  const [view, setView] = useState<View>(EMPTY);
  const [statuses, setStatuses] = useState<Record<string, TicketStatus>>({});
  const playback = useRef<Playback | null>(null);
  const viewRef = useRef<View>(EMPTY);
  const cache = useRef(new Map<string, RecordedRun>());
  const latest = useRef<string | null>(null); // the ticket picked last; a slower load for an older pick is dropped

  useEffect(() => {
    loadIndex().then(setRuns).catch((e) => setLoadError(String(e)));
    return () => playback.current?.cancel();
  }, []);

  const play = useCallback((events: RunEvent[], r: RecordedRun) => {
    playback.current?.cancel();
    const p = playEvents(events, (e) => {
      viewRef.current = applyEvent(viewRef.current, e);
      setView(viewRef.current);
      setStatuses((s) => ({ ...s, [r.id]: statusOf(viewRef.current, r) }));
    }, { instant: reducedMotion() });
    playback.current = p;
  }, []);

  const pick = useCallback(async (id: string) => {
    playback.current?.cancel();
    playback.current = null;
    setSelected(id);
    latest.current = id;
    viewRef.current = { ...EMPTY, status: "running" };
    setView(viewRef.current);
    setStatuses((s) => ({ ...s, [id]: "working" }));
    try {
      const r = cache.current.get(id) ?? (await loadRun(id));
      cache.current.set(id, r);
      if (latest.current !== id) return;
      setRun(r);
      play(r.events, r);
    } catch (e) {
      if (latest.current !== id) return;
      viewRef.current = { ...EMPTY, status: "failed", error: String(e) };
      setView(viewRef.current);
      setStatuses((s) => ({ ...s, [id]: "failed" }));
    }
  }, [play]);

  const decide = useCallback((d: "approve" | "reject") => {
    if (!run?.branches) return;
    const branch = d === "approve" ? run.branches.approve : run.branches.reject;
    if (!branch) return;
    viewRef.current = { ...viewRef.current, status: "running", approval: null };
    setView(viewRef.current);
    setStatuses((s) => ({ ...s, [run.id]: "working" }));
    play(branch, run);
  }, [play, run]);

  const step: 1 | 2 | 3 = !selected ? 1 : view.status === "waiting" || view.status === "done" ? 3 : 2;
  const current = run && run.id === selected ? run : null;

  return (
    <div data-demo-ready={runs ? "" : undefined} className="space-y-5">
      <HowTo step={step} />
      <div className="overflow-hidden rounded-2xl bg-win text-cream shadow-[0_28px_60px_-28px_rgba(36,28,23,0.55)]">
        <div className="flex items-center justify-between gap-3 border-b border-win-line px-4 py-2.5 font-mono text-[12px] text-win-muted">
          <span>Orbit Labs · Kestrel Pay · ops inbox</span><span>Replaying real recorded runs</span>
        </div>
        <div className="grid md:grid-cols-[minmax(0,300px)_minmax(0,1fr)]">
          {runs ? <Inbox runs={runs} selected={selected} statuses={statuses} onPick={pick} />
            : <p className="p-4 text-[14px] text-win-muted">{loadError ? `Could not load the recorded runs: ${loadError}` : "Loading…"}</p>}
          <div className="min-h-[420px] p-4 md:p-5">
            {current ? (
              <RunView view={view} ticket={current.ticket} onDecide={decide}
                canReject={Boolean(current.branches?.reject)} />
            ) : selected ? (
              <p className="text-[14px] text-win-muted">{view.status === "failed" ? view.error : "Loading the run…"}</p>
            ) : (
              <div className="grid h-full min-h-[380px] place-items-center text-center">
                <div>
                  <div aria-hidden className="text-[30px]">←</div>
                  <b className="font-heading text-[17px] text-cream">Pick a ticket to start</b>
                  <p className="text-[14px] text-win-muted">The agents will work through it step by step.</p>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
