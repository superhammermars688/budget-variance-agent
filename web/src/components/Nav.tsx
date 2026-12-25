"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const PAGES = [["/", "Overview"], ["/cases/", "Cases"], ["/test/", "Test"], ["/method/", "Method"]] as const;

/** The pages of the project, then, behind a thin line, its dashboards, if one is published. */
export function Nav({ dashboards }: { dashboards: boolean }) {
  const path = usePathname();
  const pages = dashboards ? [...PAGES, ["/dashboards/", "Dashboards"] as const] : PAGES;
  return (
    <nav aria-label="Menu" className={`flex text-[0.95rem] sm:gap-8 ${dashboards ? "gap-2.5" : "gap-5"}`}>
      {pages.map(([href, name]) => {
        const here = href === "/" ? path === "/" : path.startsWith(href.slice(0, -1));
        return (
          <span key={href} className={`flex items-center ${href === "/dashboards/" ? "before:mr-2.5 before:h-5 before:border-l before:border-line sm:before:mr-8" : ""}`}>
            <Link href={href} aria-current={here ? "page" : undefined}
              className={`border-b-2 py-3.5 ${here ? "border-ink font-medium text-ink" : "border-transparent hover:text-ink"}`}>
              {name}
            </Link>
          </span>
        );
      })}
    </nav>
  );
}
