import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export const HEADING = "font-serif text-[28px] leading-9 font-medium tracking-[-0.01em]";

/** A full-width stripe whose content shares the 760 wide column with the service list. */
export function Section({ label, band, children }: { label: string; band?: boolean; children: ReactNode }) {
  return (
    <section aria-label={label} className={cn("px-6 py-14", band && "bg-band")}>
      <div className="mx-auto max-w-[760px]">{children}</div>
    </section>
  );
}
