"use client";
import { useCallback, useEffect, useId, useRef, useState, type PointerEvent } from "react";
import { Button } from "./Button";
import { SuccessMark } from "./SuccessMark";
import { cx } from "../internal/cx";

/** `p`: pen pressure 0..1, kept only when the device reports a real value (not the 0.5 default). */
export type SignaturePoint = { x: number; y: number; t: number; p?: number };
export type SignatureValue =
  | { kind: "drawn"; strokes: SignaturePoint[][]; dataUrl: string | null }
  | { kind: "typed"; text: string };

export type SignaturePadProps = {
  label: string;
  /** Instruction under the label. */
  hint?: string;
  onChange: (value: SignatureValue | null) => void;
  /** Shows the completion check once the signature has been accepted upstream. */
  complete?: boolean;
  completeLabel?: string;
  height?: number;
  clearLabel?: string;
  /** Removes the last stroke. */
  undoLabel?: string;
  /** Not yet signable (e.g. the patient has not confirmed the content); the pen is ignored. */
  disabled?: boolean;
  /** Keyboard alternative: type the full name instead of drawing. */
  typedLabel?: string;
  drawLabel?: string;
  /** Instruction in typed mode. */
  typedHint?: string;
  className?: string;
};

const INK_MIN = 1.4;
const INK_MAX = 4.2;
/** Ink width (CSS px) for a pen speed in px/ms: slow strokes are fuller, fast strokes thinner. */
export function inkWidth(velocity: number, pressure?: number): number {
  if (pressure !== undefined) return INK_MIN + (INK_MAX - INK_MIN) * Math.min(1, Math.max(0, pressure));
  return Math.min(INK_MAX, Math.max(INK_MIN, INK_MAX - velocity * 1.6));
}

/**
 * Pointer signature pad (mouse, pen, touch) with a typed-name alternative for keyboard and
 * assistive-technology users. Coordinates are normalised 0..1 so they replay at any size.
 * Ink: quadratic curves through stroke midpoints, width from pen pressure or speed, low-pass smoothed
 * (idea from the MIT-licensed Kokonut UI / ReUI signature pads on 21st.dev; no code copied). Undo pops a stroke.
 */
