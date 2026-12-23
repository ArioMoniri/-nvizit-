"use client";
/**
 * The one place for the admin panel's warnings: a bell in the top bar with their count, and the list it opens
 * at the top of the page, in the flow (it pushes the page down and never covers it). Today: the API's standing
 * warnings (the panel over plain HTTP), a server clock that differs from this browser's, missing clips and
 * videos, and the urgent question-management counts. Each keeps its own text and actions.
 */
import { useId, type ReactNode } from "react";
import { NavIcon } from "@/components/NavIcon";
import { MediaNotice, useMissingMedia } from "@/screens/onprem/Connections";
import { QuestionAlertsNotice, useQuestionAlerts } from "@/screens/questionAdmin/AlertsView";
import { CLOCK_SKEW_WARN_S } from "./authMode";
import { translateOr, useI18n } from "./i18n";

export type Notice = { id: string; tone: "warn" | "info" | "danger"; body: ReactNode };

/** Every notification of the page, worst first. */
export function useNotices(warnings: ReadonlyArray<string>, clockSkewS: number | null | undefined): Notice[] {
  const { lang } = useI18n();
  const media = useMissingMedia();
  const alerts = useQuestionAlerts();
  const out: Notice[] = warnings.map((code) => ({
    id: `warn-${code}`,
    tone: "danger" as const,
    body: (
      <p role="note" aria-label={translateOr(lang, "warn.title", "Uyarı")}>
        {translateOr(lang, `warn.${code}`, code)}
      </p>
    ),
  }));
  if (clockSkewS != null && Math.abs(clockSkewS) > CLOCK_SKEW_WARN_S) out.push({ id: "clock", tone: "warn", body: <ClockSkewNote skewS={clockSkewS} /> });
  if (alerts) out.push({ id: "questions", tone: "warn", body: <QuestionAlertsNotice alerts={alerts} /> });
  if (media) out.push({ id: "media", tone: "info", body: <MediaNotice missing={media} /> });
  return out;
}

export function NotificationsButton({ notices, open, onToggle, controls }: { notices: ReadonlyArray<Notice>; open: boolean; onToggle: () => void; controls: string }) {
  const { t } = useI18n();
  const n = notices.length;
  const worst = notices.some((x) => x.tone === "danger") ? "" : " is-warn";
  return (
    <button type="button" className="onp-iconbtn onp-bell" aria-expanded={open} aria-controls={open ? controls : undefined} aria-label={t("app.notifications.open", { n })} onClick={onToggle}>
      <NavIcon id="zil" />
      {n > 0 ? (
        <span className={`onp-bell__count${worst}`} aria-hidden="true">
          {n}
        </span>
      ) : null}
    </button>
  );
}

export function NotificationsPanel({ id, notices, onClose }: { id: string; notices: ReadonlyArray<Notice>; onClose: () => void }) {
  const { t } = useI18n();
  const head = useId();
  return (
    <section id={id} className="onp-notices" aria-labelledby={head}>
      <div className="onp-notices__head">
        <h2 className="onp-notices__title" id={head}>
          {t("app.notifications")}
        </h2>
        <button type="button" className="onp-iconbtn" aria-label={t("app.notifications.close")} onClick={onClose}>
          <NavIcon id="kapat" size={18} />
        </button>
      </div>
      {notices.length === 0 ? (
        <p className="onp-notices__empty">{t("app.notifications.none")}</p>
      ) : (
        <ul className="onp-notices__list">
          {notices.map((x) => (
            <li key={x.id} className={`onp-notices__item is-${x.tone}`} data-notice={x.id}>
              <span className="onp-notices__dot" aria-hidden="true" />
              <div>{x.body}</div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** A quiet note when the server's clock and this browser's differ by more than a minute (measured when the
 * page loaded): the one-time codes of the sign-in depend on the server's clock. */
export function ClockSkewNote({ skewS }: { skewS: number | null | undefined }) {
  const { t } = useI18n();
  if (skewS == null || Math.abs(skewS) <= CLOCK_SKEW_WARN_S) return null;
  const minutes = Math.max(1, Math.round(Math.abs(skewS) / 60));
  return (
    <p className="onp-notice onp-clock" role="note" data-skew-s={skewS}>
      {t(skewS < 0 ? "warn.clock_skew.behind" : "warn.clock_skew.ahead", { n: minutes })}
    </p>
  );
}

