"use client";
/**
 * The signed-in shell of the on-prem admin panel: asks the API who is signed in, shows only the pages
 * the account's roles cover, signs out, and goes back to the sign-in page (remembering this page) when
 * the session ends.
 */
import { EmptyState } from "@onvizit/ui";
import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { NavIcon } from "@/components/NavIcon";
import { adminApi, isAdminApiError, lastActivityAt, signInPath, type SessionInfo } from "@/lib/adminApi";
import { MediaBanner } from "@/screens/onprem/Connections";
import { PodHealthBanner } from "@/screens/onprem/PodHealth";
import { QuestionAlertsBanner } from "@/screens/questionAdmin/AlertsView";
import { CLOCK_SKEW_WARN_S } from "./authMode";
import { LanguageSwitch, translateOr, useI18n } from "./i18n";
import { hasRole, pageAt, pagesFor } from "./nav";

export type AdminSession = { info: SessionInfo; roles: ReadonlyArray<string>; can: (...roles: string[]) => boolean; refresh: () => void };
const SessionContext = createContext<AdminSession | null>(null);

/** The session of the page. Only inside {@link PanelShell}. */
export function useAdminSession(): AdminSession {
  const s = useContext(SessionContext);
  if (!s) throw new Error("useAdminSession outside the panel shell");
  return s;
}

type State = { status: "loading" } | { status: "ready"; info: SessionInfo } | { status: "error" } | { status: "leaving" };

