"use client";
import { useEffect } from "react";
import { Button } from "@onvizit/ui";
import { apiUrl } from "@onvizit/ui/runtime";
import { useI18n } from "@/i18n/context";
import { tr } from "@/i18n/tr";
import type { ScreenProps } from "@/booth/types";

/**
 * RED core (owner instruction 2026-12-12): staff were alerted when RED was decided; while they come the
 * patient answers a few core questions under this calm, persistent banner. "Durdur, görevliyi bekle" ends
 * the questions at once (the RED screen follows); staff sign in from here as on the RED screen. When the
 * api's time for the core is up the booth reads the state again and the api moves it to the RED screen.
 */
export function RedCoreBanner({ sessionId, state, act, refresh }: Pick<ScreenProps, "sessionId" | "state" | "act" | "refresh">) {
  const { t } = useI18n();
  const left = state.red_core?.time_left_s ?? null;

  useEffect(() => {
    if (left === null) return;
    // One second after the api's limit: GET state ends the core there (the api's clock decides, never ours).
    const id = window.setTimeout(() => void refresh(), (left + 1) * 1000);
    return () => window.clearTimeout(id);
  }, [state, left, refresh]);

  return (
    <aside className="pw-redcore" role="status" aria-live="polite" data-testid="red-core-banner">
      <div className="pw-redcore__text">
        <p className="pw-redcore__title">{t.redCore.banner}</p>
        <p className="pw-redcore__sub">{t.redCore.bannerSub}</p>
      </div>
      <div className="pw-redcore__actions">
        <Button variant="primary" size="lg" onClick={() => void act((a) => a.stopRedCore(sessionId))}>
          {t.redCore.stop}
        </Button>
        <a className="ov-btn ov-btn--quiet ov-btn--lg" href={apiUrl("/bff/auth/login?intent=red_ack")} lang="tr" dir="ltr">
          <span className="ov-btn__label">{tr.staff.redAck}</span>
        </a>
      </div>
    </aside>
  );
}
