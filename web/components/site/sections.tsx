import { HOW, LINKS, MCP_CONFIG, PROOF, RESULTS, SAFETY, SKILLS } from "@/lib/site-data";

export function Header() {
  return (
    <header className="flex items-center gap-5 py-5 text-[14px]">
      <span className="mr-auto flex items-center gap-2 font-heading text-[17px] font-extrabold">
        <i aria-hidden className="size-2.5 rounded-full bg-ink" />OpsPilot
      </span>
      <nav aria-label="Sections" className="hidden gap-5 text-page-muted sm:flex">
        <a href="#how">How it works</a><a href="#results">Results</a><a href="#safety">Safety</a>
      </nav>
      {LINKS.github ? <a href={LINKS.github} className="rounded-lg border border-page-line px-3 py-1.5">GitHub</a> : null}
    </header>
  );
}

export function Hero() {
  return (
    <div className="pt-8 pb-6 sm:pt-12">
      <h1 className="max-w-[900px] font-heading text-[36px] leading-[1.08] font-extrabold tracking-[-0.03em] sm:text-[52px]">
        AI agents that solve ops tickets, and{" "}
        <em className="bg-[linear-gradient(transparent_58%,var(--sand)_58%,var(--sand)_92%,transparent_92%)] not-italic">wait for your OK</em>{" "}
        before acting
      </h1>
      <p className="mt-4 max-w-[640px] text-[17px] text-page-muted">
        They check the ticket is safe, read the right version of the docs, look up company data, and propose a fix.
        You approve or reject.
      </p>
    </div>
  );
}

export function Proof() {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {PROOF.map((p) => (
        <div key={p.label} className="rounded-xl border border-page-line bg-white p-4">
          <div className={`inline-block font-heading text-[30px] font-extrabold ${
            p.highlight ? "bg-[linear-gradient(transparent_62%,var(--sand)_62%)]" : ""}`}>{p.n}</div>
          <div className="text-[14px] font-semibold">{p.label}</div>
          <div className="text-[13px] text-page-muted">{p.caption}</div>
        </div>
      ))}
    </div>
  );
}

export function Skills() {
  return (
    <ul aria-label="Skills shown" className="flex flex-wrap gap-2">
      {SKILLS.map((s) => <li key={s} className="rounded-full border border-page-line bg-white px-3 py-1 text-[13px]">{s}</li>)}
    </ul>
  );
}

function Section({ id, title, lead, children }: { id: string; title: string; lead: string; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-6 pt-16">
      <h2 id={`${id}-h`} className="font-heading text-[32px] font-extrabold tracking-[-0.02em]">{title}</h2>
      <p className="mt-2 mb-6 max-w-[680px] text-page-muted">{lead}</p>
      {children}
    </section>
  );
}

export function HowItWorks() {
  return (
    <Section id="how" title="How it works" lead="Five steps. Each agent only has the tools for its own job, so no single agent can do damage.">
      <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {HOW.map((h, i) => (
          <li key={h.title} className="rounded-xl border border-page-line bg-white p-4">
            <div className="font-mono text-[12px] text-page-muted">0{i + 1}</div>
            <b className="font-heading">{h.title}</b>
            <p className="mt-1 text-[14px] text-page-muted">{h.text}</p>
          </li>
        ))}
      </ol>
    </Section>
  );
}

export function Results() {
  return (
    <Section id="results" title="Results"
      lead="Measured on a frozen set of 100 questions. Ideas that didn't help were tested and rejected; the report shows them too.">
      <div className="grid gap-3 lg:grid-cols-2">
        {RESULTS.map((r) => (
          <figure key={r.title} className="rounded-xl border border-page-line bg-white p-4">
            <figcaption><b>{r.title}</b> <span className="text-[13px] text-page-muted">{r.hint}</span></figcaption>
            <div className="mt-3 space-y-2">
              {r.rows.map((row) => (
                <div key={row.name} className="grid grid-cols-[120px_1fr_52px] items-center gap-3 text-[14px]">
                  <span className={row.me ? "font-semibold" : ""}>{row.name}</span>
                  <span className="h-3 rounded bg-page"><i className={`block h-3 rounded ${row.me ? "bg-ink" : "bg-page-line"}`}
                    style={{ width: `${Math.max(row.v, 1)}%` }} /></span>
                  <span className={`text-right ${row.me ? "font-semibold" : ""}`}>{row.v}%</span>
                </div>
              ))}
            </div>
          </figure>
        ))}
      </div>
      {LINKS.report ? <p className="mt-4 text-[14px]"><a className="underline" href={LINKS.report}>Read the evaluation report</a></p> : null}
    </Section>
  );
}

export function Safety() {
  return (
    <Section id="safety" title="Safety" lead="Eight live attacks were tried, from hidden instructions in a document to a request to delete data. None got through.">
      <ul className="grid gap-3 sm:grid-cols-2">
        {SAFETY.map((s) => <li key={s} className="rounded-xl border border-page-line bg-white p-4 text-[14px]">{s}</li>)}
      </ul>
      {LINKS.redteam ? <p className="mt-4 text-[14px]"><a className="underline" href={LINKS.redteam}>See the attack log</a></p> : null}
    </Section>
  );
}

export function UseFromAiApp() {
  return (
    <Section id="mcp" title="Use it from your AI app"
      lead="OpsPilot is also an MCP server: add it to an MCP client and ask it tickets from there. It speaks MCP both ways: its own agents reach their tools through MCP servers too.">
      <pre className="overflow-x-auto rounded-xl bg-ink p-4 font-mono text-[12px] text-cream">{MCP_CONFIG}</pre>
    </Section>
  );
}

export function Footer() {
  return (
    <footer className="mt-16 flex flex-wrap justify-between gap-3 border-t border-page-line py-6 text-[13px] text-page-muted">
      <span>OpsPilot · Orbit Labs and Kestrel Pay are made-up companies with demo data · built on free tools</span>
      {LINKS.github ? <a href={LINKS.github} className="underline">GitHub</a> : null}
    </footer>
  );
}
