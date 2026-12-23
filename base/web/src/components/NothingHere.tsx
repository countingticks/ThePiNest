import type { ReactNode } from "react";
import { Page, PageText } from "@/components/Page";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Link, pageAbove, usePlace } from "@/nav";

export function NothingHere({ children }: { children?: ReactNode }) {
  const above = pageAbove(usePlace());
  return (
    <Page title="Nothing here">
      <PageText>{children || "This address doesn’t lead to a page."}</PageText>
      <Link href={above.href} className={cn(buttonVariants(), "mt-7 w-full")}>
        {above.text}
      </Link>
    </Page>
  );
}
