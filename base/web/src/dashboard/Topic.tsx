import type { ReactNode } from "react";

const DRAWINGS = {
  pi: (
    <>
      <path d="M2 8H26V20H2ZM6 20v3M22 20v3M7 14h5M15 14h2" />
      <circle cx="21.5" cy="14" r="1.3" />
    </>
  ),
  shield: <path d="M14 3c4 2.5 7 3 10 3 0 9-3 15-10 19C7 21 4 15 4 6c3 0 6-.5 10-3ZM9.5 13.5l3.5 3.5 6-7" />,
  clock: (
    <>
      <circle cx="14" cy="14" r="10.5" />
      <path d="M14 8v6l4 3" />
    </>
  ),
};

/** A topic in the dark begins with a small drawing of its own, so it's clear at a glance that it's about something else. */
export function Topic({ title, drawing, children }: { title: string; drawing: keyof typeof DRAWINGS; children?: ReactNode }) {
  return (
    <div className="flex min-h-11 flex-wrap items-center justify-between gap-x-4 gap-y-2">
      <h2 className="flex items-center gap-3 font-serif text-[26px] leading-[34px] font-medium tracking-[-0.01em]">
        <svg aria-hidden="true" width="28" height="28" viewBox="0 0 28 28" fill="none" stroke="var(--graph)" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" className="block shrink-0">
          {DRAWINGS[drawing]}
        </svg>
        {title}
      </h2>
      {children}
    </div>
  );
}
