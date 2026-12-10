import { Suspense } from "react";
import { AccessScreen } from "@/screens/Access";

export default function Page() {
  return (
    <Suspense>
      <AccessScreen />
    </Suspense>
  );
}
