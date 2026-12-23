/** Decorative: the house standing on the white card below it. `whole` shrinks it to fit instead of cutting off the sides. */
export function HouseScene({ whole }: { whole?: boolean }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 680 130" preserveAspectRatio="xMidYMax slice" className={whole ? "block w-full" : "block h-[130px] w-full"}>
    <path d="M0 130C70 74 160 74 240 104S420 62 520 80s110 14 160 50Z" fill="#DFB19C" />
    <circle cx="452" cy="36" r="17" fill="#D97757" />
    <g fill="none" stroke="#141413" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M340 60V32h14v34" fill="#FAF9F5" />
    <path d="M262 129V78l48-40 48 40v51Z" fill="#FAF9F5" />
    <path d="M248 86l62-52 62 52" />
    <path d="M298 129v-31h23v31" fill="#D97757" />
    <path d="M333 92h13v13h-13zM274 92h13v13h-13z" fill="#F3DFA8" />
    <path d="M347 24c-5-6 6-9 1-16" />
    <path d="M212 129V84M212 104l9-9" />
    <path d="M212 52c17 0 21 16 18 28-3 11-10 14-18 14s-15-3-18-14c-3-12 1-28 18-28Z" fill="#788C5D" />
    <path d="M212 129V78M212 98l8-8" />
    <path d="M112 129v-24" />
    <path d="M112 72c12 0 15 11 13 20-2 8-7 11-13 11s-11-3-13-11c-2-9 1-20 13-20Z" fill="#788C5D" />
    <path d="M112 129V92" />
    <path d="M566 129v-24" />
    <path d="M566 62c14 0 18 14 15 25-2 9-8 12-15 12s-13-3-15-12c-3-11 1-25 15-25Z" fill="#788C5D" />
    <path d="M566 129V86M566 102l-7-7" />
    <path d="M358 118c20 0 18 10 36 10s14-14 30-14" />
    <path d="M424 105h62v18h-62zM431 123v6M479 123v6" fill="#BCD1CA" />
    <path d="M434 114h12M454 114h6" />
    </g>
    <circle cx="475" cy="114" r="3" fill="#141413" />
    </svg>
  );
}
