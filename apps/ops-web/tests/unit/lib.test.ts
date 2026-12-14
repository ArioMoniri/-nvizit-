import { describe, expect, it } from "vitest";
import { anomalyPoints, cumulative, histBins, latencyHeat, modeStack } from "@/lib/charts";
import { departmentLabel, stepLabel } from "@/lib/labels";
import { dayLabel, metaLine } from "@/lib/meta";
import { rangeFromParam, rangeToParam } from "@/lib/range";
import {
  accessSentence, funnelSentence, loadSentence, medlogSentence, modelsSentence, overviewSentence, packsSentence,
  safetySentence, sentenceText, sloSentence, voiceSentence,
} from "@/lib/sentence";
import type { Access, Funnel, Gpu, Load, Medlog, ModelLines, Overview, Pack, PendingAction, Safety, Slo, Voice } from "@/lib/types";
import { estimatePlan, scheduleText, validWindows, weeklyHours } from "@/lib/gpuPlan";
import { countdown } from "@/lib/useNow";
import { data } from "./fixtures";

describe("meta line", () => {
  it("formats the day in Istanbul time and joins parts", () => {
    expect(dayLabel("2026-12-09T11:20:05Z")).toBe("Çarşamba, 9 Aralık");
    expect(metaLine("2026-12-09T11:20:05Z", "Tüm bölümler", "42 önvizit", null)).toBe("Çarşamba, 9 Aralık · Tüm bölümler · 42 önvizit");
    expect(metaLine(null, "Tüm bölümler")).toBe("Tüm bölümler");
  });
});

describe("range", () => {
  it("maps Turkish slugs", () => {
    expect(rangeFromParam("hafta")).toBe("week");
    expect(rangeFromParam("6a")).toBe("6m");
    expect(rangeFromParam("x")).toBe("day");
    expect(rangeFromParam(null)).toBe("day");
    expect(rangeToParam("month")).toBe("ay");
  });
});

