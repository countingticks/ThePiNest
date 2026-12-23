import type { ReactNode } from "react";

const Icon = ({ children }: { children: ReactNode }) => (
  <svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" className="block shrink-0">
    {children}
  </svg>
);

export const Arrow = () => <Icon><path d="M4 10h12M11 5l5 5-5 5" /></Icon>;
export const Tick = () => <Icon><path d="M4 10.5l4 4 8-9" /></Icon>;
export const Down = () => <Icon><path d="M5 8l5 5 5-5" /></Icon>;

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
