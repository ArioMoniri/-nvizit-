import type { Metadata } from "next";
import { Suspense } from "react";
import { FormsScreen } from "@/screens/Forms";

export const metadata: Metadata = { title: "Bölüm eşlemesi" };

/** Department mapping: the routing part of the department forms (the appointment service's departments). */
export default function Page() {
  return (
    <Suspense>
      <FormsScreen part="routes" />
    </Suspense>
  );
}
