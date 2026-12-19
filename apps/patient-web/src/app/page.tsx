import { RuntimeConfigGate } from "@onvizit/ui/runtime";
import { BoothApp } from "@/booth/BoothApp";

export default function Page() {
  // Static build: read /runtime-config.json before the first API call. Server mode: the BFF is this origin.
  if (process.env.ONVIZIT_STATIC_EXPORT === "1") {
    return (
      <RuntimeConfigGate>
        <BoothApp />
      </RuntimeConfigGate>
    );
  }
  return <BoothApp />;
}
