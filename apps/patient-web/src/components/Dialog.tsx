"use client";
import { useEffect, useId, useRef, type ReactNode } from "react";

/**
 * Minimal modal dialog on the native <dialog> element (focus trap handled by the browser).
 * `dismissible={false}`: Escape and backdrop taps do nothing; only the dialog's own buttons close it.
 */
export function Dialog({
  open,
  title,
  children,
  onClose,
  dismissible = true,
  role,
  variant = "center",
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  onClose: () => void;
  dismissible?: boolean;
  role?: "dialog" | "alertdialog";
  /** `sheet`: docked to the bottom edge (finish.css), for quick confirmations. */
  variant?: "center" | "sheet";
}) {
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
      className={variant === "sheet" ? "pw-dialog fin-sheet glass-thick" : "pw-dialog glass-thick"}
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
          <h2 id={id} className="pw-card-title">
            {title}
          </h2>
          {children}
        </>
      ) : null}
    </dialog>
  );
}
