import { Suspense } from "react";
import Dashboard from "./Dashboard";

export default function Home() {
  return (
    <Suspense fallback={<p>Opening workspace…</p>}>
      <Dashboard />
    </Suspense>
  );
}