describe("sentences from recorded data", () => {
  it("overview states the conclusion with the key number", () => {
    const s = overviewSentence(data<Overview>("overview-day"));
    expect(sentenceText(s)).toMatch(/^Bugün 42 önvizit tamamlandı, olağanın %\d+ (üzerinde|altında); 1 zaman diliminde beklenen aralığın dışına çıkıldı\.$/);
    expect(s.some((p) => typeof p !== "string")).toBe(true);
  });
  it("overview is honest when empty", () => {
    expect(sentenceText(overviewSentence(data<Overview>("overview-day", "ops-empty")))).toBe("Bugün henüz tamamlanan önvizit yok.");
    expect(sentenceText(overviewSentence(data<Overview>("overview-week", "ops-empty")))).toBe("Son 7 günde tamamlanan önvizit yok.");
  });
  it("overview without history or near usual", () => {
    const d = data<Overview>("overview-day");
    expect(sentenceText(overviewSentence({ ...d, intakes: [], completed: { now: 5, usual: null, target: null } }))).toBe(
      "Bugün 5 önvizit tamamlandı; karşılaştırma için yeterli geçmiş yok.",
    );
    expect(sentenceText(overviewSentence({ ...d, intakes: [], completed: { now: 50, usual: 49, target: null } }))).toBe(
      "Bugün 50 önvizit tamamlandı, olağan düzeyde.",
    );
  });
  it("slo", () => {
    expect(sentenceText(sloSentence(data<Slo>("slo-day")))).toContain("hata bütçesi tükendi");
    expect(sentenceText(sloSentence(data<Slo>("slo-day", "ops-empty")))).toBe("Zamanında önvizit hedefi için henüz ölçüm yok.");
    const d = data<Slo>("slo-day");
    const healthy = { ...d, focal: d.focal && { ...d.focal, error_budget_left: 0.6 } };
    expect(sentenceText(sloSentence(healthy))).toMatch(/kalan hata bütçesi %60\.$/);
  });
  it("load, funnel, safety, medlog, packs, voice, models, access", () => {
    expect(sentenceText(loadSentence(data<Load>("load-day")))).toMatch(/^Bugün en uzun ortanca süre .+ ile .+ bölümünde\.$/);
    expect(sentenceText(loadSentence(data<Load>("load-day", "ops-empty")))).toBe("Bugün süre ölçülen tamamlanmış önvizit yok.");
    expect(sentenceText(funnelSentence(data<Funnel>("funnel-day")))).toBe("Bugün açılan bağlantıların %51 kadarı onaylı özetle bitti.");
    expect(sentenceText(safetySentence(data<Safety>("safety-day")))).toBe(
      "1 güvenlik özelliği kaldı (P15). Bugün 1 KIRMIZI olay; personel uyarısı ortanca 18\u00a0sn içinde gitti. Kırmızı bayrak kapsamı %100.",
    );
    expect(sentenceText(safetySentence(data<Safety>("safety-day", "ops-empty")))).toBe("15 güvenlik özelliğinin sonucu yok. Bugün KIRMIZI olay yok. Kırmızı bayrak kapsamı ölçülmedi.");
    expect(sentenceText(medlogSentence(data<Medlog>("medlog-day")))).toMatch(/^Bugün 1\.075 model çağrısı kaydedildi; şemaya uygunluk %\d+,\d\.$/);
    expect(sentenceText(medlogSentence(data<Medlog>("medlog-day", "ops-empty")))).toBe("Bugün MEDLOG kaydı yok.");
    expect(sentenceText(packsSentence(data<Pack[]>("packs")))).toBe("1 bölümde etkin paket var; 1 paket kanaryada.");
    expect(sentenceText(packsSentence([]))).toBe("Henüz kayıtlı içerik paketi yok.");
    expect(sentenceText(voiceSentence(data<Voice>("voice-day")))).toBe("Hazır klip kapsamı %98,7; karma uyuşmazlığı yok.");
    expect(sentenceText(voiceSentence(data<Voice>("voice-day", "ops-empty")))).toBe("Bugün seslendirme isteği yok.");
    expect(sentenceText(modelsSentence(data<ModelLines>("models").lines, data<Gpu>("gpu")))).toBe("Açık hat sayısı 3/3; GPU hazır.");
    expect(sentenceText(modelsSentence([], null))).toBe("Model kaydında hat bulunmuyor.");
    const now = new Date("2026-12-09T11:20:05Z");
    expect(sentenceText(accessSentence(data<Access>("access"), data<PendingAction[]>("actions-pending"), now))).toBe(
      "1 dört göz onayı bekliyor; 1 hesap 60 günlük hareketsizlik sınırını geçti.",
    );
    expect(sentenceText(accessSentence(null, [], now))).toBe("Bekleyen dört göz onayı yok.");
  });
});

describe("chart adapters", () => {
  const o = data<Overview>("overview-day");
  it("keeps only drawable anomaly points and accumulates", () => {
    expect(anomalyPoints(o.intakes).every((p) => Number.isFinite(p.lower))).toBe(true);
    expect(cumulative(o.intakes).at(-1)?.value).toBe(o.intakes.reduce((a, p) => a + (p.value ?? 0), 0));
  });
  it("stacks modes and builds the heat map", () => {
    const { keys, data: rows } = modeStack(o.sessions_by_mode);
    expect(keys).toEqual(["typed", "voice"]);
    expect(rows.at(-1)?.values).toEqual({ voice: 7, typed: 6 });
    const h = latencyHeat(o.turn_latency_heatmap);
    expect(h.columns).toHaveLength(24);
    expect(h.values[0]).toHaveLength(24);
  });
  it("drops the open-ended bin", () => {
    expect(histBins(o.question_time).every((b) => Number.isFinite(b.x1))).toBe(true);
  });
});

describe("labels and countdown", () => {
  it("labels codes", () => {
    expect(departmentLabel("noroloji")).toBe("Nöroloji");
    expect(departmentLabel("yeni_bolum")).toBe("yeni_bolum");
    expect(stepLabel("approved")).toBe("Onaylandı");
  });
  it("counts down", () => {
    const now = new Date("2026-12-09T11:20:05Z");
    expect(countdown("2026-12-09T11:27:00Z", now)).toEqual({ text: "06:55", expired: false });
    expect(countdown("2026-12-09T11:00:00Z", now)).toEqual({ text: "süre doldu", expired: true });
    expect(countdown(null, now).text).toBe("—");
  });
});

