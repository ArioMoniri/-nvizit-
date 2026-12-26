import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { ErrorOriginScreen } from "@/screens/onprem/ErrorOrigin";

export const metadata: Metadata = { title: "Hata kaynağı" };

/** A page of the on-prem admin panel (the step tracer). The cloud console has no `/admin/v1`, so the server build answers 404. */
export default function Page() {
  if (process.env.ONVIZIT_STATIC_EXPORT !== "1") notFound();
  return (
    <Suspense>
      <ErrorOriginScreen />
    </Suspense>
  );
}
