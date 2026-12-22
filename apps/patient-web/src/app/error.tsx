"use client";
import { useEffect } from "react";
import { InlineError } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { IDLE_WARN_MS } from "@/hooks/useKiosk";
import { resetBooth } from "@/lib/reset";

/**
 * Error fallback (RB-66): an unexpected fault never leaves a patient's screen up. The booth starts over at
 * the T.C. entry, at once on "Tekrar deneyin" and on its own after 30 s; the session stays on the server.
 */
export default function BoothError() {
  useEffect(() => {
    const timer = window.setTimeout(() => void resetBooth(), IDLE_WARN_MS);
    return () => window.clearTimeout(timer);
  }, []);
  return (
    <main className="pw-main">
      <div className="pw-panel">
        <InlineError title={tr.common.errorGeneric} onRetry={() => void resetBooth()} retryLabel={tr.common.retry} />
      </div>
    </main>
  );
}
