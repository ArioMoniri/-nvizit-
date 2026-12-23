import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Bu sayfa yok" };

/**
 * The page for an address that is no page (the static export's 404.html, served with status 404): a title,
 * one line and the way back. Plain markup: no session is read here.
 */
export default function NotFoundPage() {
  return (
    <main className="ops-login onp-notfound" id="icerik-ana">
      <h1>Bu sayfa yok</h1>
      <p>Adres panelde bir sayfaya karşılık gelmiyor. Menüden ya da aramadan istediğiniz sayfayı açın.</p>
      <p>
        <Link className="ops-btn ops-btn--primary ops-btn--sm" href="/">
          Genel bakışa dön
        </Link>
      </p>
    </main>
  );
}
