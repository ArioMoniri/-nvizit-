import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { Shell } from "@/components/Shell";
import { roleLabel } from "@/lib/labels";
import { ConsoleOrPanel } from "@/onprem/Panel";

export default async function ConsoleLayout({ children }: { children: ReactNode }) {
  // Static build: no server to read the cookie; the browser asks the gateway. On the pod that is the
  // admin panel with local accounts, elsewhere the console session (onprem/Panel.tsx).
  if (process.env.ONVIZIT_STATIC_EXPORT === "1") return <ConsoleOrPanel>{children}</ConsoleOrPanel>;
  const { readSession } = await import("@/server/session");
  const session = await readSession();
  if (!session) redirect("/giris");
  return (
    <Shell name={session.name} roles={session.roles.map(roleLabel).join(", ")}>
      {children}
    </Shell>
  );
}
