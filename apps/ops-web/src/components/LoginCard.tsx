"use client";
import { Card, EmptyState } from "@onvizit/ui";
import { apiUrl } from "@onvizit/ui/runtime";
import { useSearchParams } from "next/navigation";
import { loginReason } from "@/lib/loginReason";
import { safeReturnTo } from "@/server/returnTo";

export function LoginCard({ reason, back }: { reason: string | undefined; back: string }) {
  return (
    <main className="ops-login ambient" id="icerik-ana">
      <Card variant="focal" padding="lg" className="ops-login__card glass-thick">
        <p className="ops-login__meta">Önvizit · Ops</p>
        <h1 className="ops-login__title">İzleme merkezi</h1>
        {reason ? (
          <div role="alert">
            <EmptyState compact icon="alert" title="Giriş gerekli" description={reason} />
          </div>
        ) : (
          <p className="ops-login__text">Güvenlik anahtarınızla giriş yapın. Hasta içeriği bu konsolda gösterilmez.</p>
        )}
        <a className="ov-btn ov-btn--primary ov-btn--md ops-primary ops-login__btn" href={apiUrl(`/bff/auth/login?geri=${encodeURIComponent(back)}`)}>
          Güvenlik anahtarıyla giriş yap
        </a>
      </Card>
    </main>
  );
}

/** Static build: the reason and the return path come from the address bar, in the browser. */
export function LoginScreen() {
  const sp = useSearchParams();
  return <LoginCard reason={loginReason(sp.get("neden"))} back={safeReturnTo(sp.get("geri") ?? "/")} />;
}
