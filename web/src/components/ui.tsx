import Link from "next/link";
import type { ReactNode } from "react";

export const WRAP = "mx-auto w-full max-w-[74rem] px-5 sm:px-8";
export const BASE = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

/** A page of this site stays in the tab; everything else opens in a new one. */
export function A({ href, className = "", children }: { href: string; className?: string; children: ReactNode }) {
  const look = `text-link underline decoration-link/30 underline-offset-4 hover:text-link-dark hover:decoration-current ${className}`;
  if (href.startsWith("/") || href.startsWith("#")) return <Link href={href} className={look}>{children}</Link>;
  return <a href={href} target="_blank" rel="noopener" className={look}>{children}<span className="sr-only"> (opens in a new tab)</span></a>;
}

export function Button({ href, quiet = false, children }: { href: string; quiet?: boolean; children: ReactNode }) {
  const look = quiet ? "border-ink text-ink hover:bg-ground" : "border-ink bg-ink text-white hover:bg-black";
  return <Link href={href} className={`inline-block rounded-sm border-[1.5px] px-5 py-2.5 font-medium transition-colors ${look}`}>{children}</Link>;
}

export function Section({ id, title, lead, ground = false, children }: { id?: string; title: ReactNode; lead?: ReactNode; ground?: boolean; children: ReactNode }) {
  return (
    <section id={id} className={`scroll-mt-16 ${ground ? "bg-ground" : ""}`}>
      <div className={`${WRAP} py-14 sm:py-20`}>
        <h2 className="max-w-3xl text-[1.75rem] sm:text-4xl">{title}</h2>
        {lead && <p className="mt-4 max-w-2xl text-lg">{lead}</p>}
        <div className="mt-9">{children}</div>
      </div>
    </section>
  );
}

/** The opening of the pages below the first one. */
export function Head({ title, lead }: { title: string; lead: ReactNode }) {
  return (
    <div className={`${WRAP} pb-10 pt-12 sm:pt-16`}>
      <h1 className="max-w-4xl text-4xl sm:text-5xl">{title}</h1>
      <div className="mt-5 max-w-2xl text-lg sm:text-xl">{lead}</div>
    </div>
  );
}

/** An amount in its colour. The sign says the same without the colour. */
export function Effect({ value, children }: { value: number; children: ReactNode }) {
  return <span className={Math.round(value) > 0 ? "text-good" : Math.round(value) < 0 ? "text-bad" : ""}>{children}</span>;
}

export function Verdict({ right }: { right: boolean }) {
  return <span className={`inline-block rounded-sm px-2 py-0.5 text-sm font-semibold ${right ? "bg-ink text-white" : "border border-ink bg-white text-ink"}`}>{right ? "Right" : "Incomplete"}</span>;
}
