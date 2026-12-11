"use client";
import type { ReactNode } from "react";
import { Icon } from "@onvizit/ui";

export type StatePhase = "idle" | "busy" | "done";

/**
 * A primary booth button that changes state in place: label → spinner + "…ing" → ✓ + done. All three
 * labels share one grid cell, so the width never jumps; only the active one is exposed to assistive
 * tech, and a polite status line says the busy and done states once.
 */
export function StateButton({
  phase,
  idle,
  busy,
  done,
  disabled,
  onClick,
  className,
}: {
  phase: StatePhase;
  idle: ReactNode;
  busy: string;
  done: string;
  disabled?: boolean;
  onClick: () => void;
  className?: string;
}) {
  const label = (p: StatePhase) => ({ "data-active": phase === p, "aria-hidden": phase === p ? undefined : true });
  return (
    <>
      <button
        type="button"
        className={["ov-btn ov-btn--primary ov-btn--booth pw-statebtn", className].filter(Boolean).join(" ")}
        data-phase={phase}
        disabled={disabled || phase !== "idle"}
        aria-busy={phase === "busy" || undefined}
        onClick={onClick}
      >
        <span className="pw-statebtn__labels">
          <span {...label("idle")}>{idle}</span>
          <span {...label("busy")}>
            <span className="ov-spinner" aria-hidden="true" />
            {busy}
          </span>
          <span {...label("done")}>
            <Icon name="check" size={26} className="pw-statebtn__check" />
            {done}
          </span>
        </span>
      </button>
      <span className="pw-sr-only pw-statebtn__status" role="status">
        {phase === "busy" ? busy : phase === "done" ? done : ""}
      </span>
    </>
  );
}

/** How long the done state stays before the screen moves on (0 under reduced motion). */
export const DONE_HOLD_MS = 600;
export const hold = (ms: number) => new Promise<void>((r) => window.setTimeout(r, ms));
