import { PARTS, SWAPS, type Part } from "@/content";

type Way = "right" | "left" | "down" | "both";
const HEAD = {
  right: "right-0 top-1/2 -translate-y-1/2 border-y-[5px] border-l-[8px] border-y-transparent border-l-ink",
  left: "left-0 top-1/2 -translate-y-1/2 border-y-[5px] border-r-[8px] border-y-transparent border-r-ink",
  down: "bottom-0 left-1/2 -translate-x-1/2 border-x-[5px] border-t-[8px] border-x-transparent border-t-ink",
  up: "left-1/2 top-0 -translate-x-1/2 border-x-[5px] border-b-[8px] border-x-transparent border-b-ink",
};
const Tip = ({ to }: { to: keyof typeof HEAD }) => <i className={`absolute h-0 w-0 ${HEAD[to]}`} />;
const LABEL = "text-sm leading-tight text-ink";

/** An arrow with its words. On a phone every arrow points down. */
function Arrow({ area, wide, text, back }: { area: string; wide: Way; text: string; back?: string }) {
  const down = <span aria-hidden className="relative w-[1.5px] shrink-0 self-stretch bg-ink"><Tip to="down" />{back && <Tip to="up" />}</span>;
  return (
    <div style={{ gridArea: area }}>
      <div className={`flex min-h-12 items-center justify-center gap-2.5 ${wide === "down" ? "" : "lg:hidden"}`}>
        {down}
        <p className={LABEL}>{text}{back && <><br />{back}</>}</p>
      </div>
      {wide !== "down" && (
        <div className="hidden h-full flex-col justify-center px-2 text-center lg:flex">
          <p className={LABEL}>{text}</p>
          <span aria-hidden className="relative my-2.5 h-[1.5px] bg-ink">{wide !== "left" && <Tip to="right" />}{wide !== "right" && <Tip to="left" />}</span>
          <p className={`${LABEL} min-h-[1.1rem]`}>{back}</p>
        </div>
      )}
    </div>
  );
}

function Box({ area, part }: { area: string; part: Part }) {
  return (
    <div style={{ gridArea: area }} className={`flex flex-col bg-white p-3.5 sm:p-5 ${part.swap ? "border-2 border-ink" : "border border-line"}`}>
      <h3 className="text-lg leading-tight sm:text-xl">{part.title}{part.swap && <span className="mt-1.5 block w-fit bg-mark px-1.5 py-0.5 align-[0.1em] sm:ml-2 sm:mt-0 sm:inline-block text-[0.8rem] font-semibold tracking-normal">can be replaced</span>}</h3>
      <p className="mt-1.5 text-[0.95rem] leading-snug">{part.text}</p>
      <p className="mt-auto pt-2.5 text-sm leading-snug text-muted">{part.now}</p>
    </div>
  );
}

/** Who talks to whom. The program stands between the AI model and everything else. */
export function Architecture() {
  return (
    <div id="picture" className="architecture grid">
      <Box area="data" part={PARTS.data} />
      <Arrow area="read" wide="right" text="read only" />
      <Box area="program" part={PARTS.program} />
      <Arrow area="ask" wide="both" text="case, query results" back="next query, explanation" />
      <Box area="model" part={PARTS.model} />
      <Arrow area="check" wide="down" text="checked explanation" />
      <Box area="log" part={PARTS.log} />
      <Arrow area="keep" wide="left" text="every step" />
      <Box area="person" part={PARTS.person} />
      <Arrow area="pass" wide="right" text="approved results" />
      <Box area="report" part={PARTS.report} />
    </div>
  );
}

export function Swaps() {
  return (
    <ul className="mt-9 grid gap-x-10 gap-y-6 md:grid-cols-3">
      {SWAPS.map((s) => <li key={s.title} className="border-t border-ink/70 pt-4"><h3 className="text-lg">{s.title}</h3><p className="mt-1.5 text-[1rem] leading-snug">{s.text}</p></li>)}
    </ul>
  );
}
