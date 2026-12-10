"use client";
import { useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useDialog, useMounted } from "../internal/useDialog";
import { usePresence } from "../internal/usePresence";
import { usePrefersReducedMotion } from "../motion";
import { Icon } from "../internal/icons";
import { cx } from "../internal/cx";

export type DrawerProps = {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  side?: "right" | "bottom";
  footer?: ReactNode;
  closeLabel?: string;
  children?: ReactNode;
  className?: string;
};

/** Modal side sheet with focus trap, Escape to close and focus restore. CSS-only motion (no JS animation runtime). */
export function Drawer({ open, onClose, title, description, side = "right", footer, closeLabel = "Kapat", children, className }: DrawerProps) {
  const panel = useRef<HTMLDivElement>(null);
  const mounted = useMounted();
  const reduced = usePrefersReducedMotion();
  const { rendered, closing } = usePresence(open, reduced ? 0 : 220);
  const titleId = useId();
  const descId = useId();
  useDialog(open, onClose, panel);
  if (!mounted || !rendered) return null;

  return createPortal(
    <div className="ov-layer" data-state={closing ? "closing" : "open"}>
      <div className="ov-scrim" onClick={onClose} />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        tabIndex={-1}
        className={cx("ov-drawer", `ov-drawer--${side}`, className)}
      >
        <div className="ov-drawer__head">
          <div>
            <h2 id={titleId} className="ov-drawer__title">
              {title}
            </h2>
            {description ? (
              <p id={descId} className="ov-drawer__desc">
                {description}
              </p>
            ) : null}
          </div>
          <button type="button" className="ov-icon-btn" onClick={onClose} aria-label={closeLabel}>
            <Icon name="close" size={20} />
          </button>
        </div>
        <div className="ov-drawer__body">{children}</div>
        {footer ? <div className="ov-drawer__foot">{footer}</div> : null}
      </div>
    </div>,
    document.body,
  );
}
