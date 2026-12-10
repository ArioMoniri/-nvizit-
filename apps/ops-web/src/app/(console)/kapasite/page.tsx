import { Suspense } from "react";
import { CapacityScreen } from "@/screens/Capacity";

export default function Page() {
  return (
    <Suspense>
      <CapacityScreen />
    </Suspense>
  );
}
