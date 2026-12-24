"use client";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { useI18n } from "@/i18n/context";
import { REPORT_CATEGORIES, type ReportCategory } from "@/lib/api";
import { NOTE_MAX, recentLines, reportLine, type SpokenLine } from "@/lib/lineTiming";
import { useLargeText } from "@/lib/textSize";
import { Ico, Tick, type LineIcon } from "./icons";

/** How long the sheet says thank you before it closes by itself. */
export const SENT_MS = 2200;
const ICONS: Record<ReportCategory, LineIcon> = {
  pronunciation: "speak",
  question: "ask",
  media: "noSound",
  other: "more",
};
const FOCUSABLE = "button:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])";

export type ReportClosed = "cancel" | "sent";

/**
 * RB-57: the "report a problem" sheet, in owner decision 121's signed words only (#328's newer labels wait on
 * the owner's sign-off, 2026-12-24). The line being reported is the last one said, taken when the sheet opens,
 * and sent with the report (never shown: its label is not signed); the reasons are large cards in one column, a
 * radio group, never cut short; a short note is optional (at most 200 characters: the api de-identifies it).
 * "Vazgeç" and "Gönder" share the bottom row; "Gönder" waits for a reason. After sending the sheet says thank
 * you in place, then closes (`onClose("sent")`), and the host returns focus to the question.
 *
 * A modal dialog: the page behind is inert (native `showModal`), Tab stays inside, Escape and the system back
 * gesture close it. The interview goes on underneath: nothing is answered or paused from here. No voice note.
 */
