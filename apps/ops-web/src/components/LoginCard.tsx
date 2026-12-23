"use client";
import { Card, EmptyState } from "@onvizit/ui";
import { BrandMark, OrbHalo } from "@onvizit/ui/brand";
import { apiUrl } from "@onvizit/ui/runtime";
import { useSearchParams } from "next/navigation";
import { loginReason } from "@/lib/loginReason";
import { safeReturnTo } from "@/server/returnTo";

export function LoginCard({ reason, back }: { reason: string | undefined; back: string }) {
  return (
    <main className="ops-login ambient" id="icerik-ana">
      <Card variant="focal" padding="lg" className="ops-login__card glass-thick">
        {/* Owner decision 156: the Ö-orb logo (its orb turns), and the halo around this card. */}
        <OrbHalo className="ops-login__halo" />
        <p className="ops-login__meta">
          <BrandMark variant="wordmark" live size={20} /> <span className="ops-login__product">· Ops</span>
        </p>
        <h1 className="ops-login__title">İzleme merkezi</h1>
        {reason ? (
          <div role="alert">
            <EmptyState compact icon="alert" title="Giriş gerekli" description={reason} />
          </div>
        ) : (
          <p className="ops-login__text">Güvenlik anahtarınızla giriş yapın. Hasta içeriği bu konsolda gösterilmez.</p>
        )}
        <a className="ops-btn ops-btn--primary ops-btn--lg ops-btn--full" href={apiUrl(`/bff/auth/login?geri=${encodeURIComponent(back)}`)}>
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
