"use client";

import { atLeast, TENANTS, type DemoUser } from "@/lib/api";

export type LiveSettings = { userId: string; asOf: string; ticket: string };

export const allUsers: DemoUser[] = TENANTS.flatMap((t) => t.users);
export const userById = (id: string) => allUsers.find((u) => u.id === id) ?? allUsers[0];
export const tenantOf = (userId: string) => TENANTS.find((t) => t.users.some((u) => u.id === userId))?.id ?? TENANTS[0].id;

/** Shown only when the local API answers: run tickets for real, as one of the demo users. */
export function LiveControls({ live, onLive, settings, onChange, onRun, busy }: {
  live: boolean; onLive: (on: boolean) => void; settings: LiveSettings;
  onChange: (s: LiveSettings) => void; onRun: () => void; busy: boolean;
}) {
  const user = userById(settings.userId);
  const canRun = atLeast(user.role, "operator");
  return (
    <div className="rounded-xl border border-page-line bg-white p-4 text-[14px]">
      <label className="flex items-center gap-3">
        <button type="button" role="switch" aria-checked={live} aria-label="Run live" onClick={() => onLive(!live)}
          className={`relative h-6 w-11 rounded-full transition-colors ${live ? "bg-ink" : "bg-page-line"}`}>
          <span className={`absolute top-0.5 size-5 rounded-full bg-white transition-[left] ${live ? "left-[22px]" : "left-0.5"}`} />
        </button>
        <span><b>Run live</b> <span className="text-page-muted">· the local API is running, so tickets can run for real</span></span>
      </label>
      {live ? (
        <div className="mt-3 grid gap-3 md:grid-cols-[220px_140px_minmax(0,1fr)_auto] md:items-end">
          <label className="grid min-w-0 gap-1">User
            <select value={settings.userId} onChange={(e) => onChange({ ...settings, userId: e.target.value })}
              className="w-full min-w-0 rounded-lg border border-page-line bg-white px-2 py-1.5">
              {TENANTS.map((t) => (
                <optgroup key={t.id} label={t.name}>
                  {t.users.map((u) => <option key={u.id} value={u.id}>{u.id} ({u.role})</option>)}
                </optgroup>
              ))}
            </select>
          </label>
          <label className="grid min-w-0 gap-1">As of (optional)
            <input value={settings.asOf} placeholder="e.g. 1.10" onChange={(e) => onChange({ ...settings, asOf: e.target.value })}
              className="w-full min-w-0 rounded-lg border border-page-line px-2 py-1.5" />
          </label>
          <label className="grid min-w-0 gap-1">Your ticket
            <input value={settings.ticket} placeholder="Or click a ticket in the inbox"
              onChange={(e) => onChange({ ...settings, ticket: e.target.value })}
              className="w-full min-w-0 rounded-lg border border-page-line px-2 py-1.5" />
          </label>
          <button type="button" onClick={onRun} disabled={busy || !canRun || !settings.ticket.trim()}
            className="rounded-lg bg-ink px-4 py-2 font-semibold text-cream disabled:opacity-50">Run</button>
          {!canRun ? <p className="text-page-muted md:col-span-4">Viewers can read but not start runs; pick an operator.</p> : null}
          <p className="text-page-muted md:col-span-4">To approve an action, switch to the approver: nobody may approve their own request.</p>
        </div>
      ) : null}
    </div>
  );
}
