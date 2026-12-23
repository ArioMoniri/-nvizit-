/**
 * The pages of the on-prem admin panel. A page is listed here once; the sidebar, the landing page and
 * the "may this role open it" check all read this list. `roles` is who sees the link (empty: every
 * signed-in admin). It only hides what a role cannot use: the API decides on every request.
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
  /** A count shown on the link (read once per page load from the API). */
  badge?: "kioskErrors";
};

export const PANEL_PAGES: ReadonlyArray<PanelPage> = [
  // İzleme: what is happening now.
  // The monitoring dashboard: counts and durations only (per-minute rollups the API writes); every admin.
  { id: "izleme", href: "/izleme/", label: "nav.dashboard", icon: "izleme", roles: [] },
  // Connections (RB-38): endpoint telemetry and the drill-down of each endpoint's calls. Every signed-in admin.
  { id: "baglantilar", href: "/baglantilar/", label: "nav.connections", icon: "baglantilar", roles: [] },
  // Booth errors under their reference codes (#408): every signed-in admin reads them; only
  // `platform_operator` resets a kiosk's lookup limit (the API decides). Today's count is the link's badge.
  { id: "kiosk-hatalari", href: "/kiosk-hatalari/", label: "nav.kioskErrors", icon: "hatalar", roles: [], badge: "kioskErrors" },
  // Service-level objectives of the model and speech lanes (from MEDLOG). Every signed-in admin.
  { id: "hizmet-hedefleri", href: "/hizmet-hedefleri/", label: "nav.slo", icon: "kapasite", roles: [] },
  // Conversation traces (RB-50): anonymised, the admin role only (the API decides).
  { id: "izler", href: "/izler/", label: "nav.traces", icon: "izler", roles: ["platform_operator"] },
  // Where it broke (the step tracer): error groups by origin step, a trace's waterfall. The admin role only.
  { id: "hata-kaynagi", href: "/hata-kaynagi/", label: "nav.errorOrigin", icon: "hatalar", roles: ["platform_operator"] },
  // Participation and drop-off (RB-65): anonymised counts, the admin role only (the API decides).
  { id: "katilim", href: "/katilim/", label: "nav.telemetry", icon: "katilim", roles: ["platform_operator"] },
  // Klinik içerik.
  // Question catalogue (decision 72): every signed-in admin may read it; editing, approving and media
  // regeneration are offered by role on the page (the API decides).
  { id: "sorular", href: "/sorular/", label: "nav.questions", icon: "sorular", roles: [] },
  // Question management: the tree of every department, structure revisions signed by a clinician, clip kits
  // and alerts. Every signed-in admin may read it; drafts, signing and kits are offered by role (the API decides).
  { id: "soru-yonetimi", href: "/soru-yonetimi/", label: "nav.questionAdmin", icon: "icerik", roles: [] },
  // Department forms (owner decisions 88-91): the form versions of each service code. Every signed-in admin
  // may read it; only `platform_operator` changes it.
  { id: "formlar", href: "/formlar/", label: "nav.forms", icon: "formlar", roles: [] },
  // Department mapping (#285): the appointment service's departments, their routes and the departments found.
  { id: "bolum-eslemesi", href: "/bolum-eslemesi/", label: "nav.departmentMap", icon: "eslesme", roles: [] },
  // Code tables (ICD): every signed-in admin may read them; only `platform_operator` changes them (the API decides).
  { id: "icd", href: "/icd/", label: "nav.icd", icon: "icd", roles: [] },
  { id: "istemler", href: "/istemler/", label: "nav.prompts", icon: "modeller", roles: [] },
  // Kayıtlar.
  { id: "kayitlar", href: "/kayitlar/", label: "nav.records", icon: "medlog", roles: ["platform_operator", "records_viewer", "auditor"] },
  // Line reports from the booth (RB-57): the admin role only (the API decides).
  { id: "bildirimler", href: "/bildirimler/", label: "nav.reports", icon: "hatalar", roles: ["platform_operator"] },
  // Research read-aloud recordings (RB-37): the admin role alone reads research (the API decides).
  { id: "arastirma", href: "/arastirma/", label: "nav.research", icon: "arastirma", roles: ["platform_operator"] },
  // The read-only SQL explorer over the masked views: the admin role and the auditor (the API decides).
  { id: "veritabani", href: "/veritabani/", label: "nav.sqlExplorer", icon: "veritabani", roles: ["platform_operator", "auditor"] },
  // Test ve kabul: test data only, never mixed with real records.
  // Acceptance test patients (owner decision 99): go-live identities with a same-day appointment.
  { id: "test-hastalari", href: "/test-hastalari/", label: "nav.testPatients", icon: "hasta-yuku", roles: ["platform_operator"] },
  // The last `onvizitctl eval` run of each model lane (RB-40). Every signed-in admin.
  { id: "degerlendirmeler", href: "/degerlendirmeler/", label: "nav.evalRuns", icon: "guvenlik", roles: [] },
  // Sistem.
  { id: "ayarlar", href: "/ayarlar/", label: "nav.settings", icon: "api-ayarlari", roles: [] },
  { id: "hesaplar", href: "/hesaplar/", label: "nav.accounts", icon: "hasta-yuku", roles: ["platform_operator", "auditor"] },
  { id: "adresler", href: "/adresler/", label: "nav.access", icon: "erisim", roles: [] },
  // Backups (owner decision 186): the last scheduled backup and its copy off the server. Every signed-in
  // admin may read it; the copy folder is a setting only `platform_operator` changes (the API decides).
  { id: "yedekler", href: "/yedekler/", label: "nav.backups", icon: "guvenlik", roles: [] },
  // Write-only keys (RB-38): every admin sees whether each is set; only `platform_operator` sets one.
  { id: "anahtarlar", href: "/anahtarlar/", label: "nav.keys", icon: "anahtar", roles: [] },
  { id: "hesabim", href: "/hesabim/", label: "nav.myAccount", icon: "hesap", roles: [] },
];

