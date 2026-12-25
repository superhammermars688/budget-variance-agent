import type { Story } from "@/content";
import type { Drawn } from "@/lib/data";

const number = (s: string) => (s === "-" ? 0 : Number(s.replace(/[,%]/g, "")));

/** This year against last year, or against the usual month, from a table the agent opened. Drawn when the page is built. */
export function StoryChart({ story, drawn }: { story: Story; drawn: Drawn }) {
  const c = story.chart;
  const at = (name: string) => drawn.columns.indexOf(name);
  const rows = drawn.rows
    .filter((r) => !c.month || r[at("month")] === c.month)
    .map((r) => ({ label: r[at(c.month ? "product_group" : "first_day")], now: number(r[at(c.now)]), before: number(r[at(c.before)]) }))
    .filter((r) => r.now || r.before); // Sundays: closed
  const top = Math.max(...rows.flatMap((r) => [r.now, r.before]));
  const first = c.mark ? rows.findIndex((r) => r.label === c.mark![0]) : -1;
  const past = c.mark ? rows.findIndex((r) => new Date(r.label) > new Date(c.mark![1])) : -1;
  const inMark = (i: number) => first >= 0 && i >= first && (past < 0 || i < past);
  const short = (s: string) => s.replace(" 2026", "").replace(/ (\w{3})\w*$/, " $1");
  const n = (v: number) => v.toLocaleString("en-GB");
  return (
    <figure>
      <figcaption className="font-semibold text-ink">{c.title}</figcaption>
      <p className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted">
        <span><i aria-hidden className="mr-1.5 inline-block h-2.5 w-2.5 bg-ink" />{c.nowText}</span>
        <span><i aria-hidden className="mr-1.5 inline-block h-2.5 w-2.5 bg-[#b9c1ca]" />{c.beforeText}</span>
        {c.markText && <span><i aria-hidden className="mr-1.5 inline-block h-2.5 w-2.5 bg-mark" />{c.markText}</span>}
      </p>
      {c.month ? (
        <div className="mt-4 space-y-2">
          {rows.map((r) => (
            <div key={r.label} className="grid grid-cols-[8rem_1fr_3rem] items-center gap-3 font-cond" title={`${r.label}: ${n(r.now)}, usual ${n(r.before)}`}>
              <span className="leading-tight">{r.label}</span>
              <span>
                <span className="block h-2 bg-ink" style={{ width: `${Math.max((100 * r.now) / top, 0.5)}%` }} />
                <span className="mt-px block h-2 bg-[#b9c1ca]" style={{ width: `${Math.max((100 * r.before) / top, 0.5)}%` }} />
              </span>
              <span className="text-right tabular-nums text-ink">{n(r.now)}</span>
            </div>
          ))}
        </div>
      ) : (
        <>
          <div role="img" aria-label={`${c.title}: ${c.nowText} against ${c.beforeText}. ${story.before}`} className="mt-4 flex h-44 items-stretch border-b border-ink">
            {rows.map((r, i) => (
              <span key={r.label} title={`${r.label}: ${n(r.now)}, a year before ${n(r.before)}`} className={`flex grow basis-0 items-end justify-center px-px pt-2 ${inMark(i) ? "bg-mark" : ""}`}>
                <span className="w-1/2 max-w-3 bg-ink" style={{ height: `${(100 * r.now) / top}%` }} />
                <span className="w-1/2 max-w-3 bg-[#b9c1ca]" style={{ height: `${(100 * r.before) / top}%` }} />
              </span>
            ))}
          </div>
          <p className="mt-1.5 flex justify-between font-cond text-muted"><span>{short(rows[0].label)}</span><span>{short(rows[rows.length - 1].label)}</span></p>
        </>
      )}
    </figure>
  );
}
