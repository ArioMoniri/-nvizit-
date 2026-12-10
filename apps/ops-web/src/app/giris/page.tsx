import { Card, EmptyState } from "@onvizit/ui";
import type { Metadata } from "next";
import { safeReturnTo } from "@/server/returnTo";

export const metadata: Metadata = { title: "Giriş" };

const REASONS: Record<string, string> = {
  anahtar: "Bu konsola yalnızca güvenlik anahtarı (WebAuthn) ile girilebilir. Lütfen anahtarınızla yeniden giriş yapın.",
  rol: "Hesabınızın izleme merkezi rolü yok. Erişim için platform operatörüne başvurun.",
  sure: "Oturumunuz sona erdi. Devam etmek için yeniden giriş yapın.",
  hata: "Giriş tamamlanamadı. Lütfen yeniden deneyin.",
};

export default async function LoginPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const reason = typeof sp.neden === "string" ? REASONS[sp.neden] : undefined;
  const back = safeReturnTo(typeof sp.geri === "string" ? sp.geri : "/");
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
        <a className="ov-btn ov-btn--primary ov-btn--md ops-primary ops-login__btn" href={`/bff/auth/login?geri=${encodeURIComponent(back)}`}>
          Güvenlik anahtarıyla giriş yap
        </a>
      </Card>
    </main>
  );
}
