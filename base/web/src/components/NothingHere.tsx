import type { ReactNode } from "react";
import { Page, PageButtons, PageText } from "@/components/Page";
import { buttonVariants } from "@/components/ui/button";
import { Link, pageAbove, usePlace } from "@/nav";

export function NothingHere({ children }: { children?: ReactNode }) {
  const above = pageAbove(usePlace());
  return (
    <Page title="Nothing here" scene={{ sign: true }} noWayBack>
      <PageText>{children || "This address doesn’t lead to a page."}</PageText>
      <PageButtons>
        <Link href={above.href} className={buttonVariants()}>
          {above.text}
        </Link>
      </PageButtons>
    </Page>
  );
}
