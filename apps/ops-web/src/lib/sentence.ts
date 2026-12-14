import { fmtDuration, fmtNumber, fmtPercent } from "@onvizit/ui/format";
import { RANGE_PHRASE } from "./range";
import { departmentLabel } from "./labels";
import type {
  Access, BandPoint, Fatigue, Funnel, Gpu, Load, Medlog, ModelLane, Overview, Pack, PendingAction, ProviderKey, Research, Safety, Slo, Voice,
} from "./types";
import type { HighlightTone } from "@onvizit/ui";

/** A headline sentence: plain text and highlighted key figures. Built from live data only. */
export type SentencePart = string | { text: string; tone: HighlightTone };
export type Sentence = SentencePart[];

const hl = (text: string, tone: HighlightTone = "accent"): SentencePart => ({ text, tone });

export function sentenceText(s: Sentence): string {
  return s.map((p) => (typeof p === "string" ? p : p.text)).join("");
}

const outlierCount = (points: BandPoint[]) => points.filter((p) => p.outlier).length;

export function overviewSentence(d: Overview): Sentence {
  const phrase = RANGE_PHRASE[d.range];
  const now = d.completed.now;
  if (!now) {
    return [d.range === "day" ? "Bugün henüz tamamlanan önvizit yok." : `${phrase} tamamlanan önvizit yok.`];
  }
  const head: Sentence = [`${phrase} `, hl(`${fmtNumber(now)} önvizit`), " tamamlandı"];
  const usual = d.completed.usual;
  const outliers = outlierCount(d.intakes);
  const tail: Sentence = outliers
    ? [`; `, hl(`${fmtNumber(outliers)} zaman diliminde`, "orange"), " beklenen aralığın dışına çıkıldı."]
    : ["."];
  if (!usual) return [...head, "; karşılaştırma için yeterli geçmiş yok", ...tail];
  const diff = (now - usual) / usual;
  if (Math.abs(diff) < 0.1) return [...head, ", olağan düzeyde", ...tail];
  const dir = diff > 0 ? "üzerinde" : "altında";
  return [...head, ", olağanın ", hl(`${fmtPercent(Math.abs(diff))} ${dir}`, diff > 0 ? "accent" : "orange"), ...tail];
}

export function sloSentence(d: Slo): Sentence {
  const f = d.focal;
  if (!f || f.value === null) return ["Zamanında önvizit hedefi için henüz ölçüm yok."];
  const budget = f.error_budget_left;
  const value = hl(fmtPercent(f.value, { digits: 1 }), budget !== null && budget <= 0 ? "red" : "accent");
  if (budget === null) return ["Zamanında önvizit oranı ", value, "; hata bütçesi hesaplanamadı."];
  if (budget <= 0) {
    return ["Zamanında önvizit oranı ", value, `, hedef ${fmtPercent(f.objective, { digits: 1 })} altında; `, hl("hata bütçesi tükendi", "red"), "."];
  }
  return ["Zamanında önvizit oranı ", value, "; kalan hata bütçesi ", hl(fmtPercent(budget), budget < 0.25 ? "orange" : "green"), "."];
}

export function loadSentence(d: Load): Sentence {
  const rows = d.completion.filter((r) => r.median_s !== null);
  if (!rows.length) return [`${RANGE_PHRASE[d.range]} süre ölçülen tamamlanmış önvizit yok.`];
  const longest = rows.reduce((a, b) => ((b.median_s ?? 0) > (a.median_s ?? 0) ? b : a));
  return [
    `${RANGE_PHRASE[d.range]} en uzun ortanca süre `,
    hl(fmtDuration((longest.median_s ?? 0) * 1000)),
    ` ile ${departmentLabel(longest.department)} bölümünde.`,
  ];
}

export function funnelSentence(d: Funnel): Sentence {
  const first = d.steps.find((s) => s.step === "link_opened");
  const last = d.steps.find((s) => s.step === "approved");
  if (!first?.count) return [`${RANGE_PHRASE[d.range]} açılan önvizit bağlantısı yok.`];
  if (!last) return [`${RANGE_PHRASE[d.range]} `, hl(`${fmtNumber(first.count)} bağlantı`), " açıldı; onaylanan özet yok."];
  return [
    `${RANGE_PHRASE[d.range]} açılan bağlantıların `,
    hl(fmtPercent(last.count / first.count)),
    " kadarı onaylı özetle bitti.",
  ];
}

