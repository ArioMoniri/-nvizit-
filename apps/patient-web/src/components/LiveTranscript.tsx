import { Fragment } from "react";
import { useI18n } from "@/i18n/context";

export interface LiveTranscriptProps {
  /** Finalised words from the recogniser. */
  finalText: string;
  /** Words still being recognised (may change). */
  partial: string;
  live: boolean;
  /** Shown before the first word arrives. */
  placeholder?: string;
  size?: "booth" | "body";
}

const words = (t: string) => t.split(/\s+/).filter(Boolean);

/**
 * Patient's words as they speak: final words solid, partial words soft, the newest word gently
 * lifted. Each word fades in once (CSS only). The full text is one live region for screen readers.
 */
export function LiveTranscript({ finalText, partial, live, placeholder, size = "booth" }: LiveTranscriptProps) {
  const { t } = useI18n();
  const fin = words(finalText);
  const part = words(partial);
  const total = fin.length + part.length;
  if (total === 0) {
    return <p className={`pw-live pw-live--${size} pw-live--empty`}>{placeholder ?? (live ? t.presence.listeningHint : "")}</p>;
  }
  return (
    <p className={`pw-live pw-live--${size}`} aria-live="polite" aria-busy={live}>
      {fin.map((w, i) => (
        <Fragment key={`f${i}`}>
          <span className={`pw-live__w is-final${live && part.length === 0 && i === total - 1 ? " is-last" : ""}`}>{w}</span>{" "}
        </Fragment>
      ))}
      {part.map((w, i) => (
        <Fragment key={`p${fin.length + i}`}>
          <span className={`pw-live__w is-partial${live && fin.length + i === total - 1 ? " is-last" : ""}`}>{w}</span>{" "}
        </Fragment>
      ))}
      {live ? <span className="pw-live__caret" aria-hidden="true" /> : null}
    </p>
  );
}
