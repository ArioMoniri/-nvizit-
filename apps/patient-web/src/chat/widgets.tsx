"use client";
import { useId, useRef, useState, type KeyboardEvent } from "react";
import { Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { intlLocale } from "@/i18n/format";
import type { Question } from "@/lib/schemas";
import { isoDay } from "./spoken";

/** 0–10 scale as one row of large numbered keys, calm green to red, words at 0, 5 and 10; the chosen key turns ink with a check. */
export function ScaleRow({ label, onPick }: { /** Unnamed inside an answer group that is named already. */ label?: string; onPick: (n: number) => void }) {
  const { t } = useI18n();
  const [chosen, setChosen] = useState<number | null>(null);
  const words: Record<number, string> = { 0: t.chat.scaleLabels.low, 5: t.chat.scaleLabels.mid, 10: t.chat.scaleLabels.high };
  return (
    <div className="pw-scale" role="group" aria-label={label}>
      {Array.from({ length: 11 }, (_, n) => (
        <div key={n} className="pw-scale__cell">
          <button
            type="button"
            className="pw-scale__key"
            data-n={n}
            style={{ ["--n" as string]: n }}
            aria-label={words[n] ? `${n}, ${words[n]}` : String(n)}
            aria-pressed={chosen === n}
            onClick={() => {
              setChosen(n);
              onPick(n);
            }}
          >
            {chosen === n ? <Icon name="check" size={18} className="pw-scale__check" /> : null}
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

/** Yes / No as two big cells (icon + word); the word is the name. "Bilmiyorum" stays on the escape row. */
export function YesNoCells({ label, onPick }: { /** Unnamed inside an answer group that is named already. */ label?: string; onPick: (v: "yes" | "no") => void }) {
  const { t } = useI18n();
  const [chosen, setChosen] = useState<"yes" | "no" | null>(null);
  const cell = (v: "yes" | "no", word: string, icon: "check" | "close") => (
    <button
      type="button"
      className="chatx-yn__cell"
      data-v={v}
      aria-pressed={chosen === v}
      onClick={() => {
        setChosen(v);
        onPick(v);
      }}
    >
      <Icon name={icon} size={30} aria-hidden="true" />
      {word}
    </button>
  );
  return (
    <div className="chatx-yn" role="group" aria-label={label}>
      {cell("yes", t.chat.yes, "check")}
      {cell("no", t.chat.no, "close")}
    </div>
  );
}

/** The pack's onset item (`single_choice` with these codes only) gets the date strip; any other choice keeps chips. */
export const ONSET_CODES = ["today", "yesterday", "few_days", "weeks", "months"] as const;
export function isOnset(q: Question): boolean {
  return q.kind === "single_choice" && !q.examples?.length && q.options.length >= 2 && q.options.every((o) => (ONSET_CODES as readonly string[]).includes(o.code));
}

/**
 * Onset as one strip of large cells, in the pack's own words (no calendar, no invented spans). "Bugün"
 * carries today's weekday as a small top line. A radiogroup: arrow keys move the choice (visual order,
 * so RTL flips), Enter/Space or a tap answers.
 */
export function OnsetStrip({ q, onPick, today = new Date() }: { q: Question; onPick: (code: string, label: string) => void; today?: Date }) {
  const { lang, t } = useI18n();
  // Nothing is chosen until the patient chooses (no preselected answer); the first cell takes the tab stop.
  const [sel, setSel] = useState<number | null>(null);
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const weekday = new Intl.DateTimeFormat(intlLocale(lang), { weekday: "long", timeZone: "Europe/Istanbul" }).format(today);
  const move = (e: KeyboardEvent<HTMLButtonElement>, i: number) => {
    const rtl = getComputedStyle(e.currentTarget).direction === "rtl";
    const step = e.key === (rtl ? "ArrowLeft" : "ArrowRight") || e.key === "ArrowDown" ? 1 : e.key === (rtl ? "ArrowRight" : "ArrowLeft") || e.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = (i + step + q.options.length) % q.options.length;
    setSel(next);
    refs.current[next]?.focus();
  };
  return (
    <div className="chatx-onset" role="radiogroup" aria-label={t.stage.field}>
      {q.options.map((o, i) => {
        const micro = o.code === "today" ? weekday : null;
        return (
          <button
            key={o.code}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            className="chatx-onset__cell"
            data-code={o.code}
            aria-checked={sel === i}
            aria-label={micro ? `${o.text_tr}, ${micro}` : undefined}
            tabIndex={(sel ?? 0) === i ? 0 : -1}
            onKeyDown={(e) => move(e, i)}
            onClick={() => {
              setSel(i);
              onPick(o.code, o.text_tr);
            }}
          >
            <span className="chatx-onset__micro" aria-hidden="true">
              {micro}
            </span>
            <span className="chatx-onset__main">{o.text_tr}</span>
            <span className="chatx-onset__dot" aria-hidden="true" />
          </button>
        );
      })}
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

/**
 * Pack revision 41 (owner decision 214, #445): the counts of a yes/no gate's page, one stepper row each, and one "Tamam" for all.
 * `onDone` gets item id → number.
 */
export function PageCounts({
  page,
  onDone,
}: {
  page: { text_tr: string; help_tr: string | null; items: { item_id: string; label_tr: string; min?: number | null; max?: number | null }[] };
  onDone: (counts: Record<string, number>) => void;
}) {
  const { t } = useI18n();
  const [n, setN] = useState<Record<string, number>>(() => Object.fromEntries(page.items.map((i) => [i.item_id, i.min ?? 0])));
  const id = useId();
  return (
    <div className="pw-pagecounts" role="group" aria-labelledby={id}>
      <p id={id} className="pw-pagecounts__text">
        {page.text_tr}
      </p>
      {page.items.map((i) => {
        const v = n[i.item_id] ?? 0;
        const min = i.min ?? 0;
        const max = i.max ?? 99;
        return (
          <div key={i.item_id} className="pw-stepper" role="group" aria-label={i.label_tr}>
            <span className="pw-pagecounts__label">{i.label_tr}</span>
            <button type="button" className="pw-stepper__btn" aria-label={t.chat.stepperLess} disabled={v <= min} onClick={() => setN({ ...n, [i.item_id]: v - 1 })}>
              −
            </button>
            <output className="pw-stepper__value" aria-live="polite">
              {v}
            </output>
            <button type="button" className="pw-stepper__btn" aria-label={t.chat.stepperMore} disabled={v >= max} onClick={() => setN({ ...n, [i.item_id]: v + 1 })}>
              +
            </button>
          </div>
        );
      })}
      {page.help_tr ? <p className="pw-pagecounts__help">{page.help_tr}</p> : null}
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
