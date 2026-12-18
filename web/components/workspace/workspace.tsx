"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { atLeast, decide, followRun, startRun, TENANTS, type Decision } from "@/lib/api";
import { applyEvent, EMPTY, type RunView } from "@/lib/run";

import { ApprovalCard } from "./approval-card";
import { Sources } from "./sources";
import { Trace } from "./trace";

const SUGGESTED: Record<string, string> = {
  tenant_a: "Checkout fails with a validation error after the Pydantic upgrade. What changed, and how many errors since the last deploy?",
  tenant_b: "How many merchants are overdue for KYC review, and how often must high-risk customers be re-reviewed?",
};

export function Workspace() {
  const [tenantId, setTenantId] = useState(TENANTS[0].id);
  const tenant = TENANTS.find((t) => t.id === tenantId) ?? TENANTS[0];
  const [userId, setUserId] = useState(tenant.users[1].id);
  const user = tenant.users.find((u) => u.id === userId) ?? tenant.users[0];
  const [asOf, setAsOf] = useState("");
  const [ticket, setTicket] = useState("");
  const [view, setView] = useState<RunView>(EMPTY);
  const [busy, setBusy] = useState(false);
  const viewRef = useRef(view);
  // Controls stay disabled until React has hydrated, so nothing typed or picked before then is lost.
  const [ready, setReady] = useState(false);
  useEffect(() => setReady(true), []);

  const update = (fn: (v: RunView) => RunView) => {
    viewRef.current = fn(viewRef.current);
    setView(viewRef.current);
  };

  async function follow(runId: string, owner: string) {
    try {
      await followRun(owner, runId, viewRef.current.lastId, (e) => update((v) => applyEvent(v, e)));
    } catch (err) {
      update((v) => ({ ...v, status: "failed", error: String(err) }));
    }
  }

  async function run() {
    setBusy(true);
    update(() => ({ ...EMPTY, status: "running" }));
    try {
      const runId = await startRun(user.id, ticket.trim(), asOf.trim() || null);
      update((v) => ({ ...v, runId }));
      await follow(runId, user.id);
    } catch (err) {
      update((v) => ({ ...v, status: "failed", error: String(err) }));
    } finally {
      setBusy(false);
    }
  }

  async function onDecide(d: Decision) {
    const { approval, runId } = viewRef.current;
    if (!approval || !runId) return;
    setBusy(true);
    try {
      await decide(user.id, approval.proposal.id, d);
      update((v) => ({ ...v, status: "running", approval: null }));
      await follow(runId, user.id);
    } catch (err) {
      update((v) => ({ ...v, error: String(err) }));
    } finally {
      setBusy(false);
    }
  }

  function switchTenant(id: string) {
    const next = TENANTS.find((t) => t.id === id) ?? TENANTS[0];
    setTenantId(next.id);
    setUserId(next.users[1].id);
    update(() => EMPTY);
  }

  const canRun = atLeast(user.role, "operator");
  return (
    <fieldset disabled={!ready} data-ready={ready || undefined}
              className="mx-auto flex min-h-screen w-full max-w-6xl min-w-0 flex-col gap-4 p-4 md:p-6">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-3 border-b pb-4">
        <h1 className="text-lg font-semibold tracking-tight">OpsPilot</h1>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-zinc-600">Organisation</span>
          <select aria-label="Organisation" value={tenant.id} onChange={(e) => switchTenant(e.target.value)}
                  className="rounded border bg-white px-2 py-1">
            {TENANTS.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-zinc-600">User</span>
          <select aria-label="User" value={user.id} onChange={(e) => setUserId(e.target.value)}
                  className="rounded border bg-white px-2 py-1 font-mono">
            {tenant.users.map((u) => <option key={u.id} value={u.id}>{u.id} ({u.role})</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-zinc-600">As of</span>
          <Input aria-label="As of" value={asOf} onChange={(e) => setAsOf(e.target.value)} placeholder="latest"
                 className="h-8 w-36 font-mono" />
        </label>
      </header>

      <main className="grid flex-1 gap-6 md:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-4">
          <div className="space-y-2">
            <Textarea aria-label="Ticket" value={ticket} onChange={(e) => setTicket(e.target.value)} rows={4}
                      placeholder="Ask a question or paste a ticket…" />
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={run} disabled={!canRun || busy || !ticket.trim()}>Run</Button>
              {!canRun && <span className="text-sm text-zinc-600">Viewers can read but not start runs.</span>}
              {canRun && !ticket && (
                <button type="button" className="text-left text-sm text-zinc-500 underline-offset-2 hover:underline"
                        onClick={() => setTicket(SUGGESTED[tenant.id])}>Try: {SUGGESTED[tenant.id]}</button>
              )}
            </div>
          </div>

          {view.status === "waiting" && view.approval && (
            <ApprovalCard key={view.approval.proposal.id} proposal={view.approval.proposal} argsHash={view.approval.argsHash}
                          canDecide={atLeast(user.role, "approver")} busy={busy} onDecide={onDecide} />
          )}
          {view.error && <p role="alert" className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{view.error}</p>}
          {view.answer !== null && (
            <section aria-label="Answer" className="space-y-2 rounded-lg border p-4">
              <h2 className="text-sm font-semibold text-zinc-700">Answer</h2>
              <p className="whitespace-pre-wrap text-sm leading-relaxed">{view.answer}</p>
              {view.notes.length > 0 && (
                <ul className="list-disc pl-5 text-xs text-zinc-600">{view.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
              )}
            </section>
          )}
        </div>
        <aside className="space-y-6">
          <Trace view={view} />
          <Sources citations={view.citations} />
        </aside>
      </main>
    </fieldset>
  );
}
