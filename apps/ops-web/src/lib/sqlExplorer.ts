/**
 * The SQL explorer of the on-prem admin panel (`/admin/v1/sql`): the client of the API and the pure helpers
 * of the page (sorting, CSV and JSON export, the editor's schema for autocomplete).
 *
 * The API decides everything that matters: who may open it (`platform_operator`, `auditor`), what may run
 * (one read statement, a closed list of functions), as which database role (`onvizit_readonly`, SELECT on
 * the masked views only), for how long and how many rows. The page only shows what comes back.
 */
import { adminRequest } from "./adminApi";

export const SQL_READERS: ReadonlyArray<string> = ["platform_operator", "auditor"];

export type SqlColumnInfo = { name: string; type: string; masked: boolean; note: string | null };
export type SqlView = { name: string; schema: string; note: string | null; columns: SqlColumnInfo[] };
export type SqlSchema = { schema: string; views: SqlView[]; row_limit: number; timeout_s: number; functions: string[] };

export type SqlStatus = "ok" | "rejected" | "error" | "timeout";
export type SqlError = {
  code: string;
  message_tr: string;
  word: string | null;
  sqlstate: string | null;
  detail: string | null;
  position: number | null;
};
export type Cell = string | number | boolean | null;
export type SqlResult = {
  status: SqlStatus;
  columns: Array<{ name: string; type: string }>;
  rows: Cell[][];
  row_count: number;
  truncated: boolean;
  row_limit: number;
  duration_ms: number;
  audit_id: number;
  error?: SqlError;
};
export type SqlHistoryItem = { id: number; at: string; sql: string; status: SqlStatus | null; rows: number | null; duration_ms: number | null };
export type SavedQuery = { id: string; name: string; sql: string; created_at: string; updated_at: string };

const sid = (value: string) => encodeURIComponent(value);

export const sqlApi = {
  schema: (signal?: AbortSignal) => adminRequest<SqlSchema>("GET", "/sql/schema", { signal }),
  /** A refused, failed or timed-out query answers 422 with the same shape and an `error`. */
  query: (sql: string, limit?: number, signal?: AbortSignal) =>
    adminRequest<SqlResult>("POST", "/sql/query", { body: limit ? { sql, limit } : { sql }, accept: [422], signal }),
  history: (signal?: AbortSignal) => adminRequest<{ items: SqlHistoryItem[] }>("GET", "/sql/history", { signal }),
  saved: {
    list: (signal?: AbortSignal) => adminRequest<{ items: SavedQuery[] }>("GET", "/sql/saved", { signal }),
    create: (name: string, sql: string) => adminRequest<SavedQuery>("POST", "/sql/saved", { body: { name, sql } }),
    update: (id: string, name: string, sql: string) => adminRequest<SavedQuery>("PUT", `/sql/saved/${sid(id)}`, { body: { name, sql } }),
    remove: (id: string) => adminRequest<void>("DELETE", `/sql/saved/${sid(id)}`),
  },
};

// --- sorting -------------------------------------------------------------------------------------------

export type Sort = { column: number; direction: "asc" | "desc" } | null;

const collator = new Intl.Collator("tr", { numeric: true, sensitivity: "base" });

/** Nulls last in either direction; numbers by value; everything else by Turkish collation. */
export function compareCells(a: Cell, b: Cell): number {
  if (a === b) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  if (typeof a === "number" && typeof b === "number") return a - b;
  if (typeof a === "boolean" && typeof b === "boolean") return Number(a) - Number(b);
  return collator.compare(String(a), String(b));
}

/** The rows in display order (a stable sort; the original order when `sort` is null). */
export function sortRows(rows: ReadonlyArray<Cell[]>, sort: Sort): Cell[][] {
  const indexed = rows.map((row, i) => ({ row, i }));
  if (sort) {
    const sign = sort.direction === "asc" ? 1 : -1;
    indexed.sort((x, y) => {
      const byCell = compareCells(x.row[sort.column] ?? null, y.row[sort.column] ?? null);
      // Nulls stay last when descending too.
      const nullish = x.row[sort.column] === null || y.row[sort.column] === null;
      return (nullish ? byCell : sign * byCell) || x.i - y.i;
    });
  }
  return indexed.map((x) => x.row);
}

