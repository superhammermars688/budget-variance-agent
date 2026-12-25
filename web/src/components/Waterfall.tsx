import Link from "next/link";
import type { ReactNode } from "react";
import { eur, find, firstSentence, month, result, signed, thousand } from "@/lib/data";
import { Effect } from "./ui";

type Reason = (typeof result.reasons)[number];
type Row = { name: string; effect: number; open?: boolean; inside: ReactNode };

const NAMED = 8; // causes with a row of their own

function CaseLink({ id, value, label }: { id: string; value: number; label?: string }) {
  const c = find(id);
  const text = label && c.findings.find((f) => f.label === label)?.text;
  return (
    <li>
      <Link href={`/cases/${id}/`} className="group grid grid-cols-[1fr_auto] gap-x-4 py-2">
        <span className="font-medium text-link underline decoration-link/30 underline-offset-4 group-hover:decoration-current">{c.unit}, {month(c.month).name}</span>
        <span className="font-cond font-medium tabular-nums"><Effect value={value}>{signed(value)}</Effect></span>
        {text && <span className="col-span-2 text-[0.95rem] leading-snug">{firstSentence(text)}</span>}
      </Link>
    </li>
  );
}

const byCase = (r: Reason, label?: string) => (
  <ul className="divide-y divide-line">
    {[...r.cases].sort((a, b) => Math.abs(b.effect_eur) - Math.abs(a.effect_eur)).map((c) => <CaseLink key={c.id} id={c.id} value={c.effect_eur} label={label} />)}
  </ul>
);

function rows(): Row[] {
  const known = result.reasons.filter((r) => r.kind === "cause"); // sorted: the largest loss first
  const rest = known.slice(NAMED);
  const one = (kind: string, end = "") => {
    const r = result.reasons.find((x) => x.kind === kind && x.reason.endsWith(end));
    if (!r) throw new Error(`no reason of the kind ${kind} ${end}`);
    return r;
  };
  const [below, worse, better] = [one("not examined"), one("open", "worse than budget"), one("open", "better than budget")];
  return [
    ...known.slice(0, NAMED).map((r) => ({ name: r.reason, effect: r.effect_eur, inside: byCase(r, r.reason) })),
    {
      name: `${rest.length} smaller causes`, effect: rest.reduce((s, r) => s + r.effect_eur, 0),
      inside: (
        <ul className="divide-y divide-line">
          {rest.map((r) => (
            <li key={r.reason} className="grid grid-cols-[1fr_auto] gap-x-4 py-2">
              <span><span className="block font-medium text-ink">{r.reason}</span>
                <span className="block text-[0.95rem]">{r.cases.map((c, i) => <span key={c.id}>{i > 0 && ", "}<Link href={`/cases/${c.id}/`} className="text-link underline decoration-link/30 underline-offset-4 hover:decoration-current">{find(c.id).unit} {month(find(c.id).month).short}</Link></span>)}</span></span>
              <span className="font-cond font-medium tabular-nums"><Effect value={r.effect_eur}>{signed(r.effect_eur)}</Effect></span>
            </li>
          ))}
        </ul>
      ),
    },
    { name: "Too small to examine", effect: below.effect_eur, open: true, inside: <p className="py-2 text-[0.95rem]">Differences below the limits. For one store the limit is 5% of the budget and EUR 2,000. Nobody looks for a cause here, but the amount is shown.</p> },
    { name: "Not explained, worse", effect: worse.effect_eur, open: true, inside: byCase(worse) },
    { name: "Not explained, better", effect: better.effect_eur, open: true, inside: byCase(better) },
  ];
}

/** From the budget to the actual result: one step for each approved cause. The steps are to scale, the two totals are cut at the left. */
export function Waterfall() {
  const steps = rows();
  const { budget_eur: budget, actual_eur: actual } = result;
  let at = budget;
  const placed = steps.map((s) => { const from = at; at += s.effect; return { ...s, from, to: at }; });
  if (Math.abs(at - actual) > 0.01) throw new Error(`the steps end at ${at}, the actual figure is ${actual}`);
  const low = Math.min(...placed.map((p) => p.to));
  const start = low - 0.24 * (budget - low);
  const x = (v: number) => (100 * (v - start)) / (budget - start);
  const grid = "grid grid-cols-[8.6rem_1fr_1rem] items-center gap-x-3 sm:grid-cols-[13rem_1fr_1rem]";
  const total = (name: string, v: number, solid: boolean) => (
    <div className={`${grid} py-1.5`}>
      <span className="font-cond font-semibold leading-tight text-ink">{name}</span>
      <span className="relative block h-7">
        <span className={`absolute inset-y-0 left-0 border-[1.5px] border-ink ${solid ? "bg-ink" : "bg-white"}`} style={{ width: `${x(v)}%` }} />
        <span className="absolute inset-y-0 flex items-center font-cond font-semibold tabular-nums text-ink" style={solid ? { left: `calc(${x(v)}% + 6px)` } : { right: `calc(${100 - x(v)}% + 8px)` }}>{eur(v / 1000)}</span>
        <span aria-hidden className="absolute -inset-y-1 left-[4%] w-1.5 -skew-x-[18deg] bg-white" />
      </span>
      <span />
    </div>
  );
  return (
    <figure>
      <figcaption className="border-b border-ink pb-2">
        <span className="block font-semibold text-ink">From the budget to the actual result</span>
        <span className="block text-[0.95rem]">Store contribution, October to December 2026, EUR thousand. Open a line to see its cases.</span>
      </figcaption>
      {total("Budget", budget, false)}
      {placed.map((p, i) => {
        const [a, b] = [x(Math.min(p.from, p.to)), x(Math.max(p.from, p.to))];
        const gain = p.effect > 0;
        return (
          <details key={p.name} name="why" className="border-t border-line/70 open:bg-ground">
            <summary className={`${grid} py-1 hover:bg-ground`}>
              <span className="font-cond text-[0.98rem] leading-tight text-ink">{p.name}</span>
              <span className="step relative block h-6" style={{ "--n": i } as React.CSSProperties}>
                <span className={`absolute inset-y-0.5 ${p.open ? "striped" : gain ? "bg-good" : "bg-bad"}`} style={{ left: `${a}%`, width: `max(2px, ${b - a}%)` }} />
                <span className="absolute inset-y-0 flex items-center font-cond text-[0.95rem] font-medium tabular-nums text-ink" style={gain ? { left: `calc(${b}% + 6px)` } : { right: `calc(${100 - a}% + 6px)` }}>{thousand(p.effect)}</span>
              </span>
              <span aria-hidden className="sign text-center text-link" />
            </summary>
            <div className="px-1 pb-3 sm:pl-[13.75rem] sm:pr-7">{p.inside}</div>
          </details>
        );
      })}
      <div className="border-t border-line/70">{total("Actual", actual, true)}</div>
      <p className="mt-2 flex flex-wrap gap-x-5 gap-y-1 border-t border-ink pt-2 text-sm text-muted">
        <span><i aria-hidden className="mr-1.5 inline-block h-2.5 w-2.5 bg-bad" />lowers the result</span>
        <span><i aria-hidden className="striped mr-1.5 inline-block h-2.5 w-2.5" />no approved cause</span>
        <span>The two totals are cut at the left.</span>
      </p>
    </figure>
  );
}
