"use client";

import { useState } from "react";
import type { View } from "@/lib/dashboards";

/** The picture of a dashboard; a click opens the live one. Published in two tools, it gets a switch. */
export function Views({ views, title, base }: { views: View[]; title: string; base: string }) {
  const [tool, setTool] = useState(views[0].tool);
  const v = views.find((x) => x.tool === tool) ?? views[0];
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-4">
        {views.length > 1 && (
          <div role="group" aria-label={`${title}: choose the tool`} className="flex rounded-sm border-[1.5px] border-ink">
            {views.map((x) => (
              <button key={x.tool} type="button" aria-pressed={x.tool === v.tool} onClick={() => setTool(x.tool)}
                className={`cursor-pointer px-5 py-2.5 font-medium transition-colors ${x.tool === v.tool ? "bg-ink text-white" : "text-ink hover:bg-ground"}`}>
                {x.tool}
              </button>
            ))}
          </div>
        )}
        <a href={v.address} target="_blank" rel="noopener" className={`font-medium ${views.length > 1
          ? "text-link underline decoration-link/30 underline-offset-4 hover:decoration-current"
          : "inline-block rounded-sm border-[1.5px] border-ink bg-ink px-5 py-2.5 text-white transition-colors hover:bg-black"}`}>
          Open in {v.tool}<span className="sr-only"> (opens in a new tab)</span>
        </a>
      </div>
      <a href={v.address} target="_blank" rel="noopener" className="mt-7 block border border-line hover:border-ink">
        <img src={base + v.picture} width={v.width} height={v.height} alt={v.alt} className="block h-auto w-full" />
      </a>
    </>
  );
}