export type NavGroup = {
  id: string;
  label: MessageKey;
  /** Pages of test data (a badge and a tint; never mixed with real data). */
  test?: boolean;
  pages: ReadonlyArray<string>;
};

/** The sidebar groups, in order (owner item 14). Every page of {@link PANEL_PAGES} is in exactly one. */
export const NAV_GROUPS: ReadonlyArray<NavGroup> = [
  { id: "izleme", label: "nav.group.monitoring", pages: ["izleme", "baglantilar", "kiosk-hatalari", "hizmet-hedefleri", "izler", "hata-kaynagi", "katilim"] },
  { id: "klinik", label: "nav.group.clinical", pages: ["sorular", "soru-yonetimi", "formlar", "bolum-eslemesi", "icd", "istemler"] },
  { id: "kayitlar", label: "nav.group.records", pages: ["kayitlar", "bildirimler", "arastirma", "veritabani"] },
  { id: "test", label: "nav.group.test", test: true, pages: ["test-hastalari", "degerlendirmeler"] },
  { id: "sistem", label: "nav.group.system", pages: ["ayarlar", "hesaplar", "adresler", "yedekler", "anahtarlar", "hesabim"] },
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

export const hasRole = (roles: ReadonlyArray<string>, wanted: ReadonlyArray<string>) => wanted.length === 0 || wanted.some((r) => roles.includes(r));

export const pagesFor = (roles: ReadonlyArray<string>) => PANEL_PAGES.filter((p) => hasRole(roles, p.roles));

const trimmed = (path: string) => path.replace(/\/+$/, "") || "/";

export function pageAt(pathname: string): PanelPage | undefined {
  const here = trimmed(pathname);
  return PANEL_PAGES.find((p) => here === trimmed(p.href) || here.startsWith(`${trimmed(p.href)}/`));
}
