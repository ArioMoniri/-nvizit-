import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { CallsCard, CertificatesCard } from "@/screens/onprem/Connections";
import { ConnectionsScreen } from "@/screens/onprem/ConnectionsBoard";

export const metadata: Metadata = { title: "Bağlantılar" };

/**
 * A page of the on-prem admin panel. The cloud console has no `/admin/v1`, so the server build answers 404.
 * Below the board (claude/connections-honest): each endpoint's calls with filters (#327) and the endpoint
 * certificates, which the board does not show.
 */
export default function Page() {
  if (process.env.ONVIZIT_STATIC_EXPORT !== "1") notFound();
  return (
    <>
      <ConnectionsScreen />
      <div className="onp-page cx-page onp-conn-more">
        <CallsCard />
        <CertificatesCard />
      </div>
    </>
  );
}
