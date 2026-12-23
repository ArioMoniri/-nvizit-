"use client";
import { forwardRef, useEffect, useRef, type MutableRefObject } from "react";
import { useI18n } from "@/i18n/context";
import { Ico } from "./icons";

/**
 * RB-57: the booth's "Sorun bildir" entry: a labelled button (icon and text, at least 48 px), in one fixed place
 * of the stage's control row on every stage screen. It opens the report sheet (`ReportLine`); the screen that
 * hosts it hides it on the RED screen and while reports are switched off. Self-contained, so the control row
 * can move it without touching the sheet.
 */
export const ReportIssueButton = forwardRef<HTMLButtonElement, { onOpen: () => void; open?: boolean; hidden?: boolean }>(function ReportIssueButton({ onOpen, open = false, hidden = false }, ref) {
  const { t } = useI18n();
  const own = useRef<HTMLButtonElement | null>(null);
  // The row lets the journey capsule give way by the pill's own width (report.css, `--rp-w`), in any language.
  useEffect(() => {
    const el = own.current;
    const row = el?.closest<HTMLElement>(".sg-top");
    if (!el || !row || typeof ResizeObserver === "undefined") return;
    const put = () => row.style.setProperty("--rp-w", `${Math.ceil(el.offsetWidth)}px`);
    put();
    const watch = new ResizeObserver(put);
    watch.observe(el);
    return () => {
      watch.disconnect();
      row.style.removeProperty("--rp-w");
    };
  }, [hidden]);
  if (hidden) return null;
  const setRef = (el: HTMLButtonElement | null) => {
    own.current = el;
    if (typeof ref === "function") ref(el);
    else if (ref) (ref as MutableRefObject<HTMLButtonElement | null>).current = el;
  };
  return (
    <button ref={setRef} type="button" className="rp-entry" aria-haspopup="dialog" aria-expanded={open} data-report-entry="" onClick={onOpen}>
      <Ico name="flag" className="rp-entry__ico" />
      <span className="rp-entry__label">{t.stage.report.open}</span>
    </button>
  );
});
