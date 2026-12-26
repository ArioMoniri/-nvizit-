"use client";
import { useEffect } from "react";
import { Button, Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { useReadAloud, type ReadAloudOptions } from "@/hooks/useReadAloud";
import { ReadAlongText } from "@/components/ReadAlongText";

/**
 * A text with "Dinle": the booth reads it aloud and the read-along follows the voice letter by letter
 * (ReadAlongText, hooks/useReadAloud.ts). "Durdur" pauses where the voice is (the line stays marked) and
 * "Dinle" goes on from there; a tap on a sentence reads again from it. Only played, never recorded.
 */
export function ReadAloud({
  text,
  fetchClip,
  reading = null,
  fetchTiming,
  disabled = false,
  className,
}: ReadAloudOptions & { disabled?: boolean; className?: string }) {
  const { t, lang } = useI18n();
  const ra = useReadAloud({ text, fetchClip, reading, ...(fetchTiming ? { fetchTiming } : {}) });
  const { pause } = ra;
  useEffect(() => {
    if (disabled) pause();
  }, [disabled, pause]);
  const busy = ra.state === "loading" || ra.state === "playing";
  return (
    <>
      <ReadAlongText
        text={text}
        current={null}
        position={ra.position}
        subscribe={ra.subscribe}
        lang={lang}
        className={className}
        onSentence={disabled ? undefined : ra.fromSentence}
        onScrollAhead={ra.scrolledAhead}
        hint={t.readback.fromHereHint}
      />
      <div className="pw-listen" data-readalong-source={ra.source ?? undefined}>
        <Button
          variant="secondary"
          size="booth"
          className="pw-listen__btn"
          disabled={disabled}
          aria-pressed={busy}
          icon={<Icon name={busy ? "stop" : "speaker"} size={22} aria-hidden="true" />}
          onClick={() => (busy ? ra.pause() : ra.play())}
        >
          {busy ? t.readback.listenStop : t.readback.listen}
        </Button>
        <p className="pw-listen__hint" aria-live="polite">
          {ra.state === "failed" ? t.readback.listenFailed : t.readback.listenHint}
        </p>
      </div>
    </>
  );
}
