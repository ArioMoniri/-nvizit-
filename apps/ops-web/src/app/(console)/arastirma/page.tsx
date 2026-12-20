import { Suspense } from "react";
import { ResearchScreen } from "@/screens/Research";
import { PodResearchScreen } from "@/screens/onprem/Research";

/** The cloud console's research screen; in the on-prem panel's static export, the pod's recordings (RB-37). */
export default function Page() {
  return <Suspense>{process.env.ONVIZIT_STATIC_EXPORT === "1" ? <PodResearchScreen /> : <ResearchScreen />}</Suspense>;
}
