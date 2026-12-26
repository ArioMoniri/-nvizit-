import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { KioskErrorsScreen } from "@/screens/onprem/KioskErrors";

export const metadata: Metadata = { title: "Kiosk hataları" };

/** A page of the on-prem admin panel. The cloud console has no `/admin/v1`, so the server build answers 404. */
export default function Page() {
  if (process.env.ONVIZIT_STATIC_EXPORT !== "1") notFound();
  return (
    <Suspense>
      <KioskErrorsScreen />
    </Suspense>
  );
}