const initials = (name: string) =>
  name
    .split(/[\s._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toLocaleUpperCase("tr-TR"))
    .join("") || "?";

const IDLE_CHECK_MS = 15_000;

type Props = { children: ReactNode; navigate?: (href: string) => void; now?: () => number; clockSkewS?: number | null };

export function PanelShell({ children, navigate = (href) => window.location.assign(href), now = () => Date.now(), clockSkewS = null }: Props) {
  const { t, lang } = useI18n();
  const pathname = usePathname();
  const [state, setState] = useState<State>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [signingOut, setSigningOut] = useState(false);
  const retry = useCallback(() => {
    setState({ status: "loading" });
    setAttempt((n) => n + 1);
  }, []);

  const leave = useCallback(
    (reason: "sure" | "cikis") => {
      setState({ status: "leaving" });
      const back = window.location.pathname + window.location.search;
      navigate(signInPath(reason, reason === "sure" ? back : undefined));
    },
    [navigate],
  );

  useEffect(() => {
    const ctrl = new AbortController();
    adminApi
      .currentSession(ctrl.signal)
      .then((info) => {
        if (!info) return leave("sure");
        // A one-time password opens nothing but the first sign-in steps.
        if (info.status !== "ok") {
          setState({ status: "leaving" });
          return navigate(signInPath());
        }
        setState({ status: "ready", info });
      })
      .catch((e: unknown) => {
        if ((e as { name?: string }).name !== "AbortError") setState({ status: "error" });
      });
    return () => ctrl.abort();
    // `leave` and `navigate` are stable in the app; tests pass their own once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt]);

  // The API ends a session that made no request for a while. This page knows when it last asked, so it
  // leaves at that moment by itself instead of waiting for the next click to fail. It never polls: a
  // poll would keep an unattended session alive.
  const info = state.status === "ready" ? state.info : null;
  useEffect(() => {
    if (!info) return;
    // Lengths, not clock times: the pod has no time server and the browser's clock may be off.
    const loadedAt = now();
    const idleMs = info.idle_timeout_s * 1000;
    const endsAt = loadedAt + info.expires_in_s * 1000;
    const id = window.setInterval(() => {
      const last = Math.max(lastActivityAt(), loadedAt);
      if (now() - last > idleMs || now() > endsAt) leave("sure");
    }, IDLE_CHECK_MS);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [info]);

  const session = useMemo<AdminSession | null>(
    () => (info ? { info, roles: info.roles, can: (...roles) => hasRole(info.roles, roles), refresh: retry } : null),
    [info, retry],
  );

  const pages = info ? pagesFor(info.roles) : [];
  const here = pageAt(pathname);
  const landing = pages[0];
  // The console's cloud screens are part of the same export but have no data source on the pod.
  const elsewhere = info !== null && !here && landing !== undefined;
  useEffect(() => {
    if (elsewhere && landing) navigate(landing.href);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [elsewhere]);

  if (state.status === "error") {
    return (
      <main className="ops-login ambient" id="icerik-ana">
        <div role="alert">
          <EmptyState compact icon="alert" title={t("app.sessionError.title")} description={t("app.sessionError.text")} />
        </div>
        <button type="button" className="ops-btn ops-btn--primary ops-btn--md" onClick={retry}>
          {t("app.retry")}
        </button>
      </main>
    );
  }
  if (!info || !session || elsewhere) return <main className="ops-login ambient" id="icerik-ana" aria-busy="true" />;

  const allowed = here ? hasRole(info.roles, here.roles) : false;
  const signOut = async () => {
    setSigningOut(true);
    try {
      await adminApi.signOut();
    } catch (e) {
      // The session may already be gone; either way the browser ends on the sign-in page.
      if (!isAdminApiError(e)) throw e;
    }
    leave("cikis");
  };
  const roleNames = info.roles.map((r) => translateOr(lang, `role.${r}`, r)).join(", ");

  return (
    <SessionContext.Provider value={session}>
      <div className="ops-app onp-app ambient">
        <a className="ops-skip" href="#icerik-ana">
          {t("app.skip")}
        </a>
        <div className="ops-sidebar glass-chrome">
          <nav className="ops-sidebar__nav" aria-label={t("app.nav")}>
            <a className="ops-brand" href={landing?.href ?? "/hesabim/"}>
              <span className="ops-brand__mark" aria-hidden="true">
                <NavIcon id="api-ayarlari" size={18} />
              </span>
              <span className="ops-brand__text">
                <span className="ops-brand__name">{t("app.name")}</span> <span className="ops-brand__sub">{t("app.panel")}</span>
              </span>
            </a>
            <div className="ops-sidebar__group">
              <p className="ops-sidebar__heading" aria-hidden="true">
                {t("nav.group.manage")}
              </p>
              <ul className="ops-sidebar__list">
                {pages.map((p) => {
                  const on = p.id === here?.id;
                  return (
                    <li key={p.id}>
                      <a className={on ? "ops-sidebar__link is-active" : "ops-sidebar__link"} href={p.href} aria-current={on ? "page" : undefined} title={t(p.label)}>
                        <NavIcon id={p.icon} />
                        <span className="ops-sidebar__label">{t(p.label)}</span>
                        {p.badge === "kioskErrors" ? <KioskErrorBadge /> : null}
                      </a>
                    </li>
                  );
                })}
              </ul>
            </div>
          </nav>
        </div>
        <div className="ops-body">
          <header className="ops-topbar glass-chrome">
            <p className="ops-crumbs">
              <span className="ops-crumbs__root">{t("app.panel")}</span>
              <span className="ops-crumbs__sep" aria-hidden="true">
                /
              </span>
              <span className="ops-crumbs__here">{here ? t(here.label) : ""}</span>
            </p>
            <div className="ops-logout">
              <LanguageSwitch />
              <span className="ops-avatar" aria-hidden="true">
                {initials(info.username)}
              </span>
              <span className="ops-logout__who">
                <span className="ops-logout__name">{info.username}</span>
                <span className="ops-logout__role">{roleNames}</span>
              </span>
              <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm ops-logout__btn" onClick={() => void signOut()} disabled={signingOut} aria-busy={signingOut}>
                {signingOut ? t("app.signingOut") : t("app.signOut")}
              </button>
            </div>
          </header>
          <main id="icerik-ana" className="ops-main" tabIndex={-1}>
            <Warnings codes={info.warnings.map((w) => w.code)} />
            <ClockSkewNote skewS={clockSkewS} />
            <PodHealthBanner roles={info.roles} />
            <MediaBanner />
            <QuestionAlertsBanner />
            {allowed ? (
              children
            ) : (
              <div role="alert">
                <EmptyState icon="alert" title={t(landing ? "app.forbidden.title" : "app.noPage.title")} description={t(landing ? "app.forbidden.text" : "app.noPage.text")} />
              </div>
            )}
          </main>
        </div>
      </div>
    </SessionContext.Provider>
  );
}

/** Today's kiosk errors on the menu link ("Kiosk hataları"): read once per page load, never polled (a poll
 * would keep an unattended session alive). Nothing is shown at zero or when the count cannot be read. */
export function KioskErrorBadge() {
  const { t } = useI18n();
  const [n, setN] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    adminApi.kioskErrors
      .summary(ctrl.signal)
      .then((s) => setN(s.today))
      .catch(() => undefined);
    return () => ctrl.abort();
  }, []);
  if (n <= 0) return null;
  return (
    <span className="onp-nav-badge" data-count={n}>
      <span aria-hidden="true">{n > 99 ? "99+" : n}</span>
      <span className="ops-visually-hidden">{t("nav.kioskErrors.badge", { n })}</span>
    </span>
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

/** Standing warnings of the API, the sign-in page included (today: the panel is open over plain HTTP). */
export function Warnings({ codes }: { codes: ReadonlyArray<string> }) {
  const { t, lang } = useI18n();
  if (codes.length === 0) return null;
  return (
    <div className="onp-warning" role="note" aria-label={t("warn.title")}>
      {codes.map((code) => (
        <p key={code}>{translateOr(lang, `warn.${code}`, code)}</p>
      ))}
    </div>
  );
}
