import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { Shell } from "@/components/Shell";
import { roleLabel } from "@/lib/labels";
import { readSession } from "@/server/session";

export default async function ConsoleLayout({ children }: { children: ReactNode }) {
  const session = await readSession();
  if (!session) redirect("/giris");
  return (
    <Shell name={session.name} roles={session.roles.map(roleLabel).join(", ")}>
      {children}
    </Shell>
  );
}
