import type { Metadata } from "next";
import { Architecture, Swaps } from "@/components/Architecture";
import { A, Head, Section, WRAP } from "@/components/ui";
import { COMPANY, METHOD, PRIVACY, SOURCES } from "@/content";
import { causes, find, month } from "@/lib/data";

export const metadata: Metadata = { title: "The method", description: "Eight steps, each with a published source, practical experience and a control. The list of 22 causes, and what a company would have to change." };

const example = find("2026-11-S03");
const run = example.runs[0];
const asked = run.looked_at.reduce((n, q) => n + q.times, 0);

const HEADS = ["Step", "Published source", "My own work", "Control"];

export default function Method() {
  return (
    <>
      <Head title="Every step has a source, a practice and a control" lead={<p>The method comes from published research and guidance. What it means at a month end comes from my own work in finance and IT.</p>} />
      <div className={`${WRAP} pb-20`}>
        <div role="table" aria-label="Eight steps">
          <div role="row" className="hidden gap-x-8 border-b-[1.5px] border-ink pb-2 text-[0.95rem] font-medium lg:grid lg:grid-cols-[1.5fr_1fr_1fr_1.1fr]">
            {HEADS.map((h) => <span key={h} role="columnheader">{h}</span>)}
          </div>
          {METHOD.map((m, i) => (
            <div key={m.step} role="row" className="grid gap-x-8 gap-y-2 border-b border-line py-5 lg:grid-cols-[1.5fr_1fr_1fr_1.1fr]">
              <div role="cell"><h2 className="text-xl">{i + 1}. {m.step}</h2><p className="mt-1">{m.what}</p></div>
              {[m.source, m.work, m.control].map((t, n) => <p key={HEADS[n + 1]} role="cell"><span className="block text-sm text-muted lg:hidden">{HEADS[n + 1]}</span>{t}</p>)}
            </div>
          ))}
        </div>
      </div>

      <Section ground title="How it is built" lead={<>The AI model never touches the database. It asks, and the program looks up and answers. For <A href={`/cases/${example.id}/`}>{example.unit} in {month(example.month).name}</A> it asked {asked} times and was done in {run.seconds} seconds, for ${run.cost_usd.toFixed(2)}.</>}>
        <Architecture />
        <Swaps />
      </Section>

      <Section title={`The list of ${causes.length} causes`} lead="The agent may explain a difference only with a cause from this list. Each needs a proof, and figures from a second system that fit. If none fits, the agent says so and a person takes over.">
        <details className="border border-line bg-white">
          <summary className="px-5 py-4 font-medium text-link"><span aria-hidden className="sign mr-2" />Show the list</summary>
          <div className="overflow-x-auto px-5 pb-4">
            <table className="w-full min-w-[46rem] text-[0.95rem]">
              <thead><tr className="text-left text-muted">{["Cause", "Effect against the budget", "Proof", "Second evidence"].map((h) => <th key={h} className="pb-2 pr-5 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {causes.map((c) => (
                  <tr key={c.id} className="border-t border-line align-top leading-snug">
                    <th className="py-2.5 pr-5 text-left font-medium text-ink">{c.label}</th>
                    <td className="py-2.5 pr-5">{c.effect}</td>
                    <td className="py-2.5 pr-5">{c.proof}</td>
                    <td className="py-2.5">{c.support}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </Section>

      <Section ground title="In a company" lead="This project runs on one computer with invented data. The method stays the same in a company. The causes, the limits and the connections to its systems are its own, and I would go in this order:">
        <ol className="grid gap-x-14 gap-y-7 md:grid-cols-2">
          {COMPANY.map((s, i) => <li key={s.title} className="border-t border-line pt-4"><h3 className="text-xl">{i + 1}. {s.title}</h3><p className="mt-1.5">{s.text}</p></li>)}
        </ol>
        <p className="mt-9 max-w-3xl border-t border-ink/70 pt-5"><span className="font-semibold text-ink">Personal data.</span> {PRIVACY}</p>
      </Section>

      <Section title="Sources">
        <ul className="max-w-4xl space-y-6">
          {SOURCES.map((s) => (
            <li key={s.text}><p className="font-semibold text-ink">{s.use}</p><p className="mt-0.5">{s.text}{s.href && <> <A href={s.href}>{s.href.replace("https://", "")}</A></>}</p></li>
          ))}
        </ul>
      </Section>
    </>
  );
}
