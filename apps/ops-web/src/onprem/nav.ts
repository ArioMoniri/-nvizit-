/**
 * The pages of the on-prem admin panel ("Önvizit Yönetim"). A page is listed here once; the sidebar, the
 * landing page and the "may this role open it" check all read this list. `roles` is who sees the link (empty:
 * every signed-in admin). It only hides what a role cannot use: the API decides on every request.
 *
 * The side menu (on-site spec 7983156093 B): four groups, Bugün · Görüşmeler · İçerik · Kurulum, with live
 * counts on Bağlantılar (what is down, red) and Satır bildirimleri (what waits). "Hesabım" and "Çıkış" are in
 * the user menu at the top right, not in the side menu.
 */
import type { MessageKey } from "./i18n";

export type PanelPage = {
  id: string;
  /** Directory address of the page in the static export. */
  href: string;
  label: MessageKey;
  /** Glyph id of components/NavIcon. */
  icon: string;
  roles: ReadonlyArray<string>;
  /** Shows test data only (acceptance patients, model evaluations): a badge and a tint. */
  test?: boolean;
  /** Not in the side menu (opened from the user menu). */
  menu?: false;
};

export const PANEL_PAGES: ReadonlyArray<PanelPage> = [
  // Bugün: what needs attention now.
  // The home page: what is degraded, today's visits, pending line reports, one primary action.
  { id: "genel-bakis", href: "/", label: "nav.home", icon: "izleme", roles: [] },
  // Connections (RB-38): endpoint telemetry and the drill-down of each endpoint's calls. Every signed-in admin.
  { id: "baglantilar", href: "/baglantilar/", label: "nav.connections", icon: "baglantilar", roles: [] },
  // Booth errors under their reference codes (#408): every signed-in admin reads them; only
  // `platform_operator` resets a kiosk's lookup limit (the API decides). Today's count is on the link.
  { id: "kiosk-hatalari", href: "/kiosk-hatalari/", label: "nav.kioskErrors", icon: "hatalar", roles: [] },
  // Line reports from the booth (RB-57): the admin role only (the API decides).
  { id: "bildirimler", href: "/bildirimler/", label: "nav.reports", icon: "hatalar", roles: ["platform_operator"] },
  // The monitoring dashboard: counts and durations only (per-minute rollups the API writes); every admin.
  { id: "izleme", href: "/izleme/", label: "nav.dashboard", icon: "kapasite", roles: [] },
  // Service-level objectives of the model and speech lanes (from MEDLOG). Every signed-in admin.
  { id: "hizmet-hedefleri", href: "/hizmet-hedefleri/", label: "nav.slo", icon: "guvenlik", roles: [] },
  // Görüşmeler: one shared filter bar (date range, bölüm, kırmızı) across these four pages.
  { id: "kayitlar", href: "/kayitlar/", label: "nav.records", icon: "medlog", roles: ["platform_operator", "records_viewer", "auditor"] },
  // Conversation traces (RB-50): anonymised, the admin role only (the API decides).
  { id: "izler", href: "/izler/", label: "nav.traces", icon: "izler", roles: ["platform_operator"] },
  // Where it broke (the step tracer, #325): error groups by origin step, a trace's waterfall. The admin role only.
  { id: "hata-kaynagi", href: "/hata-kaynagi/", label: "nav.errorOrigin", icon: "hatalar", roles: ["platform_operator"] },
  // Participation and drop-off (RB-65): anonymised counts, the admin role only (the API decides).
  { id: "katilim", href: "/katilim/", label: "nav.telemetry", icon: "katilim", roles: ["platform_operator"] },
  // Research read-aloud recordings (RB-37): the admin role alone reads research (the API decides).
  { id: "arastirma", href: "/arastirma/", label: "nav.research", icon: "arastirma", roles: ["platform_operator"] },
  // The read-only SQL explorer over the masked views (#324): the admin role and the auditor (the API decides).
  { id: "veritabani", href: "/veritabani/", label: "nav.sqlExplorer", icon: "veritabani", roles: ["platform_operator", "auditor"] },
  // İçerik.
  // Questions (decision 72) with question management merged in: wording, red rules, follow-up rules, voice
  // and video, signing and history. Every signed-in admin may read; editing and signing are offered by role.
  { id: "sorular", href: "/sorular/", label: "nav.questions", icon: "sorular", roles: [] },
  // Department forms (owner decisions 88-91): the form versions of each service code. Every signed-in admin
  // may read it; only `platform_operator` changes it.
  { id: "formlar", href: "/formlar/", label: "nav.forms", icon: "formlar", roles: [] },
  // Department mapping (#285): the appointment service's departments, their routes and the departments found.
  { id: "bolum-eslemesi", href: "/bolum-eslemesi/", label: "nav.departmentMap", icon: "eslesme", roles: [] },
  // Code tables (ICD): every signed-in admin may read them; only `platform_operator` changes them (the API decides).
  { id: "icd", href: "/icd/", label: "nav.icd", icon: "icd", roles: [] },
  { id: "istemler", href: "/istemler/", label: "nav.prompts", icon: "modeller", roles: [] },
  // Kurulum.
  { id: "ayarlar", href: "/ayarlar/", label: "nav.settings", icon: "api-ayarlari", roles: [] },
  { id: "adresler", href: "/adresler/", label: "nav.access", icon: "erisim", roles: [] },
  // Backups (owner decision 186): the last scheduled backup and its copy off the server. Every signed-in
  // admin may read it; the copy folder is a setting only `platform_operator` changes (the API decides).
  { id: "yedekler", href: "/yedekler/", label: "nav.backups", icon: "guvenlik", roles: [] },
  // Acceptance test patients (owner decision 99): go-live identities with a same-day appointment.
  { id: "test-hastalari", href: "/test-hastalari/", label: "nav.testPatients", icon: "hasta-yuku", roles: ["platform_operator"], test: true },
  // Issue 396: the acceptance and drill runs onvizitctl stored, and the test devices. Operator and auditor.
  { id: "test-ve-kabul", href: "/test-ve-kabul/", label: "nav.testing", icon: "guvenlik", roles: ["platform_operator", "auditor"], test: true },
  // The last `onvizitctl eval` run of each model lane (RB-40). Every signed-in admin.
  { id: "degerlendirmeler", href: "/degerlendirmeler/", label: "nav.evalRuns", icon: "guvenlik", roles: [], test: true },
  { id: "hesaplar", href: "/hesaplar/", label: "nav.accounts", icon: "hesap", roles: ["platform_operator", "auditor"] },
  // The user menu (top right).
  { id: "hesabim", href: "/hesabim/", label: "nav.myAccount", icon: "hesap", roles: [], menu: false },
];