export function fatigueSentence(d: Fatigue): Sentence {
  const f = d.finish_early;
  if (!f || !f.sessions) return [`${RANGE_PHRASE[d.range]} yorgunluk ölçümü yok.`];
  const top = [...d.where].sort((a, b) => b.rate - a.rate)[0];
  const base: Sentence = ["“Yoruldum, bitir” oranı ", hl(fmtPercent(f.rate, { digits: 1 }), f.rate > 0.1 ? "orange" : "accent")];
  return top ? [...base, `; en sık ${top.key} için.`] : [...base, "."];
}

export type CoverageRow = { department: string; coverage: number | null; ok: boolean };
export type SafetyHealth = {
  /** P-properties that failed in the deployed build. */
  failed: string[];
  /** P-properties without a result. */
  unknown: string[];
  /** One row per department seen anywhere in the payload, measured or not. */
  coverage: CoverageRow[];
  /** Departments in the data with no red-flag coverage measurement. */
  missing: string[];
  /** Every department measured and at target; null when nothing was measured. */
  coverageComplete: boolean | null;
  /** The release gate is only open when CI says so, coverage is complete and no property failed. */
  gateOpen: boolean | null;
  tone: "accent" | "orange" | "red";
};

/** Reconciles the gate, the coverage table and the P1–P15 results so no card claims more than the data shows. */
export function safetyHealth(d: Safety): SafetyHealth {
  const props = d.build?.properties ?? [];
  const failed = props.filter((p) => p.status === "fail").map((p) => p.id);
  const unknown = props.filter((p) => p.status === "unknown").map((p) => p.id);
  const cov = d.red_flag_coverage;
  const depts: string[] = [];
  const add = (x: string | undefined | null) => {
    if (x && !depts.includes(x)) depts.push(x);
  };
  cov.by_department.forEach((c) => add(c.department));
  d.red_events_today.forEach((e) => add(e.department));
  d.under_triage.forEach((u) => add(u.department));
  const coverage = depts.map((department) => {
    const c = cov.by_department.find((x) => x.department === department)?.coverage ?? null;
    return { department, coverage: c, ok: c !== null && c >= cov.target };
  });
  const missing = coverage.filter((c) => c.coverage === null).map((c) => c.department);
  const measured = cov.by_department.length > 0 || cov.gate_passed !== null;
  const coverageComplete = measured ? coverage.length > 0 && coverage.every((c) => c.ok) : null;
  const gateOpen = cov.gate_passed === null ? null : cov.gate_passed && coverageComplete === true && failed.length === 0;
  const tone = failed.length || gateOpen === false ? "red" : unknown.length ? "orange" : "accent";
  return { failed, unknown, coverage, missing, coverageComplete, gateOpen, tone };
}

export function safetySentence(d: Safety): Sentence {
  const h = safetyHealth(d);
  const reds = d.red_events_today;
  const failedText: Sentence = h.failed.length
    ? [hl(`${fmtNumber(h.failed.length)} güvenlik özelliği kaldı (${h.failed.join(", ")})`, "red"), ". "]
    : h.unknown.length
      ? [hl(`${fmtNumber(h.unknown.length)} güvenlik özelliğinin sonucu yok`, "orange"), ". "]
      : [];
  const gateText: Sentence =
    h.coverageComplete === null
      ? [" Kırmızı bayrak kapsamı ölçülmedi."]
      : h.coverageComplete
        ? [" Kırmızı bayrak kapsamı %100."]
        : [
            " ",
            hl("Kırmızı bayrak kapsamı %100 değil", "red"),
            h.missing.length ? `; ${fmtNumber(h.missing.length)} bölüm ölçülmedi.` : ".",
          ];
  if (!reds.length) return [...failedText, "Bugün KIRMIZI olay yok.", ...gateText];
  const times = reds.map((r) => r.time_to_staff_alert_ms).filter((v): v is number => typeof v === "number").sort((a, b) => a - b);
  const median = times.length ? times[Math.floor((times.length - 1) / 2)] : undefined;
  const count = hl(`${fmtNumber(reds.length)} KIRMIZI olay`, "red");
  if (median === undefined) return [...failedText, "Bugün ", count, " var; personel uyarı süresi kaydedilmedi.", ...gateText];
  return [...failedText, "Bugün ", count, "; personel uyarısı ortanca ", hl(fmtDuration(median)), " içinde gitti.", ...gateText];
}

export function medlogSentence(d: Medlog): Sentence {
  const calls = d.lanes.reduce((a, l) => a + l.calls, 0);
  if (!calls) return [`${RANGE_PHRASE[d.range]} MEDLOG kaydı yok.`];
  const valid = d.lanes.filter((l) => l.schema_valid_rate !== null);
  const weighted = valid.length
    ? valid.reduce((a, l) => a + (l.schema_valid_rate ?? 0) * l.calls, 0) / valid.reduce((a, l) => a + l.calls, 0)
    : null;
  const head: Sentence = [`${RANGE_PHRASE[d.range]} `, hl(`${fmtNumber(calls)} model çağrısı`), " kaydedildi"];
  if (weighted === null) return [...head, "."];
  return [...head, "; şemaya uygunluk ", hl(fmtPercent(weighted, { digits: 1 }), weighted < 0.98 ? "orange" : "green"), "."];
}

