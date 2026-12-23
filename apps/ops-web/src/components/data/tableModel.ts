/**
 * The pure part of {@link DataTable}: search, per-column filters, sorting, paging, CSV and what a table
 * keeps in this browser (row density, page size, saved filters). No React here, so every rule is a unit test.
 */

export type CellValue = string | number | boolean | null | undefined;
export type SortDir = "asc" | "desc";
export type Sort = { column: string; dir: SortDir } | null;
export type Density = "comfortable" | "compact";
/** 0 = every row on one (virtualised) page. */
export type PageSize = 0 | 25 | 50 | 100;
export const PAGE_SIZES: ReadonlyArray<PageSize> = [25, 50, 100, 0];

/** What the model needs of a column: its plain value, and whether it takes part in search/sort/filter/CSV. */
export type ModelColumn<R> = {
  id: string;
  header: string;
  value?: (row: R) => CellValue;
  /** Sort key when it differs from the shown value (a date, a count inside a sentence). */
  sortValue?: (row: R) => CellValue;
  sortable?: boolean;
  filter?: "text" | "select";
  /** Left out of the in-page search (an identifier column that would only add noise). */
  searchable?: boolean;
  csv?: boolean;
};

export type View = { search: string; filters: Record<string, string>; sort: Sort };
export const EMPTY_VIEW: View = { search: "", filters: {}, sort: null };

const LOCALE = "tr-TR";
const collator = new Intl.Collator(LOCALE, { numeric: true, sensitivity: "base" });

/** Text for search and filters: Turkish lower case, without diacritics, so "çocuk" finds "Cocuk" and "ÇOCUK". */
export function fold(text: string): string {
  return text
    .toLocaleLowerCase(LOCALE)
    .normalize("NFD")
    .replace(/\p{M}+/gu, "")
    .replace(/ı/g, "i");
}

export const asText = (v: CellValue): string => (v === null || v === undefined ? "" : typeof v === "boolean" ? (v ? "1" : "0") : String(v));

/** Rows that match the search (every word in some searchable column) and every column filter. */
export function applyView<R>(rows: ReadonlyArray<R>, columns: ReadonlyArray<ModelColumn<R>>, view: View): R[] {
  const words = fold(view.search).split(/\s+/).filter(Boolean);
  const searchable = columns.filter((c) => c.value && c.searchable !== false);
  const active = Object.entries(view.filters).filter(([, v]) => v !== "");
  let out = rows.filter((row) => {
    for (const [id, wanted] of active) {
      const col = columns.find((c) => c.id === id);
      if (!col?.value) continue;
      const have = asText(col.value(row));
      if (col.filter === "select" ? have !== wanted : !fold(have).includes(fold(wanted))) return false;
    }
    if (!words.length) return true;
    const hay = searchable.map((c) => fold(asText(c.value!(row)))).join(" ");
    return words.every((w) => hay.includes(w));
  });
  const sort = view.sort;
  const col = sort ? columns.find((c) => c.id === sort.column && (c.sortValue ?? c.value)) : undefined;
  if (sort && col) {
    const key = (col.sortValue ?? col.value)!;
    const sign = sort.dir === "asc" ? 1 : -1;
    // A stable sort; empty values last whichever way.
    out = out
      .map((row, i) => ({ row, i, v: key(row) }))
      .sort((a, b) => {
        const ea = a.v === null || a.v === undefined || a.v === "";
        const eb = b.v === null || b.v === undefined || b.v === "";
        if (ea !== eb) return ea ? 1 : -1;
        const c = typeof a.v === "number" && typeof b.v === "number" ? a.v - b.v : collator.compare(asText(a.v), asText(b.v));
        return c === 0 ? a.i - b.i : c * sign;
      })
      .map((x) => x.row);
  }
  return out;
}

/** Header click: ascending, then descending, then the table's own order. */
export function nextSort(current: Sort, column: string): Sort {
  if (!current || current.column !== column) return { column, dir: "asc" };
  return current.dir === "asc" ? { column, dir: "desc" } : null;
}

/** The distinct values of a column, for a select filter, in collation order. */
export function distinctValues<R>(rows: ReadonlyArray<R>, col: ModelColumn<R>): string[] {
  if (!col.value) return [];
  const seen = new Set<string>();
  for (const r of rows) {
    const v = asText(col.value(r));
    if (v !== "") seen.add(v);
  }
  return [...seen].sort((a, b) => collator.compare(a, b));
}

export type PageSlice = { from: number; to: number; pages: number; page: number };

