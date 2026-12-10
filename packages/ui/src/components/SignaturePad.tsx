"use client";
import { useCallback, useEffect, useId, useRef, useState, type PointerEvent } from "react";
import { Button } from "./Button";
import { SuccessMark } from "./SuccessMark";
import { cx } from "../internal/cx";

export type SignaturePoint = { x: number; y: number; t: number };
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
  /** Keyboard alternative: type the full name instead of drawing. */
  typedLabel?: string;
  drawLabel?: string;
  /** Instruction in typed mode. */
  typedHint?: string;
  className?: string;
};

/**
 * Pointer signature pad (mouse, pen, touch) with a typed-name alternative for keyboard and
 * assistive-technology users. Coordinates are normalised 0..1 so they replay at any size.
 */
export function SignaturePad({
  label,
  hint = "Parmağınızla veya kalemle kutunun içine imzanızı atın.",
  onChange,
  complete = false,
  completeLabel = "İmzanız alındı",
  height = 200,
  clearLabel = "Temizle",
  typedLabel = "Klavye ile imzala",
  drawLabel = "Çizerek imzala",
  typedHint = "Adınızı ve soyadınızı yazın.",
  className,
}: SignaturePadProps) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const strokes = useRef<SignaturePoint[][]>([]);
  const drawing = useRef(false);
  const [mode, setMode] = useState<"draw" | "type">("draw");
  const [hasInk, setHasInk] = useState(false);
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
    g.lineWidth = 2.6;
    g.strokeStyle = getComputedStyle(c).color || "#1C1C1E";
    for (const s of strokes.current) {
      g.beginPath();
      s.forEach((p, i) => (i === 0 ? g.moveTo(p.x * w, p.y * h) : g.lineTo(p.x * w, p.y * h)));
      if (s.length === 1) g.lineTo(s[0]!.x * w + 0.1, s[0]!.y * h);
      g.stroke();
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
    return { x: (e.clientX - r.left) / (r.width || 1), y: (e.clientY - r.top) / (r.height || 1), t: Date.now() };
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

  const clear = () => {
    strokes.current = [];
    setHasInk(false);
    setTyped("");
    redraw();
    onChange(null);
  };

  return (
    <div className={cx("ov-sig", complete && "is-complete", className)}>
      <div className="ov-sig__head">
        <span className="ov-field__label" id={`${hintId}-label`}>
          {label}
        </span>
        <div className="ov-sig__tools">
          <Button variant="ghost" onClick={() => setMode(mode === "draw" ? "type" : "draw")} disabled={complete}>
            {mode === "draw" ? typedLabel : drawLabel}
          </Button>
          <Button variant="secondary" onClick={clear} disabled={complete || (!hasInk && !typed)}>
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
            onPointerDown={(e) => {
              if (complete) return;
              e.currentTarget.setPointerCapture?.(e.pointerId);
              drawing.current = true;
              strokes.current.push([point(e)]);
              setHasInk(true);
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
              disabled={complete}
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
