import Link from "next/link";
import { A, BASE, Button, Section, WRAP } from "@/components/ui";
import { Waterfall } from "@/components/Waterfall";
import { Ways } from "@/components/Ways";
import { STEPS, STORIES, type Lane } from "@/content";
import { DASHBOARDS } from "@/lib/dashboards";
import { MONTHS, eur, find, month, quarter, result } from "@/lib/data";

const LANES: Lane[] = ["Program", "AI agent", "Person"];

export default function Home() {
  const short = Math.round((result.budget_eur - result.actual_eur) / 1000) * 1000;
  return (
    <>
      <div className={`${WRAP} grid gap-x-14 gap-y-12 pb-16 pt-12 sm:pt-16 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:pb-20`}>
        <div className="lg:sticky lg:top-24 lg:self-start">
          <h1 className="text-[2.6rem] leading-[1.06] sm:text-6xl">€{eur(short)} below budget. Why?</h1>
          <p className="mt-6 max-w-xl text-lg sm:text-xl">Every month a finance team has to answer this question. Here an AI agent looks for the causes, a program computes and checks every figure, and a person decides.</p>
          <p className="mt-4 max-w-xl text-lg">The retailer and its data are invented. The run of the agent is real: {quarter.cases} cases in one quarter.</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button href="/cases/">Open the {quarter.cases} cases</Button>
            <Button href="/test/" quiet>See how well it works</Button>
          </div>
        </div>
        <Waterfall />
      </div>

      <Section ground title="Five steps, three hands" lead={<>Whoever computes does not explain, and whoever explains does not decide. The process follows published methods and my own work with store budgets and monthly budget reviews. <A href="/method/">Read the method</A></>}>
        <Lanes />
      </Section>

      <Section title="Does it find the right cause?" lead={<>60 test cases with a known answer, given to three ways of working. The AI is clearly better than fixed rules. The rules for proof and the check do not make it more accurate; they make every cause traceable. <A href="/test/">The test in detail</A></>}>
        <Ways />
      </Section>

      <Section ground title="Four cases worth opening" lead="One found, one that no list foresees, one I sent back, and one it missed. You decide first, then you see what happened.">
        <ul className="grid gap-px border border-line bg-line sm:grid-cols-2">
          {STORIES.map((s) => {
            const c = find(s.id);
            return (
              <li key={s.id} className="bg-white">
                <Link href={`/cases/${s.id}/`} className="group block h-full p-6 hover:bg-ground sm:p-7">
                  <span className="text-[0.95rem] text-muted">{c.unit}, {month(c.month).name}</span>
                  <h3 className="mt-1 text-2xl group-hover:underline group-hover:decoration-2 group-hover:underline-offset-4">{s.title}</h3>
                  <p className="mt-2">{s.before}</p>
                </Link>
              </li>
            );
          })}
        </ul>
      </Section>

      <Section title="The monthly report" lead="Written by the program, from approved explanations only. What nobody could explain is shown as well.">
        <ul className="flex flex-wrap gap-x-10 gap-y-3 text-lg">
          {MONTHS.map((m) => <li key={m.id}><a href={`${BASE}/reports/${m.id}/`} target="_blank" rel="noopener" className="text-link underline decoration-link/30 underline-offset-4 hover:decoration-current">{m.name}<span className="sr-only"> (opens in a new tab)</span></a></li>)}
          {DASHBOARDS.length > 0 && <li><A href="/dashboards/">The quarter as a dashboard</A></li>}
        </ul>
      </Section>
    </>
  );
}

/** Who does what: one lane for each hand, one column for each step. On a phone a plain list. */
function Lanes() {
  return (
    <>
      <div className="hidden lg:block">
        {LANES.map((lane) => (
          <div key={lane} className="grid grid-cols-[7rem_repeat(5,minmax(0,1fr))] border-t border-ink/70 last:border-b">
            <p className="py-5 font-semibold text-ink">{lane}</p>
            {STEPS.map((s, i) => (
              <div key={s.title} className="p-2">
                {s.by === lane && (
                  <div className="h-full border border-line bg-white p-4">
                    <h3 className="text-lg">{i + 1}. {s.title}</h3>
                    <p className="mt-1.5 text-[0.95rem] leading-snug">{s.text}</p>
                  </div>
                )}
              </div>
            ))}
          </div>
        ))}
      </div>
      <ol className="lg:hidden">
        {STEPS.map((s, i) => (
          <li key={s.title} className="grid grid-cols-[5.5rem_1fr] gap-x-4 border-t border-line py-4">
            <span className="pt-0.5 text-[0.95rem] font-medium">{s.by}</span>
            <span><h3 className="text-lg">{i + 1}. {s.title}</h3><span className="mt-1 block">{s.text}</span></span>
          </li>
        ))}
      </ol>
    </>
  );
}
