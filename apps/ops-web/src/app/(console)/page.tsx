import { Suspense } from "react";
import { OverviewScreen } from "@/screens/Overview";

export default function Page() {
  return (
    <Suspense>
      <OverviewScreen />
    </Suspense>
  );
}
