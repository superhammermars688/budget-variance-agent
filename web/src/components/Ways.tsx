import { test } from "@/lib/data";

type Way = typeof test.both;
export const WAYS: { name: string; what: string; way: Way }[] = [
  { name: "Fixed rules", what: "No AI. Rules on figures, dates and kinds of documents", way: test.rules as Way },
  { name: "AI alone", what: "The AI with the same records and the names of the 22 causes, but no rules for proof and no check", way: test.model_alone as Way },
  { name: "This project", what: "The AI with rules for the proof of each cause, and a check by the program", way: test.both },
];

/** One square for each of the 60 test cases. */
export function Ways() {
  return (
    <div className="space-y-6">
      {WAYS.map(({ name, what, way }) => {
        const cells = [...Array(way.right).fill("bg-ink"), ...Array(way.incomplete).fill("striped"), ...Array(way.wrong).fill("bg-bad")];
        return (
          <div key={name} className="grid gap-x-8 gap-y-2 border-t border-line pt-4 lg:grid-cols-[15rem_1fr_7.5rem] lg:items-center">
            <div>
              <h3 className="text-lg">{name}</h3>
              <p className="text-[0.95rem] leading-snug">{what}</p>
            </div>
            <div role="img" aria-label={`${name}: ${way.right} right, ${way.incomplete} incomplete, ${way.wrong} wrong`} className="grid grid-cols-[repeat(20,minmax(0,1fr))] gap-[3px] sm:grid-cols-[repeat(30,minmax(0,1fr))]">
              {cells.map((look, i) => <span key={i} className={`aspect-square ${look}`} />)}
            </div>
            <p className="font-cond text-ink lg:text-right"><span className="text-3xl font-semibold tabular-nums">{way.right}</span> of {way.cases}</p>
          </div>
        );
      })}
      <p className="flex flex-wrap gap-x-5 gap-y-1 border-t border-line pt-3 text-sm text-muted">
        <span><i aria-hidden className="mr-1.5 inline-block h-2.5 w-2.5 bg-ink" />right</span>
        <span><i aria-hidden className="striped mr-1.5 inline-block h-2.5 w-2.5" />incomplete: nothing false, but a cause is missing</span>
        <span><i aria-hidden className="mr-1.5 inline-block h-2.5 w-2.5 bg-bad" />wrong: something false is said</span>
      </p>
    </div>
  );
}
