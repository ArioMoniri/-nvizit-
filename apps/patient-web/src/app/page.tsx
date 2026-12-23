import { RuntimeConfigGate } from "@onvizit/ui/runtime";
import { BoothApp } from "@/booth/BoothApp";
import { BootSplash } from "@/booth/Boot";

export default function Page() {
  // Static build: read /runtime-config.json before the first API call. Server mode: the BFF is this origin.
  // The exported page holds the boot splash, so its first paint is the colour of the first screen.
  if (process.env.ONVIZIT_STATIC_EXPORT === "1") {
    return (
      <RuntimeConfigGate fallback={<BootSplash />}>
        <BoothApp />
      </RuntimeConfigGate>
    );
  }
  return <BoothApp />;
}
