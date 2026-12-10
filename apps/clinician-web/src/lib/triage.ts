import type { AnswerMode, ItemStatus, TriageLevel, WorklistEntry } from "./types";
import { withPossessive } from "./format";

export const TRIAGE_ORDER: Record<TriageLevel, number> = { RED: 0, YELLOW: 1, GREEN: 2 };

export const TRIAGE_LABEL: Record<TriageLevel, string> = {
  RED: "Kırmızı",
  YELLOW: "Sarı",
  GREEN: "Yeşil",
};

export const MODE_LABEL: Record<AnswerMode, string> = { voice: "Sesli", typed: "Yazılı", mixed: "Sesli ve yazılı" };

export const STATUS_LABEL: Record<ItemStatus, string> = {
  answered: "Yanıtlandı",
  not_asked: "Sorulmadı",
  unknown: "Bilmiyorum dedi",
  skipped: "Atlandı",
};

const SESSION_STATUS_LABEL: Record<string, string> = {
  completed: "Tamamlandı",
  signed: "İmzalandı",
  in_progress: "Sürüyor",
  reviewed: "İncelendi",
  abandoned: "Yarıda kaldı",
};

export function sessionStatusLabel(status: string): string {
  return SESSION_STATUS_LABEL[status] ?? status;
}

/** RED → YELLOW → GREEN, then by completion time (earliest first, unfinished last), then id. */
export function sortWorklist(entries: readonly WorklistEntry[]): WorklistEntry[] {
  return [...entries].sort((a, b) => {
    const byLevel = TRIAGE_ORDER[a.triage] - TRIAGE_ORDER[b.triage];
    if (byLevel !== 0) return byLevel;
    const ta = a.completed_at ? Date.parse(a.completed_at) : Number.POSITIVE_INFINITY;
    const tb = b.completed_at ? Date.parse(b.completed_at) : Number.POSITIVE_INFINITY;
    if (ta !== tb) return ta < tb ? -1 : 1;
    return a.session_id.localeCompare(b.session_id);
  });
}

export interface HeadlineParts {
  /** Sentence before the highlighted fragment. */
  lead: string;
  /** Highlighted fragment, or null when there is nothing alarming to emphasise. */
  highlight: string | null;
  /** Sentence after the highlighted fragment. */
  tail: string;
  tone: "red" | "neutral" | "empty";
}

/**
 * Focal sentence built only from the entries the API returned.
 * The routing clause is included only when every RED entry reports `routed_to_staff`.
 */
export function worklistHeadline(entries: readonly WorklistEntry[], range: "day" | "week"): HeadlineParts {
  const period = range === "day" ? "Bugün" : "Bu hafta";
  const total = entries.length;
  if (total === 0) {
    return { lead: `${period} henüz tamamlanmış önvizit yok.`, highlight: null, tail: "", tone: "empty" };
  }
  const red = entries.filter((e) => e.triage === "RED");
  const yellow = entries.filter((e) => e.triage === "YELLOW").length;
  if (red.length === 0) {
    return {
      lead: `${period} ${total} önvizitin hiçbiri kırmızı değil;`,
      highlight: null,
      tail: yellow > 0 ? ` ${withPossessive(yellow)} sarı.` : " tümü yeşil.",
      tone: "neutral",
    };
  }
  const redFragment = total === red.length ? `${total} önvizitin tümü kırmızı` : `${total} önvizitin ${withPossessive(red.length)} kırmızı`;
  const routingKnown = red.every((e) => typeof e.routed_to_staff === "boolean");
  let tail = ".";
  if (routingKnown) {
    const routed = red.filter((e) => e.routed_to_staff === true).length;
    if (routed === red.length) {
      tail =
        red.length === 1
          ? "; personele yönlendirildi."
          : red.length === 2
            ? "; ikisi de personele yönlendirildi."
            : "; hepsi personele yönlendirildi.";
    } else if (routed === 0) {
      tail = red.length === 1 ? "; henüz personele yönlendirilmedi." : "; hiçbiri henüz personele yönlendirilmedi.";
    } else {
      tail = `; ${withPossessive(red.length - routed)} henüz personele yönlendirilmedi.`;
    }
  }
  return { lead: `${period} `, highlight: redFragment, tail, tone: "red" };
}
