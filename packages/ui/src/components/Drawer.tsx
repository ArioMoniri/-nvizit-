"use client";
import { useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, m } from "motion/react";
import { MotionScope } from "../internal/MotionScope";
import { useDialog, useMounted } from "../internal/useDialog";
import { usePrefersReducedMotion } from "../motion";
import { motion as mt } from "../tokens";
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

/** Modal side sheet with focus trap, Escape to close and focus restore. */
export function Drawer({ open, onClose, title, description, side = "right", footer, closeLabel = "Kapat", children, className }: DrawerProps) {
  const panel = useRef<HTMLDivElement>(null);
  const mounted = useMounted();
  const reduced = usePrefersReducedMotion();
  const titleId = useId();
  const descId = useId();
  useDialog(open, onClose, panel);
  if (!mounted) return null;

  const offset = side === "right" ? { x: "100%" } : { y: "100%" };
  return createPortal(
    <MotionScope>
    <AnimatePresence>
      {open ? (
        <div className="ov-layer" key="drawer">
          <m.div
            className="ov-scrim"
            onClick={onClose}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: reduced ? 0 : mt.dur2 }}
          />
          <m.div
            ref={panel}
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
            aria-describedby={description ? descId : undefined}
            tabIndex={-1}
            className={cx("ov-drawer", `ov-drawer--${side}`, className)}
            initial={reduced ? { opacity: 0 } : offset}
            animate={reduced ? { opacity: 1 } : { x: 0, y: 0 }}
            exit={reduced ? { opacity: 0 } : offset}
            transition={reduced ? { duration: mt.dur1 } : mt.spring}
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
          </m.div>
        </div>
      ) : null}
    </AnimatePresence>
    </MotionScope>,
    document.body,
  );
}
