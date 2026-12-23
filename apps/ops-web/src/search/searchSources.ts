/**
 * The registry of searchable sources of the admin panel's global search, and what each admin page
 * declares as searchable (`searchSources.json`, shared with the API's `search_sources.py`). Every page of
 * `PANEL_PAGES` must declare its sources here: tests/unit/search.test.tsx and the API's
 * test_admin_search.py fail when a page is missing, when the two lists differ, or when a declared field
 * has no index.
 */
import declared from "./searchSources.json";

export type SourceId =
  | "page"
  | "action"
  | "setting"
  | "connection"
  | "question"
  | "icd"
  | "form"
  | "prompt"
  | "record"
  | "trace"
  | "line_report"
  | "media_job"
  | "audit"
  | "account";

export type SearchSource = {
  id: SourceId;
  /** `server`: the API searches it (PostgreSQL, folded); `client`: this page's own texts. */
  where: "server" | "client";
  /** Who may see its results (empty: every signed-in admin). */
  roles: ReadonlyArray<string>;
  /** The page a result opens, when it has one. */
  page: string | null;
  /** It touches patient data: found only by ids, days and filters, and every such search is audited. */
  patient_data: boolean;
  fields: ReadonlyArray<string>;
  filters: ReadonlyArray<string>;
};

export type PageDeclaration = { roles: ReadonlyArray<string>; sources: ReadonlyArray<SourceId>; note?: string };

export const SEARCH_SOURCES: ReadonlyArray<SearchSource> = declared.sources as SearchSource[];
export const PAGE_SOURCES: Readonly<Record<string, PageDeclaration>> = declared.pages as Record<string, PageDeclaration>;
export const SOURCE_BY_ID: ReadonlyMap<SourceId, SearchSource> = new Map(SEARCH_SOURCES.map((s) => [s.id, s]));

/** The order the groups are shown in: what is closest to the panel first, patient data last. */
export const GROUP_ORDER: ReadonlyArray<SourceId> = ["page", "action", "setting", "connection", "question", "icd", "form", "prompt", "account", "media_job", "line_report", "audit", "trace", "record"];

export const canSee = (roles: ReadonlyArray<string>, source: SearchSource) => source.roles.length === 0 || source.roles.some((r) => roles.includes(r));
