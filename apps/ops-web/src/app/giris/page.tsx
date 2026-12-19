import type { Metadata } from "next";
import { Suspense } from "react";
import { LoginCard } from "@/components/LoginCard";
import { loginReason } from "@/lib/loginReason";
import { LoginOrSignIn } from "@/onprem/Panel";
import { safeReturnTo } from "@/server/returnTo";

export const metadata: Metadata = { title: "Giriş" };

export default async function LoginPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  // Static build: there is no request, so the query string is read in the browser. The pod signs in
  // against local accounts, with a form; elsewhere the page links to the identity server.
  if (process.env.ONVIZIT_STATIC_EXPORT === "1") {
    return (
      <Suspense>
        <LoginOrSignIn />
      </Suspense>
    );
  }
  const sp = await searchParams;
  const reason = loginReason(typeof sp.neden === "string" ? sp.neden : undefined);
  const back = safeReturnTo(typeof sp.geri === "string" ? sp.geri : "/");
  return <LoginCard reason={reason} back={back} />;
}
