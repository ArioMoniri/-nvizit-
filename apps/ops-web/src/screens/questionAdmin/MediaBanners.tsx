"use client";
import { Button } from "@/components/ui";
import { fmtNumber } from "@onvizit/ui/format";
import { can } from "@/lib/catalogue";
import type { MediaGaps } from "@/lib/questionAdmin";
import type { Load } from "@/lib/useCatalogue";
import { useI18n, type MessageKey } from "@/onprem/i18n";

export type BannerRequest = { purpose: "lipsync"; languages?: ("en" | "ar" | "ru")[] } | { purpose: "video_upgrade" };

type Props = {
  gaps: Load<MediaGaps>;
  roles: string[];
  busy: boolean;
  onRequest: (ask: BannerRequest) => Promise<unknown>;
};

/** How many upgradable lines the banner names before "and n more". */
const NAMED = 5;

/** The Medya tab's media banners (owner decision of 2026-12-25, v1.0.0; ONVIZIT_MEDIA_BANNERS): first what media
 * still waits, per language, under the sentence of what is being made now (ONVIZIT_MEDIA_MAKING; owner request
 * of 2026-12-24), then the en/ar/ru lines that borrow the Turkish video, and the videos made below the quality
 * set in the panel. Every count comes from GET clips/gaps (the catalogue and the media manifest). A button only
 * downloads a request file for a connected machine; the pod calls no provider. Each banner shows only when it
 * has lines; nothing shows while the flag is off or the read fails (the clip card below reports errors). */
export function MediaBanners({ gaps, roles, busy, onRequest }: Props) {
  const { t } = useI18n();
  if (gaps.status !== "ready" || !gaps.data.enabled) return null;
  const { lipsync, upgrade } = gaps.data;
  const allowed = can.regenerate(roles);
  const langName = (x: string) => t(`mediaBanner.lang.${x}` as MessageKey);
  const qualityName = (q: string) => t(`setting.media.video.quality=${q}` as MessageKey);
  const missing = lipsync.languages.filter((x) => x.missing > 0);
  const counts = (rows: { language: string; n: number }[]) =>
    rows.map((x) => t("mediaBanner.pending.count", { lang: langName(x.language), n: fmtNumber(x.n) })).join(" · ");
  const trVideo = gaps.data.turkish?.video_missing ?? 0;
  const trVoice = gaps.data.turkish?.voice_missing ?? 0;
  const trClarify = gaps.data.turkish?.video_clarify ?? 0;
  const rerenders = (upgrade.languages ?? []).filter((x) => x.count > 0).map((x) => ({ language: x.language, n: x.count }));
  return (
    <>
      {lipsync.count + upgrade.count + trVideo + trVoice > 0 ? (
        <section className="onp-warning onp-mbanner" aria-label={t("mediaBanner.pending.title")} data-testid="banner-pending">
          <strong className="onp-mbanner__title">{t("mediaBanner.pending.title")}</strong>
          {gaps.data.making !== "none" ? <p>{t("mediaBanner.pending.making")}</p> : null}
          <ul className="onp-mbanner__list">
            {trVideo > 0 ? (
              <li data-kind="tr-video">
                {trClarify > 0
                  ? t("mediaBanner.pending.trVideoSplit", { n: fmtNumber(trVideo), c: fmtNumber(trClarify), q: fmtNumber(trVideo - trClarify) })
                  : t("mediaBanner.pending.trVideo", { n: fmtNumber(trVideo) })}
              </li>
            ) : null}
            {trVoice > 0 ? <li data-kind="tr-voice">{t("mediaBanner.pending.trVoice", { n: fmtNumber(trVoice) })}</li> : null}
            {lipsync.count > 0 ? (
              <li data-kind="lipsync">
                {t("mediaBanner.pending.lipsync", { counts: counts(missing.map((x) => ({ language: x.language, n: x.missing }))), n: fmtNumber(lipsync.count) })}
              </li>
            ) : null}
            {upgrade.count > 0 ? (
              <li data-kind="upgrade">
                {rerenders.length
                  ? t("mediaBanner.pending.upgrade", { counts: counts(rerenders), n: fmtNumber(upgrade.count) })
                  : t("mediaBanner.pending.upgrade", { counts: fmtNumber(upgrade.count), n: fmtNumber(upgrade.count) })}
              </li>
            ) : null}
          </ul>
        </section>
      ) : null}
      {lipsync.count > 0 ? (
        <section className="onp-warning onp-mbanner" aria-label={t("mediaBanner.lipsync.title")} data-testid="banner-lipsync">
          <strong className="onp-mbanner__title">{t("mediaBanner.lipsync.title")}</strong>
          <p>{t("mediaBanner.lipsync.text")}</p>
          <ul className="onp-mbanner__list">
            {missing.map((x) => (
              <li key={x.language} data-lang={x.language}>
                {t("mediaBanner.lipsync.row", { lang: langName(x.language), n: fmtNumber(x.missing), m: fmtNumber(x.fallback) })}
              </li>
            ))}
          </ul>
          {allowed ? (
            <div className="ops-actions onp-mbanner__actions">
              <Button variant="primary" disabled={busy} onClick={() => void onRequest({ purpose: "lipsync" })}>
                {t("mediaBanner.lipsync.button")}
              </Button>
              {missing.length > 1
                ? missing.map((x) => (
                    <Button key={x.language} variant="secondary" disabled={busy} onClick={() => void onRequest({ purpose: "lipsync", languages: [x.language] })}>
                      {t("mediaBanner.lipsync.buttonOne", { lang: langName(x.language) })}
                    </Button>
                  ))
                : null}
            </div>
          ) : null}
        </section>
      ) : null}
      {upgrade.count > 0 ? (
        <section className="onp-warning onp-mbanner" aria-label={t("mediaBanner.upgrade.title")} data-testid="banner-upgrade">
          <strong className="onp-mbanner__title">{t("mediaBanner.upgrade.title")}</strong>
          <p>{t("mediaBanner.upgrade.text", { quality: qualityName(upgrade.quality) })}</p>
          <ul className="onp-mbanner__list">
            {upgrade.lines.slice(0, NAMED).map((x) => (
              <li key={x.line_id}>
                <span>{x.label}</span>{" "}
                <span className="ops-sub">
                  {x.department} · {x.language} · {x.quality ? t("mediaBanner.upgrade.made", { quality: qualityName(x.quality) }) : t("mediaBanner.upgrade.unknown")}
                </span>
              </li>
            ))}
            {upgrade.count > NAMED ? <li className="ops-sub">{t("mediaBanner.upgrade.more", { n: fmtNumber(upgrade.count - NAMED) })}</li> : null}
          </ul>
          {allowed ? (
            <div className="ops-actions onp-mbanner__actions">
              <Button variant="primary" disabled={busy} onClick={() => void onRequest({ purpose: "video_upgrade" })}>
                {t("mediaBanner.upgrade.button")}
              </Button>
            </div>
          ) : null}
        </section>
      ) : null}
    </>
  );
}
