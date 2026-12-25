import type { Metadata } from "next";
import Link from "next/link";
import { Effect, Head, WRAP } from "@/components/ui";
import { STORIES } from "@/content";
import { MONTHS, effect, named, ordered, quarter, signed } from "@/lib/data";

export const metadata: Metadata = { title: "The 30 cases", description: "Every explanation of the recorded quarter: the difference, the evidence, the text of the agent, the decision and the hidden answer." };

const told = new Map(STORIES.map((s) => [s.id, s.title]));

export default function Cases() {
  return (
    <>
      <Head title={`${quarter.cases} cases, one quarter`} lead={<p>A case is one store in one month whose figures are too far from the budget. What all stores share is a case of its own. I decided all {quarter.cases} before the hidden answers were opened: {quarter.right} were right, {quarter.incomplete === 1 ? "one" : quarter.incomplete} incomplete, {quarter.wrong || "none"} wrong.</p>} />
      <div className={`${WRAP} grid gap-x-10 gap-y-12 pb-20 lg:grid-cols-3`}>
        {MONTHS.map((m) => (
          <section key={m.id} aria-labelledby={m.id}>
            <h2 id={m.id} className="flex items-baseline justify-between border-b-[1.5px] border-ink pb-2 text-xl">{m.name}<span className="font-cond text-sm font-normal tracking-normal text-muted">effect in EUR</span></h2>
            <ul>
              {ordered.filter((c) => c.month === m.id).map((c) => (
                <li key={c.id} className="border-b border-line">
                  <Link href={`/cases/${c.id}/`} className="group grid grid-cols-[1fr_auto] gap-x-4 py-3 hover:bg-ground">
                    <span className="font-medium text-ink group-hover:underline group-hover:underline-offset-4">{c.unit}</span>
                    <span className="font-cond font-medium tabular-nums"><Effect value={effect(c)}>{signed(effect(c))}</Effect></span>
                    <span className="col-span-2 text-[0.95rem] leading-snug">{told.get(c.id) ?? (named(c).join("; ") || "Cause left open")}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}