describe("monitor thresholds", () => {
  it("are shown in tr-TR with human labels only", async () => {
    const { monitorThreshold } = await import("@/lib/status");
    expect(monitorThreshold(">= 99.50%")).toBe("≥ %99,5");
    expect(monitorThreshold(">= 99.00%")).toBe("≥ %99");
    expect(monitorThreshold("histogram_quantile(0.95, sum(rate(x[5m])) by (le)) > 0.8")).toBe("> 0,8");
    expect(monitorThreshold("x > 1")).toBe("> 1");
    expect(monitorThreshold("up == 0")).toBe("= 0");
    expect(monitorThreshold("absent(up)")).toBeNull();
  });
});

describe("GPU keep-warm plan (Europe/Istanbul)", () => {
  const weekdays = [{ days: ["mon", "tue", "wed", "thu", "fri"], start: "08:00", end: "17:30" }];

  it("counts weekly hours once even when windows overlap", () => {
    expect(weeklyHours(weekdays)).toBe(47.5);
    expect(weeklyHours([...weekdays, { days: ["mon"], start: "17:00", end: "18:00" }])).toBe(48);
    expect(weeklyHours([])).toBe(0);
  });

  it("estimates the cost like the server, capped per day", () => {
    expect(estimatePlan(weekdays, 1.29, 10)).toEqual({ hoursPerWeek: 47.5, usdPerWeek: 61.27, usdPerDayMax: 10 });
    expect(estimatePlan(weekdays, 1.29, null).usdPerDayMax).toBe(12.26);
    expect(estimatePlan(weekdays, null, 10)).toEqual({ hoursPerWeek: 47.5, usdPerWeek: null, usdPerDayMax: null });
  });

  it("describes the schedule in Turkish and rejects windows that end before they start", () => {
    expect(scheduleText(weekdays)).toBe("Pzt, Sal, Çar, Per, Cum 08:00–17:30");
    expect(scheduleText([])).toBe("Takvim yok (isteğe bağlı açılır)");
    expect(validWindows(weekdays)).toBe(true);
    expect(validWindows([{ days: ["mon"], start: "18:00", end: "08:00" }])).toBe(false);
    expect(validWindows([{ days: [], start: "08:00", end: "09:00" }])).toBe(false);
  });
});

describe("since-when phrases", () => {
  it("uses the right Turkish ablative suffix for the clock time", async () => {
    const { sinceText } = await import("@/lib/health");
    expect(sinceText("2026-12-09T08:10:00Z", true)).toBe("9 Aralık 11:10'dan beri");
    expect(sinceText("2026-12-08T11:20:00Z", false)).toBe("en az 8 Aralık 14:20'den beri");
    expect(sinceText("2026-12-09T00:43:00Z", true)).toBe("9 Aralık 03:43'ten beri");
    expect(sinceText("2026-12-09T09:00:00Z", true)).toBe("9 Aralık 12:00'den beri");
    expect(sinceText("2026-12-09T03:06:00Z", true)).toBe("9 Aralık 06:06'dan beri");
    expect(sinceText(null, false)).toBe("başlangıç bilinmiyor");
  });

  it("explains error reasons in plain Turkish", async () => {
    const { reasonLabel, sourceLabel } = await import("@/lib/health");
    expect(reasonLabel("unreachable")).toBe("bağlantı kurulamadı");
    expect(reasonLabel("http_502")).toBe("HTTP 502 yanıtı");
    expect(reasonLabel("token_http_401")).toBe("erişim belirteci alınamadı (HTTP 401)");
    expect(reasonLabel("bad_response")).toBe("beklenmeyen yanıt biçimi");
    expect(reasonLabel("weird")).toBe("weird");
    expect(sourceLabel("glitchtip")).toBe("GlitchTip");
    expect(sourceLabel("keycloak_admin")).toBe("Keycloak yönetim arayüzü");
  });
});
