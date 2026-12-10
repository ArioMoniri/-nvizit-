import { Suspense } from "react";
import { LoadScreen } from "@/screens/Load";

export default function Page() {
  return (
    <Suspense>
      <LoadScreen />
    </Suspense>
  );
}
