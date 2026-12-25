import replay from "@data/demonstration.json";

// Everything the pages show about the run comes from this one file. Only what has to be put in words
// or added up for a page is computed here, at build time.

export type Case = (typeof replay.cases)[number];
export type Drawn = { columns: string[]; rows: string[][] };

export const { cases, quarter, test, result, causes } = replay;
export const MODEL = replay.versions.model;
export const MONTHS = [
  { id: "2026-10", name: "October 2026", short: "Oct" },
  { id: "2026-11", name: "November 2026", short: "Nov" },
  { id: "2026-12", name: "December 2026", short: "Dec" },
];

const ACCOUNT: Record<string, string> = {
  net_sales: "Net sales", cost_of_goods: "Cost of goods", shrinkage: "Shrinkage", staff: "Staff cost", rent: "Rent",
  energy: "Energy", marketing: "Marketing", freight: "Freight", other_unit_costs: "Other store costs",
};
export const account = (key: string) => {
  if (!ACCOUNT[key]) throw new Error(`no name for the account ${key}`);
  return ACCOUNT[key];
};

export const find = (id: string) => {
  const c = cases.find((x) => x.id === id);
  if (!c) throw new Error(`no case ${id}`);
  return c;
};
export const month = (id: string) => MONTHS.find((m) => m.id === id)!;

/** A true minus sign, so that it is as wide as the plus. */
export const minus = (s: string) => s.replace(/^-/, "−");
export const eur = (v: number) => minus((Math.round(v) || 0).toLocaleString("en-GB"));
export const signed = (v: number) => (Math.round(v) > 0 ? `+${eur(v)}` : eur(v));
export const thousand = (v: number) => {
  const k = Math.sign(v) * Math.round(Math.abs(v) / 1000); // halves away from zero, as in Tableau
  return k > 0 ? `+${k}` : minus(String(k || 0));
};
/** The same for a figure that is already text, such as "-203,628". */
export const signedText = (s: string) => (s.startsWith("-") ? minus(s) : /^[0.%]+$/.test(s) ? s : `+${s}`);
export const day = (s: string) => new Date(`${s}T12:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
export const firstSentence = (s: string) => s.split(/(?<=\.)\s+(?=[A-Z])/)[0];

const net = (account: string, v: number) => (account === "Net sales" ? v : -v);
/** What the differences of a case do to the store contribution. */
export const effect = (c: Case) => c.amounts.reduce((sum, a) => sum + net(a.account, a.amount_eur), 0);

export const named = (c: Case) => [...new Set(c.findings.map((f) => f.label).filter((l) => !l.startsWith("Not explained")))];
export const heading = (c: Case) => {
  const [first, ...rest] = named(c);
  if (!first) return "Cause left open";
  return rest.length ? `${first}, and ${rest.length} more ${rest.length > 1 ? "causes" : "cause"}` : first;
};
export const hidden = (c: Case) => c.answer.true_causes.map((t) => t.replace("not on the map", "not on the list of causes"));

/** Equal letters, such as the 24 lease notices, are shown once. */
export function letters(c: Case) {
  const out: { kind: string; issued: string | null; text: string; ids: string[] }[] = [];
  for (const d of c.documents) {
    const same = out.find((x) => x.kind === d.kind && x.text === d.text);
    if (same) same.ids.push(d.id);
    else out.push({ kind: d.kind, issued: d.issued, text: d.text, ids: [d.id] });
  }
  return out;
}

export const ordered = MONTHS.flatMap((m) => cases.filter((c) => c.month === m.id).sort((a, b) => Math.abs(effect(b)) - Math.abs(effect(a))));

/** The approved text can hold a leftover of the program's notation, such as {D01234|abs}. */
export const leftover = (c: Case) => [c.summary, ...c.findings.map((f) => f.text)].join(" ").match(/\{[A-Z]\d[^}]*\}/)?.[0];
