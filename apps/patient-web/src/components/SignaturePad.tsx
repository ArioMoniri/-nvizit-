"use client";
import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef } from "react";

export type SignaturePadHandle = {
  clear: () => void;
  /** PNG as base64 (no data: prefix), or null when nothing was drawn. */
  toPngBase64: () => string | null;
};

export type SignaturePadProps = {
  label: string;
  onChange?: (hasInk: boolean) => void;
  height?: number;
};

/** Finger signature on a canvas (pointer events, pressure-insensitive, 2.5 px ink). */
export const SignaturePad = forwardRef<SignaturePadHandle, SignaturePadProps>(function SignaturePad({ label, onChange, height = 220 }, ref) {
  const canvas = useRef<HTMLCanvasElement | null>(null);
  const drawing = useRef(false);
  const ink = useRef(false);
  const last = useRef<{ x: number; y: number } | null>(null);

  const ctx = () => canvas.current?.getContext("2d") ?? null;

  const fit = useCallback(() => {
    const c = canvas.current;
    if (!c) return;
    const ratio = window.devicePixelRatio || 1;
    const rect = c.getBoundingClientRect();
    c.width = Math.max(1, Math.floor(rect.width * ratio));
    c.height = Math.max(1, Math.floor(rect.height * ratio));
    const g = c.getContext("2d");
    if (!g) return;
    g.scale(ratio, ratio);
    g.lineCap = "round";
    g.lineJoin = "round";
    g.lineWidth = 2.5;
    g.strokeStyle = getComputedStyle(c).color || "#1C1C1E";
    g.fillStyle = g.strokeStyle;
    ink.current = false;
    onChange?.(false);
  }, [onChange]);

  useEffect(() => {
    fit();
  }, [fit]);

  useImperativeHandle(ref, () => ({
    clear: fit,
    toPngBase64: () => {
      if (!ink.current || !canvas.current) return null;
      return canvas.current.toDataURL("image/png").replace(/^data:image\/png;base64,/, "");
    },
  }), [fit]);

  const point = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };

  return (
    <div className="pw-signature">
      <canvas
        ref={canvas}
        className="pw-signature__canvas"
        style={{ height }}
        role="img"
        aria-label={label}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          drawing.current = true;
          last.current = point(e);
          const g = ctx();
          if (g) {
            g.beginPath();
            g.arc(last.current.x, last.current.y, 1.2, 0, Math.PI * 2);
            g.fill();
          }
        }}
        onPointerMove={(e) => {
          if (!drawing.current || !last.current) return;
          const g = ctx();
          if (!g) return;
          const p = point(e);
          g.beginPath();
          g.moveTo(last.current.x, last.current.y);
          g.lineTo(p.x, p.y);
          g.stroke();
          last.current = p;
          if (!ink.current) {
            ink.current = true;
            onChange?.(true);
          }
        }}
        onPointerUp={() => {
          drawing.current = false;
          last.current = null;
        }}
        onPointerCancel={() => {
          drawing.current = false;
          last.current = null;
        }}
      />
      <span className="pw-signature__line" aria-hidden="true" />
    </div>
  );
});
