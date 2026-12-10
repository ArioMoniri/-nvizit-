"use client";
import type { ReactNode } from "react";
import { motion } from "motion/react";
import { usePrefersReducedMotion } from "../motion";
import { motion as m } from "../tokens";
import { fmtTime } from "../format";
import { cx } from "../internal/cx";

export type ChatBubbleProps = {
  role: "assistant" | "patient";
  children?: ReactNode;
  /** Who is speaking, for screen readers ("Önvizit", "Siz"). */
  speaker?: string;
  at?: Date | string | number;
  /** Shows the three-dot "preparing" indicator instead of content. */
  pending?: boolean;
  className?: string;
};

/** One conversational turn. Assistant on the left, patient on the right in the accent tint. */
export function ChatBubble({ role, children, speaker, at, pending, className }: ChatBubbleProps) {
  const reduced = usePrefersReducedMotion();
  const who = speaker ?? (role === "assistant" ? "Önvizit" : "Siz");
  return (
    <motion.div
      className={cx("ov-bubble", `ov-bubble--${role}`, className)}
      initial={reduced ? { opacity: 0 } : { opacity: 0, y: 10, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={reduced ? { duration: m.dur1 } : m.spring}
    >
      <span className="ov-sr-only">{who}: </span>
      <div className="ov-bubble__body">
        {pending ? (
          <span className="ov-dots" role="status" aria-label={`${who} yazıyor`}>
            <span />
            <span />
            <span />
          </span>
        ) : (
          children
        )}
      </div>
      {at !== undefined ? (
        <time className="ov-bubble__time" dateTime={new Date(at).toISOString()}>
          {fmtTime(at)}
        </time>
      ) : null}
    </motion.div>
  );
}
