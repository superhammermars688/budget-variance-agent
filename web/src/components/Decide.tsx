"use client";

import { useState, type ReactNode } from "react";

/** The visitor decides first; then my decision and the hidden answer appear. Nothing is stored or sent. */
export function Decide({ children }: { children: ReactNode }) {
  const [choice, setChoice] = useState<"approve" | "return" | null>(null);
  return (
    <div>
      {choice === null ? (
        <>
          <p>You are the head of finance. The text above would go into the monthly report.</p>
          <div className="mt-4 flex flex-wrap gap-3">
            {([["approve", "Approve it"], ["return", "Return it"]] as const).map(([key, name]) => (
              <button key={key} type="button" onClick={() => setChoice(key)} className="cursor-pointer rounded-sm border-[1.5px] border-ink bg-white px-5 py-2.5 font-medium text-ink transition-colors hover:bg-ink hover:text-white">{name}</button>
            ))}
          </div>
        </>
      ) : (
        <p role="status" className="font-medium text-ink">You would {choice} it. This is what happened:</p>
      )}
      <div hidden={choice === null} className="after mt-4">{children}</div>
      <noscript><style>{".after[hidden]{display:block!important}"}</style></noscript>
    </div>
  );
}
