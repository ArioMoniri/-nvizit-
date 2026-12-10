"use client";
import { useId, useState } from "react";
import { Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import type { Question } from "@/lib/schemas";
import { isoDay } from "./spoken";

/** 0–10 scale as one row of large numbered keys, calm green to red, words at 0, 5 and 10. */
export function ScaleRow({ label, onPick }: { label: string; onPick: (n: number) => void }) {
  const { t } = useI18n();
  const words: Record<number, string> = { 0: t.chat.scaleLabels.low, 5: t.chat.scaleLabels.mid, 10: t.chat.scaleLabels.high };
  return (
    <div className="pw-scale" role="group" aria-label={label}>
      {Array.from({ length: 11 }, (_, n) => (
        <div key={n} className="pw-scale__cell">
          <button type="button" className="pw-scale__key" data-n={n} style={{ ["--n" as string]: n }} aria-label={words[n] ? `${n}, ${words[n]}` : String(n)} onClick={() => onPick(n)}>
            {n}
          </button>
          {words[n] ? (
            <span className="pw-scale__word" aria-hidden="true">
              {words[n]}
            </span>
          ) : null}
        </div>
      ))}
    </div>
  );
}

/** Small counts: − value + and "Tamam". */
export function Stepper({ q, onDone }: { q: Question; onDone: (n: number) => void }) {
  const { t } = useI18n();
  const min = q.min ?? 0;
  const max = q.max ?? 99;
  const [n, setN] = useState(min);
  const id = useId();
  return (
    <div className="pw-stepper" role="group" aria-labelledby={id}>
      <span id={id} className="pw-sr-only">
        {q.text_tr}
      </span>
      <button type="button" className="pw-stepper__btn" aria-label={t.chat.stepperLess} disabled={n <= min} onClick={() => setN(n - 1)}>
        −
      </button>
      <output className="pw-stepper__value" aria-live="polite">
        {n}
      </output>
      <button type="button" className="pw-stepper__btn" aria-label={t.chat.stepperMore} disabled={n >= max} onClick={() => setN(n + 1)}>
        +
      </button>
      <button type="button" className="pw-chip pw-chip--primary" onClick={() => onDone(n)}>
        <Icon name="check" size={22} />
        {t.chat.done}
      </button>
    </div>
  );
}

/** A large native date field (keyboard and screen-reader friendly), never in the future. */
export function DatePick({ onDone, today = new Date() }: { onDone: (iso: string) => void; today?: Date }) {
  const { t } = useI18n();
  const [v, setV] = useState("");
  const id = useId();
  return (
    <div className="pw-datepick">
      <label htmlFor={id} className="pw-datepick__label">
        {t.chat.datePick}
      </label>
      <input id={id} className="pw-datepick__input" type="date" max={isoDay(today)} value={v} onChange={(e) => setV(e.target.value)} />
      <button type="button" className="pw-chip pw-chip--primary" disabled={!v || v > isoDay(today)} onClick={() => onDone(v)}>
        {t.chat.done}
      </button>
    </div>
  );
}
