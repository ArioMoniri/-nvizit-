import type { Status } from "@onvizit/ui";
import { TIME_ZONE } from "@onvizit/ui/format";
import { SOURCE_LABEL } from "./labels";
import type { ComponentState } from "./types";

export const HEALTH_BADGE: Record<ComponentState, { status: Status; label: string }> = {
  ok: { status: "ok", label: "Çalışıyor" },
  warning: { status: "waiting", label: "Uyarı" },
  error: { status: "alarm", label: "Hata" },
  unknown: { status: "neutral", label: "Bilinmiyor" },
};

/** Ablative suffix of the number as read aloud (14:20 → "yirmi" → 'den; 11:10 → "on" → 'dan). */
function ablative(hour: number, minute: number): string {
  const n = minute !== 0 ? minute : hour;
  if (n === 0) return "dan";
  const ones = n % 10;
  const BY_ONES: Record<number, string> = { 1: "den", 2: "den", 3: "ten", 4: "ten", 5: "ten", 6: "dan", 7: "den", 8: "den", 9: "dan" };
  const BY_TENS: Record<number, string> = { 1: "dan", 2: "den", 3: "dan", 4: "tan", 5: "den" };
  return ones ? BY_ONES[ones]! : BY_TENS[Math.floor(n / 10)]!;
}

/** "9 Aralık 11:10'dan beri"; "en az ..." when the state did not change inside the observed window. */
export function sinceText(since: string | null, exact: boolean): string {
  if (!since) return "başlangıç bilinmiyor";
  const d = new Date(since);
  if (Number.isNaN(d.getTime())) return "başlangıç bilinmiyor";
  const day = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "long", timeZone: TIME_ZONE }).format(d);
  const parts = new Intl.DateTimeFormat("tr-TR", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: TIME_ZONE }).formatToParts(d);
  const hh = parts.find((p) => p.type === "hour")?.value ?? "00";
  const mm = parts.find((p) => p.type === "minute")?.value ?? "00";
  const text = `${day} ${hh}:${mm}'${ablative(Number(hh), Number(mm))} beri`;
  return exact ? text : `en az ${text}`;
}

/** Plain Turkish for the short failure codes that the services return next to an error. */
export function reasonLabel(reason: string): string {
  if (reason === "unreachable") return "bağlantı kurulamadı";
  if (reason === "timeout") return "zaman aşımı";
  if (reason === "bad_response") return "beklenmeyen yanıt biçimi";
  if (reason === "not_configured") return "bağlantı ayarı yapılmamış";
  if (reason === "model_not_configured") return "model adı girilmedi";
  if (reason === "model_not_allowed") return "model adı izinli listede değil";
  const token = reason.match(/^token_http_(\d{3})$/);
  if (token) return `erişim belirteci alınamadı (HTTP ${token[1]})`;
  const http = reason.match(/^http_(\d{3})$/);
  if (http) return `HTTP ${http[1]} yanıtı`;
  return reason;
}

export const sourceLabel = (source: string) => SOURCE_LABEL[source] ?? source;
