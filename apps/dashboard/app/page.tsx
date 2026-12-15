import { Suspense } from "react";
import Dashboard from "./Dashboard";
import PreviewConsole from "./PreviewConsole";

export default function Home() {
  if (process.env.WORKFLO_PREVIEW === "1") return <PreviewConsole />;
  return (
    <Suspense fallback={<p>Opening workspace…</p>}>
      <Dashboard />
    </Suspense>
  );
}
