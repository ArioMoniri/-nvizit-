"use client";
import qrcode from "qrcode-generator";
import { useMemo } from "react";

/**
 * The setup link of the authenticator app as a QR code, drawn in the browser: the secret never leaves
 * the page and no image is requested from anywhere.
 */
export function QrCode({ value, label, size = 208 }: { value: string; label: string; size?: number }) {
  const { count, path } = useMemo(() => {
    const qr = qrcode(0, "M");
    qr.addData(value, "Byte");
    qr.make();
    const n = qr.getModuleCount();
    let d = "";
    for (let row = 0; row < n; row += 1) {
      for (let col = 0; col < n; col += 1) if (qr.isDark(row, col)) d += `M${col} ${row}h1v1h-1z`;
    }
    return { count: n, path: d };
  }, [value]);
  const quiet = 4;
  return (
    <svg className="onp-qr" role="img" aria-label={label} width={size} height={size} viewBox={`${-quiet} ${-quiet} ${count + quiet * 2} ${count + quiet * 2}`} shapeRendering="crispEdges">
      <rect x={-quiet} y={-quiet} width={count + quiet * 2} height={count + quiet * 2} fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  );
}
