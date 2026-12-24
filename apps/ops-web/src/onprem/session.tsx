"use client";
/**
 * The signed-in shell of the on-prem admin panel: asks the API who is signed in, shows only the pages
 * the account's roles cover, signs out, and goes back to the sign-in page (remembering this page) when
 * the session ends.
 */
import { EmptyState, PageHeader } from "@onvizit/ui";
import { usePathname } from "next/navigation";
import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { BrandMark } from "@onvizit/ui/brand";
import { NavIcon } from "@/components/NavIcon";
import { Glass } from "@/components/ui";
import { useShellMode } from "@/layout/useShellMode";
import { isRail, useNavPref } from "@/layout/navPref";
import { adminApi, isAdminApiError, lastActivityAt, signInPath, type SessionInfo } from "@/lib/adminApi";
import { GlobalSearch } from "@/search/GlobalSearch";
import { LanguageSwitch, translateOr, useI18n } from "./i18n";
import { groupOf, hasRole, movedTo, PANEL_PAGES, pageAt, pagesFor } from "./nav";
import { NotificationsButton, NotificationsPanel, useNotices } from "./Notifications";
import { PanelNav, useNavCounts } from "./PanelNav";
import { ShortcutsDialog, usePanelShortcuts } from "./shortcuts";

export type AdminSession = {
  info: SessionInfo;
  roles: ReadonlyArray<string>;
  can: (...roles: string[]) => boolean;
  refresh: () => void;
  /** The server clock's offset from this browser, measured when the page loaded (seconds; null: unknown). */
  clockSkewS?: number | null;
};
const SessionContext = createContext<AdminSession | null>(null);

/** The panel's session when the page is inside {@link PanelShell} (the pod), else null (the cloud console). */
export function useOptionalAdminSession(): AdminSession | null {
  return useContext(SessionContext);
}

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
    () => (info ? { info, roles: info.roles, can: (...roles) => hasRole(info.roles, roles), refresh: retry, clockSkewS } : null),
    [info, retry, clockSkewS],
  );

  const pages = info ? pagesFor(info.roles) : [];
  const here = pageAt(pathname);
  const landing = pages[0];
  // An old address (Soru yönetimi, Anahtarlar) opens where its page lives now.
  const moved = typeof window === "undefined" ? null : movedTo(pathname, window.location.search);
  useEffect(() => {
    if (info && moved) navigate(moved);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [info, moved]);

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
  if (!info || !session || moved) return <main className="ops-login" id="icerik-ana" aria-busy="true" />;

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
        landingHref="/"
        roleNames={roleNames}
        signingOut={signingOut}
        onSignOut={() => void signOut()}
        navigate={navigate}
      >
        {!here ? (
          <NotFound />
        ) : allowed ? (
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
  navigate: (href: string) => void;
  children: ReactNode;
};

/**
 * The responsive frame (src/layout/breakpoints.ts): the side menu with its search and groups (full), a rail
 * of icons (tablet), or a drawer behind the menu button (phone); the glass top bar with the breadcrumb, the
 * notifications bell, the language and the user menu (Hesabım, Çıkış); the page. No banner in the chrome
 * (on-site spec C1): what is degraded is on Genel bakış and Bağlantılar, the clock on Bağlantılar' info line.
 */
function PanelFrame({ info, clockSkewS, current, landingHref, roleNames, signingOut, onSignOut, navigate, children }: FrameProps) {
  const { t } = useI18n();
  const mode = useShellMode();
  // The side menu's width, as chosen here (remembered in this browser): the rail of icons or icons with labels.
  const [navPref, setNavPref] = useNavPref();
  const rail = isRail(mode, navPref);
  const [drawerWanted, setDrawer] = useState(false);
  const [noticesOpen, setNoticesOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const navRef = useRef<HTMLElement>(null);
  const notices = useNotices(info.warnings.map((w) => w.code));
  const counts = useNavCounts(info.roles);
  const here = current ? PANEL_PAGES.find((p) => p.id === current) : undefined;
  const group = current ? groupOf(current) : undefined;
  const test = here?.test === true;
  const isDrawer = mode === "drawer";
  // The drawer exists only on narrow screens; widening the window closes it.
  const drawer = drawerWanted && isDrawer;
  const openHelp = useCallback(() => setHelpOpen(true), []);
  usePanelShortcuts(info.roles, openHelp, navigate);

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
    <div className={drawer ? "ops-app onp-app is-drawer-open" : "ops-app onp-app"} data-shell={mode} data-nav={navPref ?? undefined}>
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
          <PanelNav roles={info.roles} current={current} counts={counts} search={<GlobalSearch roles={info.roles} />} rail={rail} />
          {/* The menu's width (not in the drawer): opened, each icon with its label; closed, the rail of icons,
              the label shown beside it on hover or focus. Named with the menu's own word; its state is aria-expanded. */}
          {isDrawer ? null : (
            <div className="onp-nav__foot">
              <button
                type="button"
                className="onp-iconbtn onp-nav__expand"
                aria-expanded={!rail}
                aria-controls="onp-drawer"
                aria-label={t("app.menu")}
                title={t("app.menu")}
                data-testid="nav-expand"
                onClick={() => setNavPref(rail ? "open" : "rail")}
              >
                <NavIcon id={rail ? "ileri" : "geri"} size={18} />
              </button>
            </div>
          )}
          {/* On a phone the top bar has no room for it: the language is chosen in the drawer. */}
          {isDrawer ? (
            <div className="onp-nav__lang">
              <LanguageSwitch />
            </div>
          ) : null}
        </nav>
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
            {notices.length ? <NotificationsButton notices={notices} open={noticesOpen} onToggle={() => setNoticesOpen((x) => !x)} controls="onp-notices" /> : null}
            {isDrawer ? null : <LanguageSwitch compact />}
            <UserMenu username={info.username} roleNames={roleNames} signingOut={signingOut} onSignOut={onSignOut} onShortcuts={() => setHelpOpen(true)} />
          </div>
        </Glass>
        <main id="icerik-ana" className="ops-main" tabIndex={-1}>
          {noticesOpen && notices.length ? <NotificationsPanel id="onp-notices" notices={notices} onClose={() => setNoticesOpen(false)} /> : null}
          {test ? (
            <p className="onp-test-band" role="note">
              {t("app.testBand")}
            </p>
          ) : null}
          <ClockContext.Provider value={clockSkewS}>{children}</ClockContext.Provider>
        </main>
      </div>
      {helpOpen ? <ShortcutsDialog onClose={() => setHelpOpen(false)} /> : null}
    </div>
  );
}

/** The server clock's difference from this browser's (seconds), for Bağlantılar' info line. */
export const ClockContext = createContext<number | null>(null);
export const useClockSkew = () => useContext(ClockContext);

/** "Bu sayfa yok": an address that is no page of the panel, never a silent jump to another page. */
export function NotFound() {
  const { t } = useI18n();
  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("notFound.title")} subtitle={t("notFound.text")} />
      <div className="onp-page">
        <p>
          <Link className="ops-btn ops-btn--primary ops-btn--sm" href="/">
            {t("notFound.home")}
          </Link>
        </p>
      </div>
    </>
  );
}