/**
 * Old addresses that now live elsewhere: a bookmark still opens the right place. Question management is part
 * of Sorular; the keys are in Ayarlar, next to the service each belongs to.
 */
export const MOVED: ReadonlyArray<{ from: string; to: (search: URLSearchParams) => string }> = [
  {
    from: "/soru-yonetimi",
    to: (q) => {
      const tab = { changes: "imza", clips: "medya", alerts: "imza", tree: "sorular" }[q.get("view") ?? ""] ?? "sorular";
      const out = new URLSearchParams({ sekme: tab });
      if (q.get("view") === "tree") out.set("gorunum", "agac");
      if (q.get("department")) out.set("department", q.get("department")!);
      return `/sorular/?${out.toString()}`;
    },
  },
  { from: "/anahtarlar", to: () => "/ayarlar/#bolum-randevu" },
];

/** Where an old address goes now, or null. */
export function movedTo(pathname: string, search: string): string | null {
  const here = pathname.replace(/\/+$/, "") || "/";
  const found = MOVED.find((m) => m.from === here);
  return found ? found.to(new URLSearchParams(search)) : null;
}

export type NavGroup = {
  id: string;
  label: MessageKey;
  pages: ReadonlyArray<string>;
};

/** The side menu's groups, in order. Every page of {@link PANEL_PAGES} with a menu entry is in exactly one. */
export const NAV_GROUPS: ReadonlyArray<NavGroup> = [
  { id: "bugun", label: "nav.group.today", pages: ["genel-bakis", "baglantilar", "kiosk-hatalari", "bildirimler", "izleme", "hizmet-hedefleri"] },
  { id: "gorusmeler", label: "nav.group.visits", pages: ["kayitlar", "izler", "hata-kaynagi", "katilim", "arastirma", "veritabani"] },
  { id: "icerik", label: "nav.group.content", pages: ["sorular", "formlar", "bolum-eslemesi", "icd", "istemler"] },
  { id: "kurulum", label: "nav.group.setup", pages: ["ayarlar", "adresler", "yedekler", "test-hastalari", "test-ve-kabul", "degerlendirmeler", "hesaplar"] },
];

export const groupOf = (pageId: string) => NAV_GROUPS.find((g) => g.pages.includes(pageId));

/** The groups with the pages these roles may open (empty groups left out). */
export function groupsFor(roles: ReadonlyArray<string>): Array<NavGroup & { items: PanelPage[] }> {
  const allowed = new Map(pagesFor(roles).map((p) => [p.id, p]));
  return NAV_GROUPS.map((g) => ({ ...g, items: g.pages.flatMap((id) => (allowed.has(id) ? [allowed.get(id)!] : [])) })).filter((g) => g.items.length > 0);
}

export const SETTINGS_WRITERS: ReadonlyArray<string> = ["platform_operator"];
/** Who may open the pre-visit rows (decision 82); the API checks the same list on every call. */
export const RECORD_VIEWERS: ReadonlyArray<string> = ["platform_operator", "records_viewer", "auditor"];
export const ACCOUNT_MANAGERS: ReadonlyArray<string> = ["platform_operator"];
/** Who reads the line reports (the API's READERS of routes_admin_reports). */
export const REPORT_READERS: ReadonlyArray<string> = ["platform_operator"];

export const hasRole = (roles: ReadonlyArray<string>, wanted: ReadonlyArray<string>) => wanted.length === 0 || wanted.some((r) => roles.includes(r));

export const pagesFor = (roles: ReadonlyArray<string>) => PANEL_PAGES.filter((p) => hasRole(roles, p.roles));

const trimmed = (path: string) => path.replace(/\/+$/, "") || "/";

export function pageAt(pathname: string): PanelPage | undefined {
  const here = trimmed(pathname);
  if (here === "/") return PANEL_PAGES.find((p) => p.href === "/");
  return PANEL_PAGES.find((p) => p.href !== "/" && (here === trimmed(p.href) || here.startsWith(`${trimmed(p.href)}/`)));
}
