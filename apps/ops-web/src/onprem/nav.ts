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
  { id: "ayarlar", href: "/ayarlar/", label: "nav.settings", icon: "api-ayarlari", roles: [] },
  { id: "hesaplar", href: "/hesaplar/", label: "nav.accounts", icon: "hasta-yuku", roles: ["platform_operator", "auditor"] },
  { id: "kayitlar", href: "/kayitlar/", label: "nav.records", icon: "icerik", roles: ["platform_operator", "records_viewer", "auditor"] },
  // Research read-aloud recordings (RB-37): the admin role alone reads research (the API decides).
  { id: "arastirma", href: "/arastirma/", label: "nav.research", icon: "arastirma", roles: ["platform_operator"] },
  // Conversation traces (RB-50): anonymised, the admin role only (the API decides).
  { id: "izler", href: "/izler/", label: "nav.traces", icon: "izler", roles: ["platform_operator"] },
  // Participation and drop-off (RB-65): anonymised counts, the admin role only (the API decides).
  { id: "katilim", href: "/katilim/", label: "nav.telemetry", icon: "katilim", roles: ["platform_operator"] },
  // Line reports from the booth (RB-57): the admin role only (the API decides).
  { id: "bildirimler", href: "/bildirimler/", label: "nav.reports", icon: "hatalar", roles: ["platform_operator"] },
  // Acceptance test patients (owner decision 99): go-live identities with a same-day appointment.
  { id: "test-hastalari", href: "/test-hastalari/", label: "nav.testPatients", icon: "hasta-yuku", roles: ["platform_operator"] },
  // Question catalogue (decision 72): every signed-in admin may read it; editing, approving and media
  // regeneration are offered by role on the page (the API decides).
  { id: "sorular", href: "/sorular/", label: "nav.questions", icon: "sorular", roles: [] },
  // Question management: the tree of every department, structure revisions signed by a clinician, clip kits
  // and alerts. Every signed-in admin may read it; drafts, signing and kits are offered by role (the API decides).
  { id: "soru-yonetimi", href: "/soru-yonetimi/", label: "nav.questionAdmin", icon: "icerik", roles: [] },
  // Code tables (ICD): every signed-in admin may read them; only `platform_operator` changes them (the API decides).
  { id: "icd", href: "/icd/", label: "nav.icd", icon: "icd", roles: [] },
  // Department forms and routing (owner decisions 88-91): which question pack each department of the
  // appointment service gets. Every signed-in admin may read it; only `platform_operator` changes it.
  { id: "formlar", href: "/formlar/", label: "nav.forms", icon: "formlar", roles: [] },
  // Connections (RB-38): endpoint telemetry, access links, prompt versions. Every signed-in admin may
  // read them; only `platform_operator` changes prompts (the API decides).
  { id: "baglantilar", href: "/baglantilar/", label: "nav.connections", icon: "izleme", roles: [] },
  // Booth errors under their reference codes (owner request): every signed-in admin reads them; only
  // `platform_operator` resets a kiosk's lookup limit (the API decides). Today's count is the link's badge.
  { id: "kiosk-hatalari", href: "/kiosk-hatalari/", label: "nav.kioskErrors", icon: "hatalar", roles: [], badge: "kioskErrors" },
  { id: "adresler", href: "/adresler/", label: "nav.access", icon: "erisim", roles: [] },
  { id: "istemler", href: "/istemler/", label: "nav.prompts", icon: "modeller", roles: [] },
  { id: "hesabim", href: "/hesabim/", label: "nav.myAccount", icon: "erisim", roles: [] },
];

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
