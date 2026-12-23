"use client";
import { PageHeader } from "@onvizit/ui";
import { SETTINGS_WRITERS } from "@/onprem/nav";
import { useAdminSession } from "@/onprem/session";
import { SecretsCard } from "./Connections";

/** "Anahtarlar" (Sistem): the write-only keys of the endpoints (`/admin/v1/secrets`), on a page of their own. */
export function KeysScreen() {
  const session = useAdminSession();
  return (
    <>
      <PageHeader className="ops-header" module="ops" meta="Sistem" title="Anahtarlar" />
      <div className="onp-page">
        <SecretsCard canWrite={session.can(...SETTINGS_WRITERS)} />
      </div>
    </>
  );
}
