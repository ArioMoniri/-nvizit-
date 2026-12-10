import type { Span } from "./schemas";

/** Splits `text` into plain and highlighted runs; `active` spans are emphasised. */
export function highlight(text: string, spans: Span[], active: Span[]): { t: string; mark: boolean; active: boolean }[] {
  const clamp = (n: number) => Math.max(0, Math.min(text.length, n));
  const cuts = new Set<number>([0, text.length]);
  for (const s of spans) {
    cuts.add(clamp(s.start));
    cuts.add(clamp(s.end));
  }
  const pts = [...cuts].sort((a, b) => a - b);
  const out: { t: string; mark: boolean; active: boolean }[] = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i] ?? 0;
    const b = pts[i + 1] ?? 0;
    if (b <= a) continue;
    const inside = (s: Span) => clamp(s.start) <= a && clamp(s.end) >= b;
    out.push({ t: text.slice(a, b), mark: spans.some(inside), active: active.some(inside) });
  }
  return out;
}

