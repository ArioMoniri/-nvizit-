import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { MediaGaps } from "@/lib/questionAdmin";
import type { Load } from "@/lib/useCatalogue";
import { I18nProvider } from "@/onprem/i18n";
import { MediaBanners } from "@/screens/questionAdmin/MediaBanners";

/**
 * The Medya tab's "pending media" banner (owner request of 2026-12-24): what still waits while only urgent
 * Turkish media is being made, per language, every number as GET clips/gaps sends it (the catalogue and the
 * media manifest); nothing is counted or fixed in the panel. Counts and ids are made up.
 */
afterEach(cleanup);

const line = (n: number, language: string, extra: Record<string, unknown>) => ({
  department: "dahiliye",
  language,
  key: `item:q${n}:text`,
  line_id: String(n).padStart(64, "0"),
  label: `Soru ${n}`,
  red_flag: false,
  ...extra,
});

type Over = { making?: "tr_urgent" | "none"; lipsync?: [number, number, number]; upgrade?: Record<string, number>; turkish?: { video_missing: number; video_clarify?: number; voice_missing: number } };
function gaps(over: Over = {}): Load<MediaGaps> {
  const [en, ar, ru] = over.lipsync ?? [412, 398, 405];
  const upgrade = over.upgrade ?? { tr: 233, en: 201, ar: 199, ru: 196 };
  const languages = Object.entries(upgrade).map(([language, count]) => ({ language, count }));
  return {
    status: "ready",
    data: {
      enabled: true,
      making: over.making ?? "tr_urgent",
      turkish: over.turkish ?? { video_missing: 491, video_clarify: 25, voice_missing: 134 },
      lipsync: {
        languages: [
          { language: "en", missing: en, fallback: en },
          { language: "ar", missing: ar, fallback: ar },
          { language: "ru", missing: ru, fallback: ru },
        ],
        count: en + ar + ru,
        lines: [line(1, "en", { fallback: true })],
      },
      upgrade: {
        quality: "1080",
        count: languages.reduce((a, x) => a + x.count, 0),
        languages,
        lines: [line(2, "tr", { quality: "720" })],
      },
    },
  } as unknown as Load<MediaGaps>;
}

const show = (data: Load<MediaGaps>, lang: "tr" | "en" = "tr", roles = ["content_author"]) =>
  render(
    <I18nProvider initial={lang}>
      <MediaBanners gaps={data} roles={roles} busy={false} onRequest={vi.fn(async () => undefined)} />
    </I18nProvider>,
  );
const rows = (name: string) => within(screen.getByRole("region", { name })).getAllByRole("listitem").map((x) => x.textContent);

describe("pending media banner", () => {
  it("lists the en/ar/ru line videos and the quality re-renders with their counts per language, from clips/gaps", () => {
    show(gaps());
    const pending = screen.getByRole("region", { name: "Bekleyen medya" });
    expect(pending).toHaveTextContent("Şu anda yalnızca acil Türkçe medya üretiliyor. Aşağıdakiler sırada bekliyor:");
    expect(rows("Bekleyen medya")).toEqual([
      "Kendi videosu olmayan Türkçe satırlar: 491 (25 açıklama kalıbı, 466 soru)",
      "Ses klibi olmayan Türkçe satırlar (kiosk canlı seslendiriyor): 134",
      "İngilizce, Arapça ve Rusça satır videoları: İngilizce 412 · Arapça 398 · Rusça 405 (toplam 1.215)",
      "Kalite için yeniden üretilecek videolar: Türkçe 233 · İngilizce 201 · Arapça 199 · Rusça 196 (toplam 829)",
    ]);
    // The pending banner only lists; the two banners below keep the request buttons.
    expect(within(pending).queryAllByRole("button")).toHaveLength(0);
    expect(screen.getByTestId("banner-lipsync")).toBeInTheDocument();
    expect(screen.getByTestId("banner-upgrade")).toBeInTheDocument();
  });

  it("follows the numbers it is sent, not fixed ones; a language with nothing left drops out", () => {
    show(gaps({ lipsync: [3, 0, 1], upgrade: { tr: 5 }, turkish: { video_missing: 0, voice_missing: 2 } }));
    expect(rows("Bekleyen medya")).toEqual([
      "Ses klibi olmayan Türkçe satırlar (kiosk canlı seslendiriyor): 2",
      "İngilizce, Arapça ve Rusça satır videoları: İngilizce 3 · Rusça 1 (toplam 4)",
      "Kalite için yeniden üretilecek videolar: Türkçe 5 (toplam 5)",
    ]);
  });

  it("leaves out the sentence on what is made now when the pod is set to none, and reads in English", () => {
    show(gaps({ making: "none" }), "en", ["auditor"]);
    expect(screen.getByRole("region", { name: "Media still pending" })).not.toHaveTextContent("Only urgent Turkish media");
    expect(rows("Media still pending")[3]).toBe("Videos to be made again for quality: Turkish 233 · English 201 · Arabic 199 · Russian 196 (829 in all)");
  });

  it("shows nothing once nothing waits, or while the flag is off", () => {
    const { unmount } = show(gaps({ lipsync: [0, 0, 0], upgrade: {}, turkish: { video_missing: 0, voice_missing: 0 } }));
    expect(screen.queryByTestId("banner-pending")).toBeNull();
    unmount();
    show({ status: "ready", data: { enabled: false } } as unknown as Load<MediaGaps>);
    expect(screen.queryByTestId("banner-pending")).toBeNull();
  });
});
