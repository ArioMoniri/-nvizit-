import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { EvalRunsScreen } from "@/screens/onprem/Connections";

export const metadata: Metadata = { title: "Değerlendirme çalıştırmaları" };

/** A page of the on-prem admin panel. The cloud console has no `/admin/v1`, so the server build answers 404. */
export default function Page() {
  if (process.env.ONVIZIT_STATIC_EXPORT !== "1") notFound();
  return <EvalRunsScreen />;
}
