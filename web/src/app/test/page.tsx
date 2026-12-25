import type { Metadata } from "next";
import { Head, Section, WRAP } from "@/components/ui";
import { WAYS, Ways } from "@/components/Ways";
import { FAIR, KINDS, LESSONS, NOT_SHOWN } from "@/content";
import { MODEL, quarter, test } from "@/lib/data";

export const metadata: Metadata = { title: "The test", description: "60 cases with a known answer: fixed rules, the AI alone, and the AI with rules for proof and a check." };

type Kind = keyof typeof test.both.by_kind;
const total = (x: { right?: number; incomplete?: number; wrong?: number }) => (x.right ?? 0) + (x.incomplete ?? 0) + (x.wrong ?? 0);

export default function Test() {
  const { both } = test;
  const lines: [string, (w: typeof both) => string][] = [
    ["Wrong, and not marked for close review", (w) => String(w.wrong_not_flagged)],
    ["Money at the right cause", (w) => `${Math.round(100 * w.amounts_right)}%`],
    ["Time for one case", (w) => (w.seconds < 1 ? "under 1 s" : `${Math.round(w.seconds)} s`)],
    ["Cost of the AI model for one case", (w) => (w.cost_usd ? `$${w.cost_usd.toFixed(2)}` : "none")],
  ];
  const cell = (i: number) => `py-2.5 pl-3 text-right ${i === 2 ? "font-semibold text-ink" : ""}`;
  return (
    <>
      <Head title={`${both.right} of ${both.cases} right, ${both.wrong || "none"} wrong`} lead={<p>{both.cases} cases whose causes were hidden by a program. The same cases went to fixed rules, to the AI alone, and to the AI with rules for proof and a check.</p>} />
      <div className={`${WRAP} pb-16`}><Ways /></div>

      <Section ground title="Where the difference lies" lead="Rules do best where one thing happened. They are weakest where two causes mix, or where a note has to be read and compared with the figures.">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[34rem] font-cond text-[1.05rem]">
            <thead>
              <tr className="text-[0.95rem] text-muted"><th className="pb-2 text-left font-medium">Right, by kind of case</th>{WAYS.map((w) => <th key={w.name} className="pb-2 pl-3 text-right font-medium">{w.name}</th>)}</tr>
            </thead>
            <tbody>
              {(Object.keys(KINDS) as Kind[]).map((k) => (
                <tr key={k} className="border-t border-line">
                  <th className="py-2.5 text-left font-medium text-ink">{KINDS[k]}</th>
                  {WAYS.map(({ name, way }, i) => <td key={name} className={cell(i)}>{way.by_kind[k].right ?? 0} of {total(way.by_kind[k])}</td>)}
                </tr>
              ))}
              {lines.map(([name, f], n) => (
                <tr key={name} className={n ? "border-t border-line" : "border-t-[1.5px] border-ink"}>
                  <th className="py-2.5 text-left font-medium text-ink">{name}</th>
                  {WAYS.map(({ name: way, way: w }, i) => <td key={way} className={cell(i)}>{f(w)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-5 max-w-2xl text-[0.95rem]">In the recorded quarter {quarter.right} of {quarter.cases} cases were right, {quarter.incomplete === 1 ? "one" : quarter.incomplete} incomplete and {quarter.wrong || "none"} wrong. The AI model was {MODEL}; another one would need the whole test again.</p>
      </Section>

      <Section title="What I learned">
        <ul className="grid gap-x-14 gap-y-7 md:grid-cols-2">
          {LESSONS.map((l) => <li key={l.title} className="border-t border-line pt-4"><h3 className="text-xl">{l.title}</h3><p className="mt-1.5">{l.text}</p></li>)}
        </ul>
      </Section>

      <Section ground title="Is the test fair?">
        <ul className="grid gap-x-10 gap-y-7 md:grid-cols-3">
          {FAIR.map((l) => <li key={l.title}><h3 className="text-xl">{l.title}</h3><p className="mt-1.5">{l.text}</p></li>)}
        </ul>
        <p className="mt-9 max-w-3xl border-t border-ink/70 pt-5"><span className="font-semibold text-ink">What it does not show.</span> {NOT_SHOWN}</p>
      </Section>
    </>
  );
}