/** 1-based page bounds. `from` is 0 when there is nothing to show. */
export function pageSlice(count: number, size: PageSize, page: number): PageSlice {
  if (size === 0 || count === 0) return { from: count ? 1 : 0, to: count, pages: 1, page: 1 };
  const pages = Math.max(1, Math.ceil(count / size));
  const p = Math.min(Math.max(1, page), pages);
  return { from: (p - 1) * size + 1, to: Math.min(count, p * size), pages, page: p };
}

/** One CSV field. Text that a spreadsheet would run as a formula is prefixed with an apostrophe. */
export function csvField(v: CellValue): string {
  let text = asText(v);
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/** RFC 4180 CSV of the given rows and columns, with a byte-order mark so spreadsheet programs read UTF-8. */
export function toCsv<R>(rows: ReadonlyArray<R>, columns: ReadonlyArray<ModelColumn<R>>): string {
  const cols = columns.filter((c) => c.value && c.csv !== false);
  const lines = [cols.map((c) => csvField(c.header)).join(",")];
  for (const r of rows) lines.push(cols.map((c) => csvField(c.value!(r))).join(","));
  return `\uFEFF${lines.join("\r\n")}\r\n`;
}

export const csvName = (id: string, at = new Date()) => `${id}-${at.toISOString().slice(0, 10)}.csv`;

// --- kept in this browser ---------------------------------------------------------------------------------

export type SavedFilter = { name: string; view: View; query?: string };
export type Stored = { density: Density; pageSize: PageSize; saved: SavedFilter[] };
export const DEFAULT_STORED: Stored = { density: "comfortable", pageSize: 25, saved: [] };
const storeKey = (id: string) => `onvizit.admin.table.${id}`;
const MAX_SAVED = 20;

function isView(v: unknown): v is View {
  if (!v || typeof v !== "object") return false;
  const o = v as Record<string, unknown>;
  const sortOk = o.sort === null || (typeof o.sort === "object" && typeof (o.sort as Record<string, unknown>).column === "string" && ((o.sort as Record<string, unknown>).dir === "asc" || (o.sort as Record<string, unknown>).dir === "desc"));
  return typeof o.search === "string" && !!o.filters && typeof o.filters === "object" && Object.values(o.filters as object).every((x) => typeof x === "string") && sortOk;
}

/** What this browser keeps for one table; anything unreadable falls back to the defaults. */
export function readStored(id: string, storage: Pick<Storage, "getItem"> | null = safeStorage()): Stored {
  try {
    const raw = storage?.getItem(storeKey(id));
    if (!raw) return DEFAULT_STORED;
    const o = JSON.parse(raw) as Record<string, unknown>;
    const density: Density = o.density === "compact" ? "compact" : "comfortable";
    const pageSize = PAGE_SIZES.includes(o.pageSize as PageSize) ? (o.pageSize as PageSize) : DEFAULT_STORED.pageSize;
    const saved = Array.isArray(o.saved)
      ? (o.saved as unknown[])
          .filter((s): s is SavedFilter => !!s && typeof s === "object" && typeof (s as SavedFilter).name === "string" && isView((s as SavedFilter).view))
          .map((s) => ({ name: s.name.slice(0, 60), view: s.view, ...(typeof s.query === "string" ? { query: s.query } : {}) }))
          .slice(0, MAX_SAVED)
      : [];
    return { density, pageSize, saved };
  } catch {
    return DEFAULT_STORED;
  }
}

export function writeStored(id: string, value: Stored, storage: Pick<Storage, "setItem"> | null = safeStorage()): void {
  try {
    storage?.setItem(storeKey(id), JSON.stringify({ ...value, saved: value.saved.slice(0, MAX_SAVED) }));
  } catch {
    // A browser that refuses storage keeps the choice for this page only.
  }
}

/** A saved filter under a name; the same name replaces the earlier one. */
export function withSaved(saved: ReadonlyArray<SavedFilter>, entry: SavedFilter): SavedFilter[] {
  const name = entry.name.trim().slice(0, 60);
  if (!name) return [...saved];
  return [...saved.filter((s) => s.name !== name), { ...entry, name }].slice(-MAX_SAVED);
}

function safeStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

// --- windowing ---------------------------------------------------------------------------------------------

export type RowWindow = { start: number; end: number; before: number; after: number };

/**
 * The rows to draw for a scroll position: those in view plus `overscan` on each side, and the height of the
 * space above and below them (estimated from the rows drawn so far).
 */
export function windowFor(count: number, scrollTop: number, viewport: number, rowHeight: number, overscan = 8): RowWindow {
  const h = Math.max(1, rowHeight);
  const start = Math.max(0, Math.floor(scrollTop / h) - overscan);
  const end = Math.min(count, Math.ceil((scrollTop + Math.max(viewport, h)) / h) + overscan);
  return { start, end, before: start * h, after: Math.max(0, count - end) * h };
}
