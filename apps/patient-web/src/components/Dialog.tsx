"use client";
import { useEffect, useId, useRef, type ReactNode } from "react";

/** Minimal modal dialog on the native <dialog> element (focus trap and Escape handled by the browser). */
export function Dialog({ open, title, children, onClose }: { open: boolean; title: string; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement | null>(null);
  const id = useId();
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal?.();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} className="pw-dialog" aria-labelledby={id} onClose={onClose} onCancel={onClose}>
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
