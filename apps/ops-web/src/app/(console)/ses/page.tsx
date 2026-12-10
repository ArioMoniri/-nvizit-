import { Suspense } from "react";
import { VoiceScreen } from "@/screens/Voice";

export default function Page() {
  return (
    <Suspense>
      <VoiceScreen />
    </Suspense>
  );
}
