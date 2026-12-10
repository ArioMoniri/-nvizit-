"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { AlarmTakeover, Button } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { tr } from "@/i18n/tr";
import { redTexts } from "@/lib/localize";
import { useClip } from "@/hooks/useClip";
import type { ScreenProps } from "@/booth/types";

/**
 * P7 Acil — full-screen calm red takeover with the verbatim RED script in the session language.
 * No playful motion. The booth stays here until staff signs in to acknowledge. Staff parts (the
 * Turkish copy of the script in non-Turkish sessions, the acknowledgement link) are always Turkish.
 */
export default function RedScreen({ state }: ScreenProps) {
  const { t, lang } = useI18n();
  const red = state.red;
  const text = red ? redTexts(red, lang) : null;
  const { play } = useClip();
  const stored = red?.clip_url ?? null;
  const said = text ? text.patient : t.red.body;
  // Always spoken: the stored clip, else the script through dynamic TTS in the session language.
  const [spoken, setSpoken] = useState<string | null>(null);
  const url = stored ?? spoken;

  useEffect(() => {
    if (stored) {
      play(stored);
      return;
    }
    let live = true;
    api.tts(said, lang).then(
      (r) => {
        if (!live || !r.clip_url) return;
        setSpoken(r.clip_url);
        play(r.clip_url);
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [stored, said, lang, play]);

  return (
    <main className="pw-red">
      <AlarmTakeover
        title={t.red.title}
        message={
          <>
            <p className="pw-red__script">{said}</p>
            {lang !== "tr" ? (
              <div className="pw-red__staff" lang="tr" dir="ltr">
                <p className="pw-red__staff-label">{tr.staff.redCopy}</p>
                <p>{text?.staff ?? tr.red.body}</p>
              </div>
            ) : null}
          </>
        }
        actions={
          <>
            {url ? (
              <Button variant="secondary" size="booth" onClick={() => play(url)}>
                {t.red.replay}
              </Button>
            ) : null}
            <a className="ov-btn ov-btn--secondary ov-btn--booth" href="/bff/auth/login?intent=red_ack" lang="tr" dir="ltr">
              <span className="ov-btn__label">{tr.staff.redAck}</span>
            </a>
          </>
        }
      />
    </main>
  );
}
