import { Apps } from "@/apps/Apps";
import { Stage } from "@/components/Landscape";
import { NothingHere } from "@/components/NothingHere";
import { Dashboard } from "@/dashboard/Dashboard";
import { Home } from "@/home/Home";
import { HOME, isApps, isDashboard, usePlace } from "@/nav";

function OpenPage() {
  const { path } = usePlace();
  if (path === HOME) return <Home />;
  if (isApps(path)) return <Apps />;
  if (isDashboard(path)) return <Dashboard />;
  return <NothingHere />;
}

/** The three pages, in one landscape. Each one asks its own program on the Pi, and only while it's open. */
export default function App() {
  return (
    <Stage>
      <OpenPage />
    </Stage>
  );
}
