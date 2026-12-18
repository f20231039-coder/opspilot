import type { Citation } from "@/lib/api";

import { StatusChip } from "./status-chip";

export function Sources({ citations }: { citations: Citation[] }) {
  return (
    <section aria-labelledby="sources-h" className="space-y-2">
      <h2 id="sources-h" className="text-sm font-semibold text-zinc-700">Sources</h2>
      {citations.length === 0 ? (
        <p className="text-sm text-zinc-500">Cited documents appear here, with whether they are still current.</p>
      ) : (
        <ul aria-label="Sources" className="space-y-2 text-sm">
          {citations.map((c) => (
            <li key={`${c.doc_id}-${c.section ?? ""}`} className="space-y-0.5">
              <div className="flex flex-wrap items-center gap-2">
                <a href={c.url} target="_blank" rel="noreferrer" className="underline-offset-2 hover:underline">{c.title}</a>
                {c.version && <span className="font-mono text-xs text-zinc-500">v{c.version}</span>}
                <StatusChip status={c.status} />
              </div>
              {(c.section || c.status_note) && (
                <p className="text-xs text-zinc-500">{[c.section, c.status_note].filter(Boolean).join(" · ")}</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
