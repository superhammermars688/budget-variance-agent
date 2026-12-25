import type { Metadata } from "next";
import { BASE, Head, WRAP } from "@/components/ui";
import { Views } from "@/components/Views";
import { DASHBOARDS } from "@/lib/dashboards";

// This page exists only when a dashboard is published: see pageExtensions in next.config.ts.
export const metadata: Metadata = { title: "Dashboards", description: DASHBOARDS.map((d) => d.question).join(" ") };

export default function Dashboards() {
  const [first] = DASHBOARDS;
  if (DASHBOARDS.length === 1) {
    return (
      <>
        <Head title={first.question} lead={first.text} />
        <div className={`${WRAP} pb-20`}><Views views={first.views} title={first.title} base={BASE} /></div>
      </>
    );
  }
  return (
    <>
      <Head title="Dashboards" lead="Each answers one question on one screen." />
      <div className={`${WRAP} space-y-20 pb-20`}>
        {DASHBOARDS.map((d) => (
          <section key={d.id} aria-labelledby={d.id}>
            <h2 id={d.id} className="max-w-3xl text-[1.75rem] sm:text-4xl">{d.question}</h2>
            <p className="mb-7 mt-4 max-w-2xl text-lg">{d.text}</p>
            <Views views={d.views} title={d.title} base={BASE} />
          </section>
        ))}
      </div>
    </>
  );
}
