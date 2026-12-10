"use client";
import { useEffect } from "react";
import { Button } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { useClip } from "@/hooks/useClip";
import type { ScreenProps } from "@/booth/types";

/**
 * P7 Acil — full-screen calm red takeover with the verbatim RED script (`red.text_tr`).
 * No playful motion. The booth stays here until staff signs in to acknowledge.
 */
export default function RedScreen({ state }: ScreenProps) {
  const red = state.red;
  const clip = useClip();
  const { play } = clip;
  const url = red?.clip_url ?? null;

  useEffect(() => {
    if (url) play(url);
  }, [url, play]);

  return (
    <section className="pw-red" role="alertdialog" aria-modal="true" aria-labelledby="red-title" aria-describedby="red-script">
      <div className="pw-red__inner">
        <span className="pw-red__icon" aria-hidden="true" />
        <h1 id="red-title" className="pw-red__title">
          {tr.red.title}
        </h1>
        {red ? (
          <p id="red-script" className="pw-red__script">
            {red.text_tr}
          </p>
        ) : (
          <p id="red-script" className="pw-red__script">
            {tr.red.body}
          </p>
        )}
        <div className="pw-red__actions">
          {url ? (
            <Button variant="secondary" size="lg" onClick={() => play(url)}>
              {tr.red.replay}
            </Button>
          ) : null}
          <Button variant="secondary" size="lg" onClick={() => window.location.assign("/bff/auth/login?intent=red_ack")}>
            {tr.red.staff}
          </Button>
        </div>
      </div>
    </section>
  );
}
