import { Suspense } from "react";
import { ModelsScreen } from "@/screens/Models";

export default function Page() {
  return (
    <Suspense>
      <ModelsScreen />
    </Suspense>
  );
}
