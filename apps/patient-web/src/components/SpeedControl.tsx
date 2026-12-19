"use client";
import { useI18n } from "@/i18n/context";
import { RATE_STEPS, stepSpeechRate, useSpeechRate } from "@/lib/speechRate";

/**
 * "Daha yavaş | Konuşma hızı: Önerilen | Daha hızlı": the booth's voice one stop slower or faster (0.8x to
 * 1.6x, 1.2x by default). The pace is shown and announced as a word, never as a number. The change reaches
 * what is playing at once and lasts for this patient's session. The end of the range is marked with
 * aria-disabled (the button stays focusable).
 */
export function SpeedControl() {
  const { t } = useI18n();
  const s = t.speechRate;
  const rate = useSpeechRate();
  const at = Math.max(0, RATE_STEPS.indexOf(rate as (typeof RATE_STEPS)[number]));
  const slowest = at === 0;
  const fastest = at === RATE_STEPS.length - 1;
  return (
    <div className="pw-speed glass-pill" role="group" aria-label={s.group} data-rate={rate}>
      <button type="button" className="pw-speed__btn glass-interactive" aria-label={s.slower} aria-disabled={slowest || undefined} onClick={() => !slowest && stepSpeechRate(-1)}>
        <span className="pw-speed__glyph" aria-hidden="true">
          −
        </span>
      </button>
      <span className="pw-speed__value">
        <span className="pw-speed__title" aria-hidden="true">
          {s.group}
        </span>
        <span className="pw-speed__name" role="status">
          {s.names[at]}
        </span>
      </span>
      <button type="button" className="pw-speed__btn glass-interactive" aria-label={s.faster} aria-disabled={fastest || undefined} onClick={() => !fastest && stepSpeechRate(1)}>
        <span className="pw-speed__glyph" aria-hidden="true">
          +
        </span>
      </button>
    </div>
  );
}
