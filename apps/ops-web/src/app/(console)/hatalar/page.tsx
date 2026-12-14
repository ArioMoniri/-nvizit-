import { Suspense } from "react";
import { ErrorsScreen } from "@/screens/Errors";

export default function Page() {
  return (
    <Suspense>
      <ErrorsScreen />
    </Suspense>
  );
}
