import { useLayoutEffect, useRef, type HTMLAttributes, type RefObject } from "react";
import { isOpen, play, SMOOTH, still } from "@/motion";

// Small movements inside a page. What moves a whole row or the card is in motion.ts.

/** Fades in what's in it when `value` changes. The first time only with `appear`, because a page that opens has its own movement. */
export function useFade(ref: RefObject<Element | null>, value: unknown, appear = false) {
  const last = useRef<unknown>(appear ? ref : value);
  useLayoutEffect(() => {
    if (Object.is(last.current, value)) return;
    last.current = value;
    if (ref.current && isOpen() && !still()) play(ref.current, "change", { opacity: [0, 1] }, { duration: 240, easing: "ease-out" });
  }, [ref, value]);
}

export function Fade({ value, appear, as: Tag = "span", ...props }: HTMLAttributes<HTMLElement> & { value?: unknown; appear?: boolean; as?: "span" | "div" | "p" | "h1" }) {
  const ref = useRef<HTMLElement>(null);
  useFade(ref, value, appear);
  return <Tag ref={ref as RefObject<never>} {...props} />;
}

/** Where the mark of each group just was, only until the new one is there. */
const left = new Map<string, DOMRect>();

/** The mark behind the chosen one of a few buttons. It glides over from the one before. The button has to be `relative isolate`. */
export function Chosen({ group, className }: { group: string; className: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const el = ref.current!, was = left.get(group);
    if (was && !still()) {
      const now = el.getBoundingClientRect();
      play(
        el,
        "go",
        {
          translate: [`${was.left - now.left}px ${was.top - now.top}px`, "0px 0px"],
          width: [`${was.width}px`, `${now.width}px`],
          height: [`${was.height}px`, `${now.height}px`],
        },
        { duration: 300, easing: SMOOTH },
      );
    }
    return () => {
      left.set(group, el.getBoundingClientRect());
      queueMicrotask(() => left.delete(group));
    };
  }, [group]);
  return <span ref={ref} aria-hidden="true" className={`absolute inset-0 -z-10 bg-foreground/10 ${className}`} />;
}
