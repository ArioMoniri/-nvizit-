import { Suspense } from "react";
import { FormsScreen } from "@/screens/Forms";

export default function Page() {
  return (
    <Suspense>
      <FormsScreen />
    </Suspense>
  );
}