export function ReportLine({
  open,
  onClose,
  speaker,
  screen,
  itemId,
  focusAfter,
}: {
  open: boolean;
  onClose: (how: ReportClosed) => void;
  /** Who says the question on screen, for a line that did not tell. */
  speaker: "viva" | "vida" | "vela" | null;
  /** The booth screen, sent with the report. */
  screen?: string | null;
  /** The question on screen, for a report when no line was said yet. */
  itemId?: string | null;
  /** Unused while #328's replay label waits on the owner's sign-off (kept for its callers). */
  onReplay?: (line: SpokenLine) => void;
  /** Where focus goes once the sheet has closed (after the browser's own return to the opener). */
  focusAfter?: (how: ReportClosed) => HTMLElement | null | undefined;
}) {
  const { t } = useI18n();
  const r = t.stage.report;
  const [large] = useLargeText();
  const ids = useId();
  const ref = useRef<HTMLDialogElement | null>(null);
  const radios = useRef<(HTMLButtonElement | null)[]>([]);
  const [lines, setLines] = useState<readonly SpokenLine[]>([]);
  const [category, setCategory] = useState<ReportCategory | null>(null);
  const [note, setNote] = useState("");
  const [phase, setPhase] = useState<"form" | "sending" | "sent" | "failed">("form");
  const closeRef = useRef(onClose);
  const focusRef = useRef(focusAfter);
  const how = useRef<ReportClosed>("cancel");
  useEffect(() => {
    closeRef.current = onClose;
    focusRef.current = focusAfter;
  });
  const close = (closed: ReportClosed) => {
    how.current = closed;
    closeRef.current(closed);
  };

  // A fresh sheet each time it opens, with the lines said up to now (set while rendering, not in an effect).
  const [shown, setShown] = useState(false);
  if (open !== shown) {
    setShown(open);
    if (open) {
      setLines([...recentLines()]);
      setCategory(null);
      setNote("");
      setPhase("form");
    }
  }

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      if (typeof d.showModal === "function") d.showModal();
      else d.setAttribute("open", "");
      // The first reason takes focus: the one thing to do here.
      requestAnimationFrame(() => radios.current[0]?.focus());
    }
    if (!open && d.open) {
      d.close();
      focusRef.current?.(how.current)?.focus();
    }
  }, [open]);

  // The thank-you stays a moment, then the sheet closes by itself.
  useEffect(() => {
    if (phase !== "sent") return;
    const id = setTimeout(() => close("sent"), SENT_MS);
    return () => clearTimeout(id);
  }, [phase]);

  const line = lines[0] ?? null;
  const busy = phase === "sending";

  const send = async () => {
    if (!category || busy) return;
    setPhase("sending");
    const ok = await reportLine(category, note, { line, speaker, itemId, screen });
    setPhase(ok ? "sent" : "failed");
  };

  const cancel = () => {
    if (busy) return;
    close(phase === "sent" ? "sent" : "cancel");
  };

  /** Arrow keys move the choice through the cards (the radio group's own keys); Home and End jump. */
  const onRadioKey = (e: KeyboardEvent<HTMLButtonElement>, i: number) => {
    const rtl = typeof document !== "undefined" && document.documentElement.dir === "rtl";
    const step: Record<string, number> = { ArrowDown: 1, ArrowUp: -1, ArrowRight: rtl ? -1 : 1, ArrowLeft: rtl ? 1 : -1 };
    const n = REPORT_CATEGORIES.length;
    const next = e.key === "Home" ? 0 : e.key === "End" ? n - 1 : e.key in step ? (i + step[e.key]! + n) % n : null;
    if (next === null) return;
    e.preventDefault();
    setCategory(REPORT_CATEGORIES[next]!);
    radios.current[next]?.focus();
  };

  /** Tab and Shift+Tab go round inside the sheet. */
  const onKey = (e: KeyboardEvent<HTMLDialogElement>) => {
    if (e.key !== "Tab") return;
    // Only what Tab can reach: the radio group's unchosen cards (tabIndex -1) are not its ends.
    const all = [...(ref.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? [])].filter((el) => el.tabIndex >= 0 && (el.offsetParent !== null || el === document.activeElement));
    if (all.length === 0) return;
    const first = all[0]!;
    const last = all[all.length - 1]!;
    const here = document.activeElement;
    if (e.shiftKey && (here === first || !ref.current?.contains(here))) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && (here === last || !ref.current?.contains(here))) {
      e.preventDefault();
      first.focus();
    }
  };

  const tabbable = (i: number) => (category ? REPORT_CATEGORIES[i] === category : i === 0);

  return (
    <dialog
      ref={ref}
      className="rp-sheet"
      role="dialog"
      aria-modal="true"
      aria-labelledby={`${ids}-title`}
      data-text={large ? "large" : undefined}
      data-phase={phase}
      onKeyDown={onKey}
      onCancel={(e) => {
        // Escape or the system back gesture: the same as "Vazgeç" (never while the report is on its way).
        e.preventDefault();
        cancel();
      }}
    >
      {open ? (
        <div className="rp-sheet__in">
          <h2 id={`${ids}-title`} className="rp-title">
            {r.title}
          </h2>
          {phase === "sent" ? (
            <div className="rp-done" role="status">
              <Tick className="rp-done__mark" />
              <p className="rp-done__text">{r.thanks}</p>
            </div>
          ) : (
            <>
              <div className="rp-body">
                <p id={`${ids}-rl`} className="rp-sub">
                  {r.body}
                </p>
                <div className="rp-reasons" role="radiogroup" aria-labelledby={`${ids}-rl`} aria-required="true">
                  {REPORT_CATEGORIES.map((c, i) => (
                    <button
                      key={c}
                      ref={(el) => {
                        radios.current[i] = el;
                      }}
                      type="button"
                      role="radio"
                      aria-checked={category === c}
                      tabIndex={tabbable(i) ? 0 : -1}
                      className="rp-reason"
                      data-reason={c}
                      onClick={() => setCategory(c)}
                      onKeyDown={(e) => onRadioKey(e, i)}
                    >
                      <span className="rp-reason__ico" aria-hidden="true">
                        <Ico name={ICONS[c]} />
                      </span>
                      <span className="rp-reason__text">{r[c]}</span>
                      <span className="rp-reason__check" aria-hidden="true">
                        <Ico name="check" />
                      </span>
                    </button>
                  ))}
                </div>

                <label className="rp-sub rp-note__label" htmlFor={`${ids}-note`}>
                  {r.noteLabel}
                </label>
                <textarea
                  id={`${ids}-note`}
                  className="rp-note"
                  dir="auto"
                  maxLength={NOTE_MAX}
                  rows={2}
                  value={note}
                  onChange={(e) => setNote(e.target.value.slice(0, NOTE_MAX))}
                />
              </div>
              <div className="rp-foot">
                {phase === "failed" ? (
                  <p className="rp-failed" role="alert">
                    {r.failed}
                  </p>
                ) : null}
                <div className="rp-actions">
                  <button type="button" className="rp-btn rp-btn--secondary" disabled={busy} onClick={cancel}>
                    {r.cancel}
                  </button>
                  <button
                    type="button"
                    className="rp-btn rp-btn--primary"
                    aria-disabled={!category || busy}
                    aria-busy={busy || undefined}
                    onClick={() => void send()}
                  >
                    {r.send}
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      ) : null}
    </dialog>
  );
}
