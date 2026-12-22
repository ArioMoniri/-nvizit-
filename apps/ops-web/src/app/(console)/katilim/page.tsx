import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { TelemetryScreen } from "@/screens/onprem/Telemetry";

export const metadata: Metadata = { title: "Katılım ve bırakma" };

/** A page of the on-prem admin panel (RB-65). The cloud console has no `/admin/v1`, so the server build answers 404. */
export default function Page() {
  if (process.env.ONVIZIT_STATIC_EXPORT !== "1") notFound();
  return (
    <Suspense>
      <TelemetryScreen />
    </Suspense>
  );
}
