import { RuntimeConfigGate } from "@onvizit/ui/runtime";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { SessionShell } from "@/components/SessionShell";
import { Shell } from "@/components/Shell";
import { roleLabel } from "@/lib/labels";

export default async function ConsoleLayout({ children }: { children: ReactNode }) {
  // Static build: no server to read the cookie; the browser asks the gateway (components/SessionShell.tsx).
  if (process.env.ONVIZIT_STATIC_EXPORT === "1") {
    return (
      <RuntimeConfigGate>
        <SessionShell>{children}</SessionShell>
      </RuntimeConfigGate>
    );
  }
  const { readSession } = await import("@/server/session");
  const session = await readSession();
  if (!session) redirect("/giris");
  return (
    <Shell name={session.name} roles={session.roles.map(roleLabel).join(", ")}>
      {children}
    </Shell>
  );
}
