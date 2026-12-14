import { Suspense } from "react";
import { ApiSettingsScreen } from "@/screens/ApiSettings";

export default function Page() {
  return (
    <Suspense>
      <ApiSettingsScreen />
    </Suspense>
  );
}
