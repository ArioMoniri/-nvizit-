import { Suspense } from "react";
import { MedlogScreen } from "@/screens/Medlog";

export default function Page() {
  return (
    <Suspense>
      <MedlogScreen />
    </Suspense>
  );
}
