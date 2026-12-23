import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

const Icon = ({ className, children }: { className?: string; children: ReactNode }) => (
  <svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" className={cn("block shrink-0", className)}>
    {children}
  </svg>
);

export const Arrow = () => <Icon><path d="M4 10h12M11 5l5 5-5 5" /></Icon>;
export const Tick = () => <Icon><path d="M4 10.5l4 4 8-9" /></Icon>;
export const Down = () => <Icon><path d="M5 8l5 5 5-5" /></Icon>;

export const Moon = () => <Icon className="moon"><path d="M16.5 12.2A7 7 0 0 1 7.8 3.5a7 7 0 1 0 8.7 8.7z" /></Icon>;
export const Sun = () => <Icon className="sun"><circle cx="10" cy="10" r="3.4" /><path d="M10 2v1.6M10 16.4V18M2 10h1.6M16.4 10H18M4.3 4.3l1.2 1.2M14.5 14.5l1.2 1.2M4.3 15.7l1.2-1.2M14.5 5.5l1.2-1.2" /></Icon>;

export const Copy = () => (
  <Icon>
    <path d="M10 8h5a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-5a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2z" />
    <path d="M5 12a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5a2 2 0 0 1 2 2" />
  </Icon>
);

export const Dots = () => (
  <svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="currentColor" className="block shrink-0">
    <circle cx="4" cy="10" r="1.6" />
    <circle cx="10" cy="10" r="1.6" />
    <circle cx="16" cy="10" r="1.6" />
  </svg>
);
