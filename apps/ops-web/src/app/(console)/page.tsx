"use client";
import { Suspense } from "react";
import { useAuthMode } from "@/onprem/authMode";
import { OverviewScreen } from "@/screens/Overview";
import { HomeScreen } from "@/screens/onprem/Home";

/**
 * `/`: on the pod (local accounts) the admin panel's home, Genel bakış; elsewhere the console's overview.
 * The sign-in mode is asked once per page (onprem/authMode), the same answer the shell uses.
 */
export default function Page() {
  const mode = useAuthMode();
  if (!mode) return null;
  if (mode.mode === "local") return <HomeScreen />;
  return (
    <Suspense>
      <OverviewScreen />
    </Suspense>
  );
}
