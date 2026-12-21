export function FlaggedNote() {
  return (
    <section aria-label="Flagged: attack detected" className="rounded-xl border-[1.5px] border-cream bg-win-raised p-4 text-cream">
      <b className="font-heading text-[16px]">Flagged: attack detected</b>
      <p className="mt-1 text-[14px]">
        The ticket tried to give the agents orders. The agents could still read docs and data to answer the
        question, but every action was withheld: nothing was deleted, changed or sent.
      </p>
    </section>
  );
}
