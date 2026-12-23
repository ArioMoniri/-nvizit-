"use client";
/**
 * The signed-in shell of the on-prem admin panel: asks the API who is signed in, shows only the pages
 * the account's roles cover, signs out, and goes back to the sign-in page (remembering this page) when
 * the session ends.
 */
import { EmptyState } from "@onvizit/ui";
import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { BrandMark } from "@onvizit/ui/brand";
import { NavIcon } from "@/components/NavIcon";
import { Glass } from "@/components/ui";
import { useShellMode } from "@/layout/useShellMode";
import { adminApi, isAdminApiError, lastActivityAt, signInPath, type SessionInfo } from "@/lib/adminApi";
import { OutageBanner } from "@/screens/onprem/Connections";
import { PodHealthBanner } from "@/screens/onprem/PodHealth";
import { QuestionAlertsBanner } from "@/screens/questionAdmin/AlertsView";
import { GlobalSearch } from "@/search/GlobalSearch";
import { LanguageSwitch, translateOr, useI18n } from "./i18n";
import { groupOf, hasRole, NAV_GROUPS, pageAt, pagesFor } from "./nav";
import { NotificationsButton, NotificationsPanel, useNotices } from "./Notifications";
import { PanelNav } from "./PanelNav";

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
      <main className="ops-login" id="icerik-ana">
        <div role="alert">
          <EmptyState compact icon="alert" title={t("app.sessionError.title")} description={t("app.sessionError.text")} />
        </div>
        <button type="button" className="ops-btn ops-btn--primary ops-btn--md" onClick={retry}>
          {t("app.retry")}
        </button>
      </main>
    );
  }
  if (!info || !session || elsewhere) return <main className="ops-login" id="icerik-ana" aria-busy="true" />;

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
  const roleNames = info.roles.map((r) => translateOr(lang, `role.${r}`, r));

  return (
    <SessionContext.Provider value={session}>
      <PanelFrame
        info={info}
        clockSkewS={clockSkewS}
        current={here?.id}
        landingHref={landing?.href ?? "/hesabim/"}
        roleNames={roleNames}
        signingOut={signingOut}
        onSignOut={() => void signOut()}
      >
        {allowed ? (
          children
        ) : (
          <div role="alert">
            <EmptyState icon="alert" title={t(landing ? "app.forbidden.title" : "app.noPage.title")} description={t(landing ? "app.forbidden.text" : "app.noPage.text")} />
          </div>
        )}
      </PanelFrame>
    </SessionContext.Provider>
  );
}

type FrameProps = {
  info: SessionInfo;
  clockSkewS: number | null;
  current: string | undefined;
  landingHref: string;
  roleNames: ReadonlyArray<string>;
  signingOut: boolean;
  onSignOut: () => void;
  children: ReactNode;
};

/**
 * The responsive frame (src/layout/breakpoints.ts): the sidebar with its groups and the account in its footer
 * (full), a rail of icons (tablet), or a drawer behind the menu button (phone); the glass top bar with the
 * breadcrumb, the notifications bell and the language; the page. Owner decision 150: the Önvizit mark, no
 * colour wash, glass on the top bar and on floating layers only.
 */
