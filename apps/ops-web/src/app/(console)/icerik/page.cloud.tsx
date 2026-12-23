import { Suspense } from "react";
import { PacksScreen } from "@/screens/Packs";

export default function Page() {
  return (
    <Suspense>
      <PacksScreen />
    </Suspense>
  );
}
