import type { SignatureValue } from "@onvizit/ui";

/** Base64 PNG (no data: prefix) for POST /signature. A typed name is rendered onto a canvas. */
export function signaturePng(v: SignatureValue | null): string | null {
  if (!v) return null;
  let dataUrl: string | null = null;
  if (v.kind === "drawn") {
    dataUrl = v.dataUrl;
  } else {
    const c = document.createElement("canvas");
    c.width = 600;
    c.height = 160;
    const g = c.getContext("2d");
    if (!g) return null;
    g.fillStyle = "#FFFFFF";
    g.fillRect(0, 0, c.width, c.height);
    g.fillStyle = "#1C1C1E";
    g.font = "italic 600 48px Manrope, system-ui, sans-serif";
    g.textBaseline = "middle";
    g.fillText(v.text, 24, c.height / 2, c.width - 48);
    dataUrl = c.toDataURL("image/png");
  }
  if (!dataUrl || !dataUrl.startsWith("data:image/png;base64,")) return null;
  return dataUrl.slice("data:image/png;base64,".length);
}
