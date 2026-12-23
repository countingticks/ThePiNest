import { poll } from "@/api";
import { Header } from "@/components/Header";
import { HouseScene } from "@/components/HouseScene";
import { Services } from "@/home/Services";
import { usePoll } from "@/home/usePoll";
import { useTitle } from "@/nav";

const getSession = () => poll<{ signedIn: boolean }>("/api/dashboard/session");

const TIPS = [
  {
    title: "Block ads on a new device",
    text: "Set the device’s DNS server to the Pi’s address. Pi-hole does the rest.",
  },
  {
    title: "If a page won’t open",
    // This page is on the home domain itself, so its own address is the ending.
    text: `Names ending in .${window.location.hostname} only work at home, on devices that use Pi-hole for DNS.`,
  },
  {
    title: "Add your own link",
    text: "Add it to /etc/pinest/pinest.toml on the Pi, then run: sudo pinest apply",
  },
];

export function Home() {
  useTitle("Home");
  const { data, error, setData } = usePoll(getSession, 10_000);
  return (
    <div className="flex min-h-screen flex-col">
      <Header signedIn={data && !error ? data.signedIn : null} onSignedOut={() => setData({ signedIn: false })} />
      <main className="flex flex-1 flex-col">
        <header className="flex flex-col items-center gap-3 px-6 pt-3 pb-10 text-center">
          <h1 className="font-serif text-[clamp(44px,6vw,72px)] leading-[1.1] font-medium tracking-[-0.02em]">Welcome home</h1>
          <p className="text-[clamp(17px,2vw,20px)] leading-normal text-balance text-muted-foreground">
            Everything running on the home server, in one place.
          </p>
        </header>

        <section
          aria-label="Services"
          className="surface-light mx-auto mb-20 w-[calc(100%-32px)] max-w-[1040px] rounded-2xl bg-panel px-4 pt-8 pb-12 text-foreground"
        >
          <div className="mx-auto max-w-[680px]">
            <HouseScene />
            <Services />
          </div>
        </section>

        <section className="flex-1 bg-band px-6 py-16">
          <div className="mx-auto flex max-w-[1040px] flex-col gap-8">
            <h2 className="font-serif text-[32px] leading-10 font-medium tracking-[-0.01em]">Good to know</h2>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(260px,1fr))] gap-8">
              {TIPS.map((tip) => (
                <div key={tip.title} className="flex flex-col gap-2 border-t pt-5">
                  <h3 className="font-serif text-xl leading-[26px] font-medium">{tip.title}</h3>
                  <p className="text-base text-pretty text-muted-foreground">{tip.text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>
      </main>

      <footer className="bg-band px-6 pb-8">
        <p className="mx-auto max-w-[1040px] text-sm text-muted-foreground">Running on a Raspberry Pi, on the home network only.</p>
      </footer>
    </div>
  );
}
