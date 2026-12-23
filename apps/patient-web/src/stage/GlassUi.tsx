"use client";
import { useEffect, useId, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Ico, type LineIcon } from "./icons";
import "./glass-ui.css";

/**
 * The booth's shared controls on the liquid-glass + squircle system (style: glass-ui.css). Everything a
 * patient presses or reads in a pop-up is one of these, so a button, a chip, a dialog or a notice looks and
 * behaves the same on every screen:
 *
 * - `GlassButton`: primary (the one accent), quiet (frosted glass) or plain (text only); 56 px or taller,
 *   a squircle (the same superellipse as the icons), a visible focus ring.
 * - `SquircleChip`: a choice (radio, checkbox or toggle) as a frosted squircle; the chosen one fills.
 * - `GlassDialog` / `GlassSheet`: the native modal `<dialog>` on the glass material (blur, milky tint,
 *   specular rim, inner light), centred or docked to the bottom.
 * - `GlassNotice`: an inline state card (an error, what to do next, its actions).
 *
 * Where the GPU is weak (`.stg[data-power="low"]`), transparency is reduced or contrast raised, the glass is
 * a solid white surface with a hairline: no backdrop filter.
 */
const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export type GlassTone = "primary" | "quiet" | "plain";

export function GlassButton({
  tone = "quiet",
  icon,
  wide,
  className,
  children,
  ...rest
}: {
  tone?: GlassTone;
  icon?: LineIcon;
  /** Takes the row's width. */
  wide?: boolean;
  children: ReactNode;
} & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" className={cx("gl-btn", `gl-btn--${tone}`, wide && "gl-btn--wide", className)} data-ui="glass-button" {...rest}>
      {icon ? <Ico name={icon} className="gl-btn__ico" /> : null}
      <span className="gl-btn__label">{children}</span>
    </button>
  );
}

export function SquircleChip({
  selected = false,
  role = "radio",
  className,
  children,
  ...rest
}: {
  selected?: boolean;
  role?: "radio" | "checkbox" | "button";
  children: ReactNode;
} & Omit<ButtonHTMLAttributes<HTMLButtonElement>, "role">) {
  const state = role === "button" ? { "aria-pressed": selected } : { "aria-checked": selected };
  return (
    <button type="button" role={role} className={cx("gl-chip", selected && "is-on", className)} data-ui="squircle-chip" {...state} {...rest}>
      {children}
    </button>
  );
}

export interface GlassDialogProps {
  open: boolean;
  title: string;
  children: ReactNode;
  onClose: () => void;
  /** `false`: Escape and backdrop taps do nothing; only the dialog's own buttons close it. */
  dismissible?: boolean;
  role?: "dialog" | "alertdialog";
  /** `sheet`: docked to the bottom edge, for quick confirmations and reports. */
  variant?: "center" | "sheet";
}

/** The modal on the native `<dialog>` (the browser traps focus), on the glass material. */
export function GlassDialog({ open, title, children, onClose, dismissible = true, role, variant = "center" }: GlassDialogProps) {
  const ref = useRef<HTMLDialogElement | null>(null);
  const id = useId();
  const openRef = useRef(open);
  useEffect(() => {
    openRef.current = open;
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal?.();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      // The older class names stay: the chat booth's stylesheets and tests still read them.
      className={cx("pw-dialog", variant === "sheet" && "fin-sheet", "glass-thick", "gl-dialog", "gl-surface", `gl-dialog--${variant}`)}
      data-ui="glass-dialog"
      role={role}
      aria-labelledby={id}
      aria-modal={open ? true : undefined}
      // Not light-dismissable: the browser default for modal dialogs, made explicit.
      {...{ closedby: dismissible ? "closerequest" : "none" }}
      onCancel={(e) => {
        if (!dismissible) {
          e.preventDefault();
          return;
        }
        onClose();
      }}
      onClose={() => {
        // Some browsers force-close on a repeated Escape; reopen a non-dismissible dialog.
        if (!dismissible && openRef.current) {
          ref.current?.showModal?.();
          return;
        }
        onClose();
      }}
    >
      {open ? (
        <>
          <h2 id={id} className="pw-card-title gl-dialog__title">
            {title}
          </h2>
          {children}
        </>
      ) : null}
    </dialog>
  );
}

/** The bottom sheet: a `GlassDialog` docked to the bottom edge. */
export function GlassSheet(props: Omit<GlassDialogProps, "variant">) {
  return <GlassDialog {...props} variant="sheet" />;
}

/**
 * An inline state card: a title, one sentence on what to do, an optional smaller hint, and its actions.
 * `alert`: announced at once (an error the patient caused or must act on); otherwise a polite status.
 * `surface={false}` inside a glass that is already there (the stage's tray): no glass on glass.
 */
export function GlassNotice({
  title,
  body,
  hint,
  actions,
  alert = true,
  surface = true,
  className,
  children,
  ...rest
}: {
  surface?: boolean;
  title: string;
  body: ReactNode;
  hint?: ReactNode;
  actions?: ReactNode;
  alert?: boolean;
  className?: string;
  children?: ReactNode;
} & Omit<React.HTMLAttributes<HTMLElement>, "title" | "className" | "children">) {
  const id = useId();
  return (
    <section className={cx(surface && "gl-surface", "gl-notice", className)} data-ui="glass-notice" role={alert ? "alert" : "status"} aria-labelledby={`${id}-t`} {...rest}>
      <span className="gl-notice__badge" aria-hidden="true">
        !
      </span>
      <div className="gl-notice__text">
        <p className="gl-notice__title" id={`${id}-t`}>
          {title}
        </p>
        <p className="gl-notice__body">{body}</p>
        {hint ? <p className="gl-notice__hint">{hint}</p> : null}
        {children}
      </div>
      {actions ? <div className="gl-notice__acts">{actions}</div> : null}
    </section>
  );
}
