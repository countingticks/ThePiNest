import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, get } from "@/api";
import { useFade } from "@/components/Moves";
import { Page, ErrorLine } from "@/components/Page";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { Service } from "@/dashboard/types";

export function Logs({ service, onSignedOut }: { service: Service; onSignedOut: () => void }) {
  const [lines, setLines] = useState<string[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLPreElement>(null);

  useFade(box, lines);

  const load = useCallback(async () => {
    setBusy(true);
    try {
      setLines((await get<{ lines: string[] }>(`/api/dashboard/logs?service=${service.id}`, 20_000)).lines);
      setFailed(false);
    } catch (e) {
      if (e instanceof ApiError && e.code === 401) return onSignedOut();
      setFailed(true);
    }
    setBusy(false);
  }, [service.id, onSignedOut]);

  useEffect(() => void load(), [load]);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines]);

  return (
    <Page
      title={`${service.name} logs`}
      wide
      actions={
        <Button variant="soft" disabled={busy} onClick={load}>
          Refresh
        </Button>
      }
    >
      <p className="mt-1 text-[15px] leading-[22px] text-muted-foreground">Last 100 lines, newest at the bottom</p>
      {failed && <ErrorLine>Can’t read the logs right now.</ErrorLine>}
      <pre
        ref={box}
        tabIndex={0}
        aria-label={`${service.name} logs`}
        className={cn(
          "mt-4.5 max-h-[max(330px,calc(100vh-300px))] min-h-[330px] overflow-auto rounded-[10px] bg-logs p-4.5 font-mono text-[13.5px] leading-[22px] wrap-anywhere whitespace-pre-wrap",
          !lines?.length && "text-muted-foreground",
        )}
      >
        {lines ? lines.join("\n") || "No log lines." : failed ? "" : "Loading…"}
      </pre>
    </Page>
  );
}
