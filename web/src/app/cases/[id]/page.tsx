import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Decide } from "@/components/Decide";
import { StoryChart } from "@/components/StoryChart";
import { A, Effect, Verdict, WRAP } from "@/components/ui";
import { STORIES } from "@/content";
import { account, cases, day, find, heading, hidden, leftover, letters, minus, month, ordered, signedText, type Case } from "@/lib/data";

type Props = { params: Promise<{ id: string }> };

export const dynamicParams = false;
export const generateStaticParams = () => cases.map((c) => ({ id: c.id }));

const story = (c: Case) => STORIES.find((s) => s.id === c.id);
const title = (c: Case) => story(c)?.title ?? heading(c);

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const c = find((await params).id);
  return { title: `${title(c)}: ${c.unit}, ${month(c.month).name}`, description: `Why ${c.unit} differed from the budget in ${month(c.month).name}: the evidence, the explanation of the agent and the decision.` };
}

function Block({ title: name, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-x-10 gap-y-3 border-t border-ink/70 py-8 lg:grid-cols-[13rem_minmax(0,1fr)]">
      <h2 className="text-xl">{name}</h2>
      <div className="max-w-3xl">{children}</div>
    </section>
  );
}

export default async function CasePage({ params }: Props) {
  const c = find((await params).id);
  const s = story(c);
  const at = ordered.indexOf(c);
  const run = c.runs[c.runs.length - 1];
  const queries = run.looked_at.reduce((n, q) => n + q.times, 0);
  const opened = letters(c);
  const shown = opened.length > 5 ? 4 : 5;
  const loose = leftover(c);
  return (
    <article className={`${WRAP} pb-16 pt-10 sm:pt-14`}>
      <p className="text-[0.95rem]"><A href="/cases/">All cases</A></p>
      <h1 className="mt-5 max-w-4xl text-4xl sm:text-5xl">{title(c)}</h1>
      <p className="mt-3 text-lg sm:text-xl">{c.unit}, {month(c.month).name}{s && <>. {s.before}</>}</p>

      <div className="mt-10">
        <Block title="The difference"><Difference c={c} /></Block>

        <Block title="What the agent opened">
          <p>{queries} queries in {Math.round(run.seconds)} seconds, for ${run.cost_usd.toFixed(2)}: {run.looked_at.map((q) => q.what.charAt(0).toLowerCase() + q.what.slice(1)).join(", ")}.</p>
          {s && "drawn" in c && c.drawn && <div className="mt-7"><StoryChart story={s} drawn={c.drawn} /></div>}
        </Block>

        {opened.length > 0 && (
          <Block title={opened.length > 1 ? "The documents it cites" : "The document it cites"}>
            <ul className="space-y-4">{opened.slice(0, shown).map((d) => <Letter key={d.ids[0]} d={d} />)}</ul>
            {opened.length > shown && (
              <details className="mt-4">
                <summary className="text-link"><span aria-hidden className="sign mr-2" />{opened.length - shown} more documents</summary>
                <ul className="mt-4 space-y-4">{opened.slice(shown).map((d) => <Letter key={d.ids[0]} d={d} />)}</ul>
              </details>
            )}
          </Block>
        )}

        <Block title="What the agent wrote">
          <p className="text-xl leading-normal text-ink">{c.summary}</p>
          {c.findings.map((f) => (
            <div key={f.label} className="mt-6">
              <h3 className="text-lg">{f.label}</h3>
              <p className="mt-1">{f.text}</p>
              {f.evidence.length > 0 && <p className="mt-1 font-cond text-muted">Evidence: {f.evidence.join(", ")}</p>}
            </div>
          ))}
          {c.conflict && <div className="mt-6"><h3 className="text-lg">What does not fit</h3><p className="mt-1">{c.conflict}</p></div>}
          {loose && <p className="mt-6 border-l-2 border-ink pl-4 text-[0.95rem]"><code className="font-cond">{loose}</code> is a leftover of the program’s own notation. The check let it through and now stops it. The text is shown as it was approved.</p>}
          <details className="mt-6">
            <summary className="text-link"><span aria-hidden className="sign mr-2" />The evidence by number</summary>
            <table className="mt-3 w-full text-[0.95rem]">
              <tbody>
                {c.cited.map((e) => (
                  <tr key={e.id} className="border-t border-line align-top">
                    <th className="py-1.5 pr-4 text-left font-cond font-medium text-ink">{e.id}</th>
                    <td className="py-1.5 pr-4">{e.title}</td>
                    <td className="py-1.5 text-muted">{e.system}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </Block>

        <Block title="Would you approve it?">
          <Decide>
            <dl className="space-y-5">
              <div>
                <dt className="font-semibold text-ink">The program had asked for {run.way === "close review" ? "a close review" : "a normal approval"}</dt>
                <dd>{run.why.join(", ").replace(/^./, (x) => x.toUpperCase())}.{run.sent_back_by_the_check > 0 && " The check had sent the first version back."}</dd>
              </div>
              <div>
                <dt className="font-semibold text-ink">My decision</dt>
                <dd>{s?.after ?? "I approved it."}</dd>
              </div>
              <div>
                <dt className="font-semibold text-ink">The main cause hidden in the data</dt>
                <dd className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1"><Verdict right={c.answer.result === "right"} />{hidden(c).join("; ")}</dd>
              </div>
            </dl>
          </Decide>
        </Block>
      </div>

      <nav aria-label="Other cases" className="flex flex-wrap justify-between gap-x-10 gap-y-4 border-t border-ink/70 pt-6">
        {[ordered[at - 1], ordered[at + 1]].map((x, i) => (x ? (
          <p key={x.id} className={i ? "ml-auto text-right" : ""}><span className="block text-[0.95rem] text-muted">{i ? "Next case" : "Previous case"}</span><A href={`/cases/${x.id}/`}>{x.unit}, {month(x.month).name}</A></p>
        ) : <span key={i} />))}
      </nav>
    </article>
  );
}

function Letter({ d }: { d: ReturnType<typeof letters>[number] }) {
  return (
    <li className="border border-line bg-ground px-5 py-4">
      <p className="flex flex-wrap justify-between gap-x-4 text-[0.95rem] text-muted"><span>{d.ids.length > 1 ? `${d.ids.length} documents of the kind “${d.kind}”, all with this text` : d.kind}{d.issued && `, ${day(d.issued)}`}</span>{d.ids.length === 1 && <span className="font-cond">{d.ids[0]}</span>}</p>
      <p className="mt-1.5 whitespace-pre-line text-ink">{d.text}</p>
    </li>
  );
}

function Difference({ c }: { c: Case }) {
  const value = (a: Case["accounts"][number]) => (a.account === "net_sales" ? 1 : -1) * Number(a.variance_eur.replace(/,/g, ""));
  const shared = c.accounts.some((a) => a.to_explain_eur !== a.variance_eur);
  return (
    <>
      <table className="w-full font-cond">
        <thead>
          <tr className="text-right text-[0.95rem] text-muted">
            <th className="pb-1.5 text-left font-medium">EUR</th><th className="pb-1.5 pl-2 font-medium">Budget</th><th className="pb-1.5 pl-2 font-medium">Actual</th><th className="pb-1.5 pl-2 font-medium">Difference</th>
            {shared && <th className="pb-1.5 pl-2 font-medium">In this case</th>}
          </tr>
        </thead>
        <tbody>
          {c.accounts.map((a) => (
            <tr key={a.account} className="border-t border-line text-right">
              <th className="py-2 pr-2 text-left font-medium leading-tight text-ink">{account(a.account)}</th>
              <td className="py-2 pl-2">{minus(a.budget_eur)}</td>
              <td className="py-2 pl-2">{minus(a.actual_eur)}</td>
              <td className="py-2 pl-2 font-semibold"><Effect value={value(a)}>{signedText(a.variance_eur)}</Effect></td>
              {shared && <td className="py-2 pl-2">{signedText(a.to_explain_eur)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      {shared && <p className="mt-3 text-[0.95rem]">{c.id.endsWith("ALL") ? "The rest of the difference belongs to single stores, which have their own cases." : "The rest of the difference is shared by all stores and has its own case."}</p>}
    </>
  );
}
