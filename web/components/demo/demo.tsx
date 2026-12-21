"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { decide as sendDecision, followRun, health, startRun, TENANTS, type RunEvent } from "@/lib/api";
import { playEvents, type Playback } from "@/lib/player";
import { loadIndex, loadRun, type RecordedRun, type RunSummary } from "@/lib/replay";
import { applyEvent, EMPTY, type RunView as View } from "@/lib/run";

import { Inbox, type TicketStatus } from "./inbox";
import { LiveControls, tenantOf, type LiveSettings } from "./live-controls";
import { RunView } from "./run-view";

const reducedMotion = () =>
  typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function statusOf(view: View, run: RecordedRun): TicketStatus {
  if (view.status === "waiting") return "waiting";
  if (view.status === "failed") return "failed";
  if (view.status === "done") return run.kind === "flagged" ? "flagged" : "answered";
  return "working";
}

const noRuns = (apiUp: boolean) =>
  apiUp ? "Recorded runs are coming soon. Your local API is running: switch on Run live to try a ticket."
    : "Recorded runs are coming soon. Run OpsPilot locally to try tickets live.";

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
  const [ticketText, setTicketText] = useState("");
  const [apiUp, setApiUp] = useState(false);
  const [live, setLive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [settings, setSettings] = useState<LiveSettings>({ userId: "orbit-operator", asOf: "", ticket: "" });
  const liveRun = useRef<{ runId: string; owner: string; key: string } | null>(null);
  const liveStream = useRef<AbortController | null>(null); // the live run being followed; aborted when the user moves on

  const stopLive = useCallback(() => {
    liveStream.current?.abort();
    liveStream.current = null;
  }, []);
  const newStream = useCallback(() => {
    stopLive();
    liveStream.current = new AbortController();
    return liveStream.current.signal;
  }, [stopLive]);

  useEffect(() => {
    loadIndex().then(setRuns).catch((e) => setLoadError(String(e)));
    health().then(setApiUp);
    return () => {
      playback.current?.cancel();
      liveStream.current?.abort();
    };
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
    stopLive();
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
  }, [play, stopLive]);

  const decide = useCallback((d: "approve" | "reject") => {
    if (!run?.branches) return;
    const branch = d === "approve" ? run.branches.approve : run.branches.reject;
    if (!branch) return;
    viewRef.current = { ...viewRef.current, status: "running", approval: null };
    setView(viewRef.current);
    setStatuses((s) => ({ ...s, [run.id]: "working" }));
    play(branch, run);
  }, [play, run]);

  const apply = useCallback((key: string, kind: string) => (e: RunEvent) => {
    if (latest.current !== key) return; // a run the user has left
    viewRef.current = applyEvent(viewRef.current, e);
    setView(viewRef.current);
    setStatuses((s) => ({ ...s, [key]: statusOf(viewRef.current, { kind } as RecordedRun) }));
  }, []);

  const fail = useCallback((key: string, err: unknown) => {
    if (latest.current !== key || (err instanceof DOMException && err.name === "AbortError")) return;
    viewRef.current = { ...viewRef.current, status: "failed", approval: null, error: String(err) };
    setView(viewRef.current);
    setStatuses((s) => ({ ...s, [key]: "failed" }));
  }, []);

  const runLive = useCallback(async (key: string, text: string, userId: string, asOf: string) => {
    const signal = newStream();
    playback.current?.cancel();
    latest.current = key;
    setSelected(key);
    setTicketText(text);
    setRun(null);
    viewRef.current = { ...EMPTY, status: "running" };
    setView(viewRef.current);
    setStatuses((s) => ({ ...s, [key]: "working" }));
    setBusy(true);
    try {
      const runId = await startRun(userId, text, asOf.trim() || null);
      liveRun.current = { runId, owner: userId, key };
      await followRun(userId, runId, 0, apply(key, "answer"), signal);
    } catch (e) {
      fail(key, e);
    } finally {
      setBusy(false);
    }
  }, [apply, fail, newStream]);

  const pickLive = useCallback(async (id: string) => {
    try {
      const r = cache.current.get(id) ?? (await loadRun(id));
      cache.current.set(id, r);
      // run as the chosen user when they belong to this ticket's company, else as that company's operator
      const userId = tenantOf(settings.userId) === r.tenant ? settings.userId
        : TENANTS.find((t) => t.id === r.tenant)?.users.find((u) => u.role === "operator")?.id ?? settings.userId;
      await runLive(id, r.ticket, userId, r.as_of ?? "");
    } catch (e) {
      fail(id, e);
    }
  }, [fail, runLive, settings.userId]);

  const decideLive = useCallback(async (d: "approve" | "reject") => {
    const lr = liveRun.current;
    const approval = viewRef.current.approval;
    if (!lr || !approval) return;
    setBusy(true);
    try {
      await sendDecision(settings.userId, approval.proposal.id,
        d === "approve" ? { decision: "approve", args_hash: approval.argsHash } : { decision: "reject" });
    } catch (e) {
      // the run is still paused on the server: keep the card so the right person can decide
      viewRef.current = { ...viewRef.current, error: `Your decision was not accepted: ${String(e)}` };
      setView(viewRef.current);
      setBusy(false);
      return;
    }
    try {
      viewRef.current = { ...viewRef.current, status: "running", approval: null, error: null };
      setView(viewRef.current);
      await followRun(lr.owner, lr.runId, viewRef.current.lastId, apply(lr.key, "answer"), newStream());
    } catch (e) {
      fail(lr.key, e);
    } finally {
      setBusy(false);
    }
  }, [apply, fail, newStream, settings.userId]);

  const step: 1 | 2 | 3 = !selected ? 1 : view.status === "waiting" || view.status === "done" ? 3 : 2;
  const current = run && run.id === selected ? run : null;
  const liveOn = apiUp && live;

  return (
    <div data-demo-ready={runs || loadError ? "" : undefined} className="space-y-5">
      <HowTo step={step} />
      {apiUp ? (
        <LiveControls live={live} onLive={setLive} settings={settings} onChange={setSettings} busy={busy}
          onRun={() => runLive("custom", settings.ticket.trim(), settings.userId, settings.asOf)} />
      ) : null}
      <div className="overflow-hidden rounded-2xl bg-win text-cream shadow-[0_28px_60px_-28px_rgba(36,28,23,0.55)]">
        <div className="flex items-center justify-between gap-3 border-b border-win-line px-4 py-2.5 font-mono text-[12px] text-win-muted">
          <span>Orbit Labs · Kestrel Pay · ops inbox</span><span>{liveOn ? "Live: running on your local API" : "Replaying real recorded runs"}</span>
        </div>
        <div className="grid md:grid-cols-[minmax(0,300px)_minmax(0,1fr)]">
          {runs?.length ? <Inbox runs={runs} selected={selected} statuses={statuses} onPick={liveOn ? pickLive : pick} />
            : <p className="p-4 text-[14px] text-win-muted">{runs || loadError ? noRuns(apiUp) : "Loading…"}</p>}
          <div className="min-h-[420px] p-4 md:p-5">
            {liveOn && selected && !current ? (
              <RunView view={view} ticket={ticketText} onDecide={decideLive} canReject busy={busy} />
            ) : current ? (
              <RunView view={view} ticket={current.ticket} onDecide={decide}
                canReject={Boolean(current.branches?.reject)} />
            ) : selected ? (
              <p className="text-[14px] text-win-muted">{view.status === "failed" ? view.error : "Loading the run…"}</p>
            ) : !runs?.length && !liveOn ? null : (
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
