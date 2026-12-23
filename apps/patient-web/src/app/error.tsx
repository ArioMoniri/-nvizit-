"use client";
import { useEffect } from "react";
import { InlineError } from "@onvizit/ui";
import { dictFor, toLang } from "@/i18n";
import { IDLE_WARN_MS } from "@/hooks/useKiosk";
import { resetBooth } from "@/lib/reset";

/**
 * Error fallback (RB-66): an unexpected fault never leaves a patient's screen up. The booth starts over at
 * the T.C. entry, at once on "Tekrar deneyin" and on its own after 30 s; the session stays on the server.
 */
export default function BoothError() {
  // The screen's own language (the session's, set on <html> by the I18nProvider): a patient never meets a
  // Turkish error in an English, Arabic or Russian session.
  const t = dictFor(toLang(typeof document === "undefined" ? "tr" : document.documentElement.lang));
  useEffect(() => {
    const timer = window.setTimeout(() => void resetBooth(), IDLE_WARN_MS);
    return () => window.clearTimeout(timer);
  }, []);
  return (
    <main className="pw-main">
      <div className="pw-panel">
        <InlineError title={t.common.errorGeneric} onRetry={() => void resetBooth()} retryLabel={t.common.retry} />
      </div>
    </main>
  );
}
