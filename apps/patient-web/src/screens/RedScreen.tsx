"use client";
import { useEffect } from "react";
import { AlarmTakeover, Button } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { useClip } from "@/hooks/useClip";
import type { ScreenProps } from "@/booth/types";

/**
 * P7 Acil — full-screen calm red takeover with the verbatim RED script (`red.text_tr`).
 * No playful motion. The booth stays here until staff signs in to acknowledge.
 */
export default function RedScreen({ state }: ScreenProps) {
  const red = state.red;
  const { play } = useClip();
  const url = red?.clip_url ?? null;

  useEffect(() => {
    if (url) play(url);
  }, [url, play]);

  return (
    <main className="pw-red">
      <AlarmTakeover
        title={tr.red.title}
        message={<p className="pw-red__script">{red ? red.text_tr : tr.red.body}</p>}
        actions={
          <>
            {url ? (
              <Button variant="secondary" size="booth" onClick={() => play(url)}>
                {tr.red.replay}
              </Button>
            ) : null}
            <a className="ov-btn ov-btn--secondary ov-btn--booth" href="/bff/auth/login?intent=red_ack">
              <span className="ov-btn__label">{tr.red.staff}</span>
            </a>
          </>
        }
      />
    </main>
  );
}
