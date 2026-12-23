import { Apps } from "@/apps/Apps";
import { NothingHere } from "@/components/NothingHere";
import { Dashboard } from "@/dashboard/Dashboard";
import { Home } from "@/home/Home";
import { HOME, isApps, isDashboard, usePlace } from "@/nav";

/** The three pages. Each one asks its own program on the Pi, and only while it's open. */
export default function App() {
  const { path } = usePlace();
  if (path === HOME) return <Home />;
  if (isApps(path)) return <Apps />;
  if (isDashboard(path)) return <Dashboard />;
  return <NothingHere />;
}
