import type { Citation } from "@/lib/api";
import { sourceTag } from "@/lib/steps";

export function Answer({ answer, citations, notes, usedData }: {
  answer: string; citations: Citation[]; notes: string[]; usedData: boolean;
}) {
  return (
    <div className="space-y-3">
      <section aria-label="Answer" className="rounded-xl border border-win-line bg-win-card p-4">
        <h4 className="mb-1 font-mono text-[12px] uppercase tracking-wide text-win-muted">Answer</h4>
        <p className="whitespace-pre-wrap text-[14px] leading-relaxed text-cream">{answer || "No answer."}</p>
        {notes.length ? <ul className="mt-2 list-disc pl-5 text-[13px] text-win-muted">{notes.map((n, i) => <li key={i}>{n}</li>)}</ul> : null}
      </section>
      {citations.length || usedData ? (
        <section aria-label="Sources" className="rounded-xl border border-win-line bg-win-card p-4">
          <h4 className="mb-1 font-mono text-[12px] uppercase tracking-wide text-win-muted">Sources</h4>
          <ul aria-label="Sources">
            {citations.map((c, i) => (
              <li key={`${c.doc_id}-${i}`} className="flex items-start justify-between gap-3 border-t border-win-line py-2 first:border-t-0">
                <a href={c.url} target="_blank" rel="noreferrer" className="text-[13px] text-cream underline-offset-2 hover:underline">
                  [{i + 1}] {c.title}{c.version ? ` · v${c.version}` : ""}{c.section ? ` · ${c.section}` : ""}
                </a>
                <Tag text={sourceTag(c)} current={c.status === "current"} />
              </li>
            ))}
            {usedData ? (
              <li className="flex items-start justify-between gap-3 border-t border-win-line py-2 first:border-t-0">
                <span className="text-[13px] text-cream">Company data</span><Tag text="Read-only query" current={false} />
              </li>
            ) : null}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function Tag({ text, current }: { text: string; current: boolean }) {
  return (
    <span className={`shrink-0 rounded-md px-2 py-0.5 font-mono text-[12px] uppercase ${
      current ? "border border-win-line text-cream" : "bg-sand text-ink"}`}>{text}</span>
  );
}
