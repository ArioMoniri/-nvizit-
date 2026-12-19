import { Suspense } from "react";
import { IcdScreen } from "@/screens/Icd";

export default function Page() {
  return (
    <Suspense>
      <IcdScreen />
    </Suspense>
  );
}