/**
 * The user menu, at the top right: who is signed in and how many roles; it opens a small glass panel with the
 * roles, "Hesabım", the keyboard shortcuts and "Çıkış". A disclosure: Escape or a click elsewhere closes it and
 * focus goes back to the button; the arrow keys move between its items.
 */
function UserMenu({ username, roleNames, signingOut, onSignOut, onShortcuts }: { username: string; roleNames: ReadonlyArray<string>; signingOut: boolean; onSignOut: () => void; onShortcuts: () => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    panel.current?.querySelector<HTMLElement>("a, button")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
        return;
      }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      const items = [...(panel.current?.querySelectorAll<HTMLElement>("a, button:not([disabled])") ?? [])];
      const at = items.indexOf(document.activeElement as HTMLElement);
      if (at < 0) return;
      e.preventDefault();
      items[(at + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length]?.focus();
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
      <button
        ref={button}
        type="button"
        className="onp-account__btn"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen((x) => !x)}
      >
        {/* The name is the visible text (WCAG 2.5.3): the initials are drawn, not text. */}
        <span className="ops-avatar onp-account__initials" aria-hidden="true" data-initials={initials(username)} />
        <span className="ov-sr-only">{t("app.userMenu", { name: "" }).trim()}</span>{" "}
        <span className="onp-account__who">
          <span className="ops-logout__name">{username}</span>{" "}
          <span className="onp-account__sum">{summary}</span>
        </span>
      </button>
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
          <a className="onp-menuitem" href="/hesabim/">
            {t("app.myAccount")}
          </a>
          <button
            type="button"
            className="onp-menuitem"
            onClick={() => {
              setOpen(false);
              onShortcuts();
            }}
          >
            {t("app.shortcuts")} <kbd className="gs-kbd">?</kbd>
          </button>
          <button type="button" className="onp-menuitem" onClick={onSignOut} disabled={signingOut} aria-busy={signingOut}>
            {signingOut ? t("app.signingOut") : t("app.signOut")}
          </button>
        </Glass>
      ) : null}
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
