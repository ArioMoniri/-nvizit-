"use client";
import type { ButtonHTMLAttributes, ReactNode } from "react";

export type AnswerButtonProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "type"> & {
  /** `toggle` renders aria-pressed (multi-select); otherwise a plain choice. */
  selected?: boolean;
  toggle?: boolean;
  /** Voice mode: the spoken answer matched this button. */
  suggested?: boolean;
  tone?: "default" | "quiet";
  children: ReactNode;
};

/** Large booth answer target (min 72 px). */
export function AnswerButton({ selected, toggle, suggested, tone = "default", className, children, ...rest }: AnswerButtonProps) {
  return (
    <button
      type="button"
      className={["pw-answer", tone === "quiet" && "pw-answer--quiet", selected && "is-selected", suggested && "is-suggested", className]
        .filter(Boolean)
        .join(" ")}
      aria-pressed={toggle ? !!selected : undefined}
      {...rest}
    >
      {toggle ? <span className="pw-answer__box" aria-hidden="true" /> : null}
      <span className="pw-answer__label">{children}</span>
    </button>
  );
}
