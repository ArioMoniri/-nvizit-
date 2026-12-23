import { Suspense } from "react";
import { SafetyScreen } from "@/screens/Safety";

export default function Page() {
  return (
    <Suspense>
      <SafetyScreen />
    </Suspense>
  );
}