export function nextSort(sort: Sort, column: number): Sort {
  if (!sort || sort.column !== column) return { column, direction: "asc" };
  if (sort.direction === "asc") return { column, direction: "desc" };
  return null;
}

// --- export --------------------------------------------------------------------------------------------

export function cellText(value: Cell): string {
  if (value === null) return "";
  return typeof value === "string" ? value : String(value);
}

/** One CSV field (RFC 4180). A text that a spreadsheet would run as a formula is prefixed with `'`. */
export function csvField(value: Cell): string {
  let text = cellText(value);
  if (typeof value === "string" && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[",\r\n;]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function toCsv(columns: ReadonlyArray<{ name: string }>, rows: ReadonlyArray<Cell[]>): string {
  const lines = [columns.map((c) => csvField(c.name)).join(","), ...rows.map((r) => r.map(csvField).join(","))];
  return lines.join("\r\n") + "\r\n";
}

/** The rows as JSON objects; a repeated column name gets `_2`, `_3`... so no value is lost. */
export function toJson(columns: ReadonlyArray<{ name: string }>, rows: ReadonlyArray<Cell[]>): string {
  const seen = new Map<string, number>();
  const keys = columns.map((c) => {
    const n = (seen.get(c.name) ?? 0) + 1;
    seen.set(c.name, n);
    return n === 1 ? c.name : `${c.name}_${n}`;
  });
  return JSON.stringify(rows.map((r) => Object.fromEntries(keys.map((k, i) => [k, r[i] ?? null]))), null, 2) + "\n";
}

/** Tab-separated, for pasting into a spreadsheet: the header and the given rows. */
export function toTsv(columns: ReadonlyArray<{ name: string }>, rows: ReadonlyArray<Cell[]>): string {
  const clean = (v: Cell) => cellText(v).replace(/[\t\r\n]+/g, " ");
  return [columns.map((c) => clean(c.name)).join("\t"), ...rows.map((r) => r.map(clean).join("\t"))].join("\n");
}

export function exportName(ext: "csv" | "json", now = new Date()): string {
  const stamp = now.toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
  return `onvizit-sql-${stamp}.${ext}`;
}

/** Saves a text as a file of this browser (no network: a blob URL). */
export function download(name: string, text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

// --- the editor's schema -------------------------------------------------------------------------------

/** `{ view: [columns] }` for @codemirror/lang-sql, under both the bare name and `explorer.<name>`. */
export function completionSchema(schema: SqlSchema | null): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const v of schema?.views ?? []) {
    const cols = v.columns.map((c) => c.name);
    out[v.name] = cols;
    out[`${v.schema}.${v.name}`] = cols;
  }
  return out;
}

/** The SQL a click on a view in the tree puts in the editor. */
export function selectFrom(view: SqlView, limit = 100): string {
  const cols = view.columns.map((c) => (/^[a-z_][a-z0-9_]*$/.test(c.name) ? c.name : `"${c.name.replace(/"/g, '""')}"`));
  return `SELECT ${cols.join(", ")}\nFROM ${view.name}\nLIMIT ${limit};`;
}

// --- the theme -----------------------------------------------------------------------------------------

export type Theme = "light" | "dark";
const THEME_KEY = "onvizit.admin.sql.theme";

export function storedTheme(): Theme | null {
  try {
    const v = window.localStorage.getItem(THEME_KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
}

export function storeTheme(theme: Theme): void {
  try {
    window.localStorage.setItem(THEME_KEY, theme);
  } catch {
    // A browser that keeps nothing: the choice lasts until the page closes.
  }
}