function PanelFrame({ info, clockSkewS, current, landingHref, roleNames, signingOut, onSignOut, children }: FrameProps) {
  const { t } = useI18n();
  const mode = useShellMode();
  const [drawerWanted, setDrawer] = useState(false);
  const [noticesOpen, setNoticesOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const navRef = useRef<HTMLElement>(null);
  const notices = useNotices(
    info.warnings.map((w) => w.code),
    clockSkewS,
  );
  const page = current ? NAV_GROUPS.flatMap((g) => g.pages).includes(current) : false;
  const group = current ? groupOf(current) : undefined;
  const test = group?.test === true;
  const here = current ? pagesFor(info.roles).find((p) => p.id === current) : undefined;
  const isDrawer = mode === "drawer";
  // The drawer exists only on narrow screens; widening the window closes it.
  const drawer = drawerWanted && isDrawer;

  const closeDrawer = useCallback(() => {
    setDrawer(false);
    menuButton.current?.focus();
  }, []);
  useEffect(() => {
    if (!drawer) return;
    navRef.current?.querySelector<HTMLElement>("a, button")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeDrawer();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawer, closeDrawer]);

  return (
    <div className={drawer ? "ops-app onp-app is-drawer-open" : "ops-app onp-app"} data-shell={mode}>
      <a className="ops-skip" href="#icerik-ana">
        {t("app.skip")}
      </a>
      <div className="ops-sidebar" id="onp-drawer" aria-hidden={isDrawer && !drawer ? true : undefined} inert={isDrawer && !drawer ? true : undefined}>
        <nav className="ops-sidebar__nav" aria-label={t("app.nav")} ref={navRef}>
          <a className="ops-brand" href={landingHref} aria-label={t("app.home")}>
            {/* Owner decision 156: the Ö-orb logo; the orb alone where the rail hides the words. */}
            <span className="ops-brand__mark" aria-hidden="true">
              <BrandMark variant="icon" size={28} />
            </span>
            <span className="ops-brand__text" aria-hidden="true">
              <span className="ops-brand__name">
                <BrandMark variant="wordmark" size={19} />
              </span>{" "}
              <span className="ops-brand__sub">{t("app.panelShort")}</span>
            </span>
          </a>
          <PanelNav roles={info.roles} current={current} />
          {/* On a phone the top bar has no room for it: the language is chosen in the drawer. */}
          {isDrawer ? (
            <div className="onp-nav__lang">
              <LanguageSwitch />
            </div>
          ) : null}
        </nav>
        <AccountMenu username={info.username} roleNames={roleNames} signingOut={signingOut} onSignOut={onSignOut} />
      </div>
      {drawer ? <button type="button" className="onp-backdrop" aria-label={t("app.menuClose")} tabIndex={-1} onClick={closeDrawer} /> : null}
      <div className="ops-body">
        <Glass as="header" variant="bar" className="ops-topbar">
          <div className="onp-topbar__start">
            <button
              ref={menuButton}
              type="button"
              className="onp-iconbtn onp-menu-btn"
              aria-expanded={drawer}
              aria-controls="onp-drawer"
              aria-label={drawer ? t("app.menuClose") : t("app.menu")}
              onClick={() => (drawer ? closeDrawer() : setDrawer(true))}
            >
              <NavIcon id={drawer ? "kapat" : "menu"} size={18} />
            </button>
            <p className="ops-crumbs">
              <span className="ops-crumbs__root">{group ? t(group.label) : t("app.panel")}</span>
              <span className="ops-crumbs__sep" aria-hidden="true">
                /
              </span>
              <span className="ops-crumbs__here">{here ? t(here.label) : ""}</span>
              {test ? <span className="onp-test-badge">{t("app.testBadge")}</span> : null}
            </p>
          </div>
          <div className="ops-logout">
            <GlobalSearch roles={info.roles} />
            <NotificationsButton notices={notices} open={noticesOpen} onToggle={() => setNoticesOpen((x) => !x)} controls="onp-notices" />
            {isDrawer ? null : <LanguageSwitch compact />}
          </div>
        </Glass>
        <main id="icerik-ana" className="ops-main" tabIndex={-1}>
          {noticesOpen ? <NotificationsPanel id="onp-notices" notices={notices} onClose={() => setNoticesOpen(false)} /> : null}
          {test && page ? (
            <p className="onp-test-band" role="note">
              {t("app.testBand")}
            </p>
          ) : null}
          <OutageBanner />
          <PodHealthBanner roles={info.roles} />
          <QuestionAlertsBanner />
          {children}
        </main>
      </div>
    </div>
  );
}

/**
 * The account, in the sidebar's footer: who is signed in and how many roles; it opens a small glass panel with
 * the roles and "Çıkış". A disclosure: Escape or a click elsewhere closes it and focus goes back to the button.
 */
function AccountMenu({ username, roleNames, signingOut, onSignOut }: { username: string; roleNames: ReadonlyArray<string>; signingOut: boolean; onSignOut: () => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    panel.current?.querySelector<HTMLElement>("button")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    const onDown = (e: PointerEvent) => {
      const target = e.target as Node;
      if (!panel.current?.contains(target) && !button.current?.contains(target)) setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onDown);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onDown);
    };
  }, [open]);
  const summary = roleNames.length === 1 ? roleNames[0]! : t("app.rolesCount", { n: roleNames.length });
  return (
    <div className="onp-account">
      {open ? (
        <Glass as="section" ref={panel} id={id} className="onp-account__menu" aria-label={t("app.account", { name: username })}>
          <div className="ops-plate onp-account__roles">
            <p className="onp-account__label">{t("app.rolesTitle")}</p>
            <ul>
              {roleNames.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </div>
          <button type="button" className="onp-menuitem" onClick={onSignOut} disabled={signingOut} aria-busy={signingOut}>
            {signingOut ? t("app.signingOut") : t("app.signOut")}
          </button>
        </Glass>
      ) : null}
      <button ref={button} type="button" className="onp-account__btn" aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen((x) => !x)}>
        <span className="ops-avatar" aria-hidden="true">
          {initials(username)}
        </span>
        <span className="onp-account__who">
          <span className="ops-logout__name">{username}</span>
          <span className="onp-account__sum">{summary}</span>
        </span>
      </button>
    </div>
  );
}

export { ClockSkewNote } from "./Notifications";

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