export function packsSentence(packs: Pack[]): Sentence {
  const active = packs.filter((p) => p.state === "active");
  const canary = packs.filter((p) => p.state === "canary");
  if (!packs.length) return ["Henüz kayıtlı içerik paketi yok."];
  const depts = new Set(active.map((p) => p.department)).size;
  const head: Sentence = [hl(`${fmtNumber(depts)} bölümde`), " etkin paket var"];
  if (!canary.length) return [...head, "; kanaryada paket yok."];
  return [...head, "; ", hl(`${fmtNumber(canary.length)} paket`, "orange"), " kanaryada."];
}

export function voiceSentence(d: Voice): Sentence {
  const c = d.clips;
  if (c.coverage === null) return [`${RANGE_PHRASE[d.range]} seslendirme isteği yok.`];
  const mismatch: Sentence =
    c.hash_mismatches === null ? ["."] : c.hash_mismatches === 0 ? ["; karma uyuşmazlığı yok."] : ["; ", hl(`${fmtNumber(c.hash_mismatches)} karma uyuşmazlığı`, "red"), "."];
  return ["Hazır klip kapsamı ", hl(fmtPercent(c.coverage, { digits: 1 }), c.coverage < 0.95 ? "orange" : "green"), ...mismatch];
}

const GPU_STATE_TR: Record<string, string> = {
  cold: "kapalı",
  launching: "başlatılıyor",
  loading: "model yüklüyor",
  ready: "hazır",
  draining: "kapanıyor",
};

export const gpuStateLabel = (s: string | null | undefined) => (s ? (GPU_STATE_TR[s] ?? s) : "bilinmiyor");

export function modelsSentence(lanes: ModelLane[], gpu: Gpu | null): Sentence {
  if (!lanes.length) return ["Model kaydında hat bulunmuyor."];
  const on = lanes.filter((l) => l.enabled).length;
  const head: Sentence = ["Açık hat sayısı ", hl(`${on}/${lanes.length}`, on === lanes.length ? "green" : "orange")];
  const state = gpu?.status?.state;
  if (!state) return [...head, "; GPU durumu alınamadı."];
  return [...head, "; GPU ", hl(gpuStateLabel(state), state === "ready" ? "green" : "orange"), "."];
}

export function secretsSentence(providers: ProviderKey[]): Sentence {
  if (!providers.length) return ["Anahtar deposundan bilgi yok."];
  const set = providers.filter((p) => p.set).length;
  const tone = set === providers.length ? "green" : "orange";
  return ["Sağlayıcı anahtarlarından ", hl(`${set}/${providers.length}`, tone), " ayarlı; değerler hiçbir zaman gösterilmez."];
}

export function accessSentence(access: Access | null, pending: PendingAction[], now: Date): Sentence {
  const live = pending.filter((a) => new Date(a.expires_at).getTime() > now.getTime());
  const head: Sentence = live.length
    ? [hl(`${fmtNumber(live.length)} dört göz onayı`, "orange"), " bekliyor"]
    : ["Bekleyen dört göz onayı yok"];
  if (!access) return [...head, "."];
  const overdue = access.realms
    .flatMap((r) => r.accounts)
    .filter((a) => !a.disabled && a.inactivity_disable_at && new Date(a.inactivity_disable_at).getTime() <= now.getTime()).length;
  if (!overdue) return [...head, "; hareketsizlik sınırını geçen açık hesap yok."];
  return [...head, "; ", hl(`${fmtNumber(overdue)} hesap`, "red"), ` ${access.inactivity_days ?? 60} günlük hareketsizlik sınırını geçti.`];
}

export function researchSentence(d: Research): Sentence {
  if (d.errors.length) {
    return [hl(`${fmtNumber(d.errors.length)} denetim hatası`, "red"), " var; hatalar giderilene kadar kayıtlar gösterilmez ya da eksik gösterilir."];
  }
  if (!d.totals.records) return ["Henüz araştırma kaydı yok."];
  const head: Sentence = ["Araştırma derleminde ", hl(`${fmtNumber(d.totals.records)} araştırma kaydı`), " var"];
  return d.totals.with_audio
    ? [...head, "; ", hl(`${fmtNumber(d.totals.with_audio)} kayıtta`), " anonimleştirilmiş ses bulunuyor."]
    : [...head, "; hiçbirinde ses yok."];
}
