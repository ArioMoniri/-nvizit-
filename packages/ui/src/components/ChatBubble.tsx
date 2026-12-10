"use client";
import type { ReactNode } from "react";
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
  /** Accessible name of the typing indicator; default Turkish "<speaker> yazıyor". */
  pendingLabel?: string;
  className?: string;
};

/** One conversational turn. Assistant on the start side, patient on the end side (mirrors in RTL). */
export function ChatBubble({ role, children, speaker, at, pending, pendingLabel, className }: ChatBubbleProps) {
  const who = speaker ?? (role === "assistant" ? "Önvizit" : "Siz");
  return (
    <div className={cx("ov-bubble", `ov-bubble--${role}`, className)}>
      <span className="ov-sr-only">{who}: </span>
      <div className="ov-bubble__body">
        {pending ? (
          <span className="ov-dots" role="status" aria-label={pendingLabel ?? `${who} yazıyor`}>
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
    </div>
  );
}
