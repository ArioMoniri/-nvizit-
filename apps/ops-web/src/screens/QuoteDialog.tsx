"use client";
import { Button } from "@/components/ui";
import { fmtNumber } from "@onvizit/ui/format";
import { PROVIDER_TR, QUALITY_TR, type Quote } from "@/lib/catalogue";

/**
 * The quote of a regeneration, shown before anything is sent (owner decisions 72, 110): what is rendered,
 * by which provider, at what cost and quality. Nothing starts without "Onayla ve başlat".
 */
export function QuoteDialog({ quote, onConfirm, onCancel }: { quote: Quote; onConfirm: () => void; onCancel: () => void }) {
  const what = quote.kind === "voice" ? "ses kaydı" : "video";
  return (
    <div role="alertdialog" aria-modal="false" aria-labelledby="ops-quote-title" className="ops-card glass-thick ops-catalogue__quote">
      <h2 id="ops-quote-title">Yenileme onayı</h2>
      <p>
        {fmtNumber(quote.item_count)} {what} yenilenecek
        {quote.kind === "voice" ? ` (${fmtNumber(quote.characters)} karakter)` : ""}. Sağlayıcı: {PROVIDER_TR[quote.provider] ?? quote.provider}
        {quote.paid ? " (ücretli)" : " (ücretsiz, kurum içi)"}.
        {quote.credits !== null ? ` Tahmini tutar: ${fmtNumber(quote.credits, { digits: 2 })} kredi (satır başına 18,48).` : ""}
      </p>
      {quote.quality ? (
        // Owner decision 110: the master's quality; the booth keeps playing its own copy (MP3 / 720 px).
        <p className="ops-sub" data-quality={quote.quality}>
          {quote.upgrade ? "Daha yüksek kalitede yeniden üretim: aynı metin, aynı ses; " : ""}
          ana kopya kalitesi: {QUALITY_TR[quote.quality] ?? quote.quality}. Eski kopyalar, yenileri doğrulanana kadar korunur.
          {quote.other_speaker ? ` Başka bir sağlayıcının sesiyle konuşan ${fmtNumber(quote.other_speaker)} satır dışarıda bırakıldı.` : ""}
          {quote.more ? ` Kalan ${fmtNumber(quote.more)} satır bir sonraki işte.` : ""}
        </p>
      ) : null}
      {quote.cap ? (
        <p className="ops-sub">
          Günlük sınır: {fmtNumber(quote.cap.limit)} {quote.kind === "voice" ? "karakter" : "video"} · bugün kullanılan {fmtNumber(quote.cap.used)} · kalan {fmtNumber(quote.cap.remaining)}
        </p>
      ) : null}
      {quote.vela_lines?.count ? (
        <p className="ops-sub" data-vela-lines={quote.vela_lines.count}>
          Bulut ses sağlayıcısı kapalı kalırsa bu satırlardan {fmtNumber(quote.vela_lines.count)} tanesini Vela (ekran dışı, kurum içi ses) söyler:{" "}
          {quote.vela_lines.keys.map((k, i) => (
            <span key={k}>
              {i ? ", " : ""}
              <code>{k}</code>
            </span>
          ))}
          {quote.vela_lines.count > quote.vela_lines.keys.length ? " …" : ""}
        </p>
      ) : null}
      {quote.within_cap ? null : <p role="alert">Bu iş günlük harcama sınırını aşıyor; başlatılamaz. Sınır, ayarlardan değiştirilebilir.</p>}
      <div className="ops-actions">
        {quote.confirm_token ? (
          <Button variant="primary" onClick={onConfirm}>
            Onayla ve başlat
          </Button>
        ) : null}
        <Button variant="tertiary" onClick={onCancel}>
          Vazgeç
        </Button>
      </div>
    </div>
  );
}