export function SignaturePad({
  label,
  hint = "Parmağınızla veya kalemle kutunun içine imzanızı atın.",
  onChange,
  complete = false,
  completeLabel = "İmzanız alındı",
  height = 200,
  clearLabel = "Temizle",
  undoLabel = "Geri al",
  disabled = false,
  typedLabel = "Klavye ile imzala",
  drawLabel = "Çizerek imzala",
  typedHint = "Adınızı ve soyadınızı yazın.",
  className,
}: SignaturePadProps) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const strokes = useRef<SignaturePoint[][]>([]);
  const drawing = useRef(false);
  const [mode, setMode] = useState<"draw" | "type">("draw");
  const [inkCount, setInkCount] = useState(0);
  const hasInk = inkCount > 0;
  const [typed, setTyped] = useState("");
  const hintId = useId();
  const typedId = useId();

  const ctx = () => {
    const c = canvas.current;
    if (!c || typeof c.getContext !== "function") return null;
    try {
      return c.getContext("2d");
    } catch {
      return null;
    }
  };

  const redraw = useCallback(() => {
    const c = canvas.current;
    const g = ctx();
    if (!c || !g) return;
    const dpr = typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1;
    const w = c.clientWidth;
    const h = c.clientHeight;
    if (c.width !== Math.round(w * dpr)) {
      c.width = Math.round(w * dpr);
      c.height = Math.round(h * dpr);
    }
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    g.lineCap = "round";
    g.lineJoin = "round";
    g.strokeStyle = getComputedStyle(c).color || "#1C1C1E";
    for (const s of strokes.current) {
      const first = s[0];
      if (!first) continue;
      let width = inkWidth(0, first.p) * 0.8;
      if (s.length === 1) {
        g.lineWidth = width;
        g.beginPath();
        g.moveTo(first.x * w, first.y * h);
        g.lineTo(first.x * w + 0.1, first.y * h);
        g.stroke();
        continue;
      }
      let from = { x: first.x * w, y: first.y * h };
      for (let i = 1; i < s.length; i++) {
        const a = s[i - 1]!;
        const b = s[i]!;
        const ax = a.x * w, ay = a.y * h, bx = b.x * w, by = b.y * h;
        const v = Math.hypot(bx - ax, by - ay) / Math.max(1, b.t - a.t);
        width = width * 0.6 + inkWidth(v, b.p) * 0.4;
        const mid = i === s.length - 1 ? { x: bx, y: by } : { x: (ax + bx) / 2, y: (ay + by) / 2 };
        g.lineWidth = width;
        g.beginPath();
        g.moveTo(from.x, from.y);
        g.quadraticCurveTo(ax, ay, mid.x, mid.y);
        g.stroke();
        from = mid;
      }
    }
  }, []);

  useEffect(() => {
    redraw();
    if (typeof ResizeObserver === "undefined" || !canvas.current) return;
    const ro = new ResizeObserver(redraw);
    ro.observe(canvas.current);
    return () => ro.disconnect();
  }, [redraw, mode]);

  const point = (e: PointerEvent<HTMLCanvasElement>): SignaturePoint => {
    const r = e.currentTarget.getBoundingClientRect();
    const pt: SignaturePoint = { x: (e.clientX - r.left) / (r.width || 1), y: (e.clientY - r.top) / (r.height || 1), t: Date.now() };
    if (e.pointerType === "pen" && e.pressure > 0 && e.pressure !== 0.5) pt.p = e.pressure;
    return pt;
  };

  const emit = () => {
    const c = canvas.current;
    let dataUrl: string | null = null;
    try {
      dataUrl = c && typeof c.toDataURL === "function" ? c.toDataURL("image/png") : null;
    } catch {
      dataUrl = null;
    }
    onChange(strokes.current.length ? { kind: "drawn", strokes: strokes.current.map((s) => [...s]), dataUrl } : null);
  };

  const undo = () => {
    strokes.current.pop();
    setInkCount(strokes.current.length);
    redraw();
    emit();
  };

  const clear = () => {
    strokes.current = [];
    setInkCount(0);
    setTyped("");
    redraw();
    onChange(null);
  };

  return (
    <div className={cx("ov-sig", complete && "is-complete", disabled && "is-disabled", className)}>
      <div className="ov-sig__head">
        <span className="ov-field__label" id={`${hintId}-label`}>
          {label}
        </span>
        <div className="ov-sig__tools">
          <Button variant="ghost" onClick={() => setMode(mode === "draw" ? "type" : "draw")} disabled={complete || disabled}>
            {mode === "draw" ? typedLabel : drawLabel}
          </Button>
          {mode === "draw" ? (
            <Button variant="secondary" onClick={undo} disabled={complete || disabled || !hasInk}>
              {undoLabel}
            </Button>
          ) : null}
          <Button variant="secondary" onClick={clear} disabled={complete || disabled || (!hasInk && !typed)}>
            {clearLabel}
          </Button>
        </div>
      </div>
      <p id={hintId} className="ov-field__hint">
        {mode === "draw" ? hint : typedHint}
      </p>
      <div className="ov-sig__surface" style={{ height }}>
        {mode === "draw" ? (
          <canvas
            ref={canvas}
            className="ov-sig__canvas"
            role="img"
            aria-labelledby={`${hintId}-label`}
            aria-describedby={hintId}
            aria-disabled={disabled || undefined}
            onPointerDown={(e) => {
              if (complete || disabled) return;
              e.currentTarget.setPointerCapture?.(e.pointerId);
              drawing.current = true;
              strokes.current.push([point(e)]);
              setInkCount(strokes.current.length);
              redraw();
            }}
            onPointerMove={(e) => {
              if (!drawing.current) return;
              strokes.current[strokes.current.length - 1]!.push(point(e));
              redraw();
            }}
            onPointerUp={() => {
              if (!drawing.current) return;
              drawing.current = false;
              emit();
            }}
            onPointerCancel={() => {
              drawing.current = false;
            }}
          />
        ) : (
          <>
            <label className="ov-sr-only" htmlFor={typedId}>
              {label}
            </label>
            <input
              id={typedId}
              className="ov-sig__typed"
              value={typed}
              autoComplete="name"
              disabled={complete || disabled}
              aria-describedby={hintId}
              onChange={(e) => {
                setTyped(e.target.value);
                onChange(e.target.value.trim() ? { kind: "typed", text: e.target.value.trim() } : null);
              }}
            />
          </>
        )}
        <span className="ov-sig__baseline" aria-hidden="true" />
        {complete ? (
          <div className="ov-sig__done">
            <SuccessMark label={completeLabel} size={56} />
          </div>
        ) : null}
      </div>
    </div>
  );
}
