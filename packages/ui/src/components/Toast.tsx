"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Icon } from "../internal/icons";
import { statusStyle, type Status } from "./StatusBadge";
import { cx } from "../internal/cx";

export type ToastTone = Extract<Status, "ok" | "info" | "waiting" | "alarm">;

export type ToastProps = {
  tone?: ToastTone;
  title: ReactNode;
  description?: ReactNode;
  action?: { label: string; onClick: () => void };
  onDismiss?: () => void;
  dismissLabel?: string;
  className?: string;
};

/** A single notification. Alarm toasts use role="alert"; others are polite. */
export function Toast({ tone = "info", title, description, action, onDismiss, dismissLabel = "Kapat", className }: ToastProps) {
  const s = statusStyle[tone];
  return (
    <div className={cx("ov-toast", className)} data-role={s.role ?? "neutral"} role={tone === "alarm" ? "alert" : "status"}>
      <span className="ov-toast__icon">
        <Icon name={s.icon} size={18} />
      </span>
      <div className="ov-toast__body">
        <p className="ov-toast__title">{title}</p>
        {description ? <p className="ov-toast__desc">{description}</p> : null}
      </div>
      {action ? (
        <button type="button" className="ov-toast__action" onClick={action.onClick}>
          {action.label}
        </button>
      ) : null}
      {onDismiss ? (
        <button type="button" className="ov-icon-btn ov-icon-btn--sm" onClick={onDismiss} aria-label={dismissLabel}>
          <Icon name="close" size={16} />
        </button>
      ) : null}
    </div>
  );
}

type QueuedToast = Omit<ToastProps, "onDismiss"> & { id: number; duration: number };
type ToastApi = { show: (t: Omit<ToastProps, "onDismiss"> & { duration?: number }) => number; dismiss: (id: number) => void };

const ToastContext = createContext<ToastApi | null>(null);

/** Hosts the toast stack (bottom centre). Alarm toasts never auto-dismiss. */
export function ToastProvider({ children, label = "Bildirimler" }: { children: ReactNode; label?: string }) {
  const [items, setItems] = useState<QueuedToast[]>([]);
  const seq = useRef(0);
  const dismiss = useCallback((id: number) => setItems((xs) => xs.filter((x) => x.id !== id)), []);
  const show = useCallback<ToastApi["show"]>((t) => {
    const id = ++seq.current;
    const duration = t.duration ?? (t.tone === "alarm" ? 0 : 5000);
    setItems((xs) => [...xs.slice(-3), { ...t, id, duration }]);
    return id;
  }, []);
  const api = useMemo(() => ({ show, dismiss }), [show, dismiss]);
  return (
    <ToastContext.Provider value={api}>
      {children}
      <section className="ov-toast-region" aria-label={label}>
        {items.map((t) => (
          <div key={t.id} className="ov-toast-slot">
            <AutoDismiss ms={t.duration} onDone={() => dismiss(t.id)} />
            <Toast {...t} onDismiss={() => dismiss(t.id)} />
          </div>
        ))}
      </section>
    </ToastContext.Provider>
  );
}

function AutoDismiss({ ms, onDone }: { ms: number; onDone: () => void }) {
  const done = useRef(onDone);
  done.current = onDone;
  useEffect(() => {
    if (!ms) return;
    const t = window.setTimeout(() => done.current(), ms);
    return () => window.clearTimeout(t);
  }, [ms]);
  return null;
}

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used inside <ToastProvider>");
  return ctx;
}
