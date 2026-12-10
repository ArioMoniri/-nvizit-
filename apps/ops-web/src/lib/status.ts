import type { Status } from "@onvizit/ui";
import type { MonitorState } from "./types";

export const MONITOR_BADGE: Record<MonitorState, { status: Status; label: string }> = {
  ok: { status: "ok", label: "OK" },
  warning: { status: "waiting", label: "Uyarı" },
  alarm: { status: "alarm", label: "Alarm" },
  unknown: { status: "neutral", label: "Veri yok" },
};

const COMPARATOR: Record<string, string> = { ">=": "≥", "<=": "≤", ">": ">", "<": "<", "==": "=", "!=": "≠" };
const SEVERITY: Record<string, string> = { page: "acil", ticket: "kayıt", info: "bilgi" };

/**
 * Human threshold for a monitor in tr-TR: `>= 99.50%` → `≥ %99,5`, `... > 0.8` → `> 0,8`.
 * Returns null when the rule has no simple "comparator number" tail (raw PromQL is never shown).
 */
export function monitorThreshold(threshold: string | null | undefined): string | null {
  if (!threshold) return null;
  const m = threshold.trim().match(/(>=|<=|==|!=|>|<)\s*(-?\d+(?:\.\d+)?)\s*(%?)\s*$/);
  if (!m) return null;
  const [, op, num, pct] = m;
  const n = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 3 }).format(Number(num));
  return `${COMPARATOR[op!] ?? op} ${pct ? `%${n}` : n}`;
}

export function severityLabel(severity: string | null | undefined): string | null {
  return severity ? (SEVERITY[severity] ?? null) : null;
}
