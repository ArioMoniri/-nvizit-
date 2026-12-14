import { Suspense } from "react";
import { ResearchScreen } from "@/screens/Research";

export default function Page() {
  return (
    <Suspense>
      <ResearchScreen />
    </Suspense>
  );
}
