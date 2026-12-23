import { createContext, useContext } from "react";
import { DASHBOARD, navigate } from "@/nav";

/** Who's signed in, as the page's own program on the Pi says it. The menu and the pages with one card use it. */
export type Account = {
  /** null while nobody knows. */
  signedIn: boolean | null;
  onSignedOut?: () => void;
  /** Asks first. Only the dashboard can, so the other pages lead there. */
  onRestartPi?: () => void;
  /** Not now, while something is being installed. */
  noRestart?: boolean;
  /** This Pi has only the home page. */
  alone?: boolean;
  /** Why nothing works right now. */
  away?: { title: string; under?: string } | null;
};

const Context = createContext<Account>({ signedIn: null });

export const AccountProvider = Context.Provider;
export const useAccount = () => useContext(Context);
export const restartOnDashboard = () => navigate(DASHBOARD, { state: { restart: true } });
