import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { resetAdminApi } from "@/lib/adminApi";
import { completionSchema, compareCells, csvField, exportName, nextSort, selectFrom, sortRows, toCsv, toJson, toTsv, type SqlResult, type SqlSchema } from "@/lib/sqlExplorer";
import { PANEL_PAGES } from "@/onprem/nav";
import { ResultGrid } from "@/screens/sql/ResultGrid";
import { SqlExplorerScreen } from "@/screens/sql/SqlExplorer";

/**
 * The SQL explorer of the on-prem panel against answers shaped like the API's (`/admin/v1/sql`). The views
 * and columns are the masked views' own names; the rows are counts and codes, no patient data.
 */
const SCHEMA: SqlSchema = {
  schema: "explorer",
  row_limit: 1000,
  timeout_s: 10,
  functions: ["count", "lower"],
  views: [
    {
      name: "previsit_record",
      schema: "explorer",
      note: "Maskeli görünüm: public.previsit_record",
      columns: [
        { name: "id", type: "uuid", masked: false, note: null },
        { name: "tc_ref", type: "text", masked: true, note: "Anahtarlı özet (16 hane): aynı değer aynı özeti verir; değerin kendisi görünmez." },
        { name: "status", type: "text", masked: false, note: null },
      ],
    },
    { name: "audit_log", schema: "explorer", note: null, columns: [{ name: "action", type: "character varying(64)", masked: false, note: null }] },
  ],
};
const OK: SqlResult = {
  status: "ok",
  columns: [
    { name: "status", type: "text" },
    { name: "n", type: "int8" },
  ],
  rows: [
    ["filled", 12],
    ["empty", 3],
    [null, 7],
  ],
  row_count: 3,
  truncated: false,
  row_limit: 1000,
  duration_ms: 4,
  audit_id: 41,
};
const REFUSED: SqlResult = {
  status: "rejected",
  columns: [],
  rows: [],
  row_count: 0,
  truncated: false,
  row_limit: 1000,
  duration_ms: 0,
  audit_id: 42,
  error: { code: "function_not_allowed", message_tr: "Bu işlev gezginin izin listesinde yok.", word: "pg_sleep", sqlstate: null, detail: null, position: null },
};

type Call = { method: string; path: string; body: unknown; csrf: string | null };
let calls: Call[] = [];
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function serve(replies: Record<string, () => Response> = {}) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const url = new URL(input, "https://admin.test");
      const method = init.method ?? "GET";
      const path = url.pathname.replace("/admin/v1/", "");
      calls.push({ method, path, body: init.body ? JSON.parse(String(init.body)) : undefined, csrf: new Headers(init.headers).get("X-CSRF") });
      const reply = replies[`${method} ${path}`];
      if (reply) return reply();
      if (path === "auth/session") return json({ roles: ["auditor"], csrf_token: "csrf-1" });
      if (path === "sql/schema") return json(SCHEMA);
      if (path === "sql/saved" && method === "GET") return json({ items: [{ id: "s1", name: "Günlük sayım", sql: "SELECT count(*) FROM previsit_record", created_at: "2026-12-22T09:00:00Z", updated_at: "2026-12-22T09:00:00Z" }] });
      if (path === "sql/history") return json({ items: [{ id: 9, at: "2026-12-22T09:01:00Z", sql: "SELECT 1", status: "ok", rows: 1, duration_ms: 2 }] });
      if (path === "sql/query") return json(OK);
      if (path === "sql/saved" && method === "POST") return json({ id: "s2", name: "Yeni", sql: "x", created_at: "", updated_at: "" }, 201);
      return json({ error: { code: "not_found", message_tr: "Yok.", retryable: false } }, 404);
    }),
  );
}

beforeAll(() => {
  // jsdom lays nothing out; CodeMirror measures text ranges.
  const empty = () => Object.assign([], { item: () => null }) as unknown as DOMRectList;
  Range.prototype.getClientRects ??= empty;
  Range.prototype.getBoundingClientRect ??= () => new DOMRect();
  // A shadow root in jsdom has no getSelection; CodeMirror then asks the document (as in Safari).
  document.execCommand ??= () => false;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  resetAdminApi();
});

describe("the explorer's helpers", () => {
  it("writes RFC 4180 CSV and keeps spreadsheet formulas from running", () => {
    expect(csvField('a "b", c')).toBe('"a ""b"", c"');
    expect(csvField("=HYPERLINK(1)")).toBe("'=HYPERLINK(1)");
    expect(csvField(-3)).toBe("-3");
    expect(csvField(null)).toBe("");
    expect(toCsv(OK.columns, OK.rows)).toBe("status,n\r\nfilled,12\r\nempty,3\r\n,7\r\n");
  });

  it("writes JSON objects without losing a repeated column", () => {
    const out = JSON.parse(toJson([{ name: "a" }, { name: "a" }], [[1, 2]])) as unknown;
    expect(out).toEqual([{ a: 1, a_2: 2 }]);
    expect(toTsv([{ name: "x" }], [["a\tb\nc"]])).toBe("x\na b c");
  });

  it("sorts numbers by value, text in Turkish order, and keeps nulls last", () => {
    expect(sortRows(OK.rows, { column: 1, direction: "asc" }).map((r) => r[1])).toEqual([3, 7, 12]);
    expect(sortRows(OK.rows, { column: 0, direction: "desc" }).map((r) => r[0])).toEqual(["filled", "empty", null]);
    expect(sortRows(OK.rows, { column: 0, direction: "asc" }).map((r) => r[0])).toEqual(["empty", "filled", null]);
    expect(sortRows(OK.rows, null)).toEqual(OK.rows);
    expect(compareCells("ılık", "ışık")).toBeLessThan(0);
    expect(nextSort(null, 1)).toEqual({ column: 1, direction: "asc" });
    expect(nextSort({ column: 1, direction: "asc" }, 1)).toEqual({ column: 1, direction: "desc" });
    expect(nextSort({ column: 1, direction: "desc" }, 1)).toBeNull();
  });

  it("gives the editor every view under its name and the schema's", () => {
    const s = completionSchema(SCHEMA);
    expect(s.previsit_record).toEqual(["id", "tc_ref", "status"]);
    expect(s["explorer.audit_log"]).toEqual(["action"]);
    expect(selectFrom(SCHEMA.views[0]!)).toBe("SELECT id, tc_ref, status\nFROM previsit_record\nLIMIT 100;");
    expect(exportName("csv", new Date("2026-12-22T10:11:12.345Z"))).toBe("onvizit-sql-20261222T101112Z.csv");
  });

  it("is a page for the operator and the auditor only", () => {
    const page = PANEL_PAGES.find((p) => p.id === "veritabani");
    expect(page?.href).toBe("/veritabani/");
    expect([...(page?.roles ?? [])].sort()).toEqual(["auditor", "platform_operator"]);
  });
});

describe("the result grid", () => {
  it("sorts by a header, moves with the arrow keys and resizes from the keyboard", async () => {
    const copied = vi.fn();
    Object.assign(navigator, { clipboard: { writeText: vi.fn(async () => undefined) } });
    render(<ResultGrid columns={OK.columns} rows={OK.rows} label="Sonuç" onCopied={copied} />);
    const grid = screen.getByRole("grid", { name: "Sonuç" });
    const headers = within(grid).getAllByRole("columnheader");
    expect(headers.map((h) => h.getAttribute("aria-sort"))).toEqual(["none", "none"]);
    fireEvent.click(within(headers[1]!).getByRole("button"));
    expect(headers[1]).toHaveAttribute("aria-sort", "ascending");
    expect(within(grid).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("gridcell")[1]!.textContent)).toEqual(["3", "7", "12"]);
    expect(within(grid).getAllByRole("gridcell")[2]).toHaveTextContent("NULL");

    // One tab stop; the arrow keys move it.
    const cells = within(grid).getAllByRole("gridcell");
    fireEvent.focus(cells[0]!);
    fireEvent.keyDown(cells[0]!, { key: "ArrowRight" });
    await waitFor(() => expect(cells[1]).toHaveAttribute("tabindex", "0"));
    expect(cells[0]).toHaveAttribute("tabindex", "-1");
    fireEvent.keyDown(cells[1]!, { key: "Enter" });
    await waitFor(() => expect(copied).toHaveBeenCalled());
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith("3");

    const handle = within(headers[0]!).getByRole("separator");
    const before = Number(handle.getAttribute("aria-valuenow"));
    fireEvent.keyDown(handle, { key: "ArrowRight", shiftKey: true });
    expect(Number(handle.getAttribute("aria-valuenow"))).toBe(before + 40);
  });
});

describe("SQL gezgini", () => {
  it("shows the masked views, runs a query and shows its rows", async () => {
    serve();
    render(<SqlExplorerScreen />);
    expect(await screen.findByRole("button", { name: /^previsit_record 1 maskeli$/ })).toBeInTheDocument();
    expect(screen.getByText("1 maskeli")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^previsit_record 1 maskeli$/ }));
    expect(screen.getByText("Anahtarlı özet (16 hane): aynı değer aynı özeti verir; değerin kendisi görünmez.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "previsit_record için SELECT sorgusunu düzenleyiciye yaz" }));
    fireEvent.click(screen.getByRole("button", { name: "Çalıştır" }));
    const grid = await screen.findByRole("grid", { name: "Sorgu sonucu" });
    expect(within(grid).getAllByRole("row")).toHaveLength(4);
    const sent = calls.find((c) => c.path === "sql/query");
    expect(sent?.method).toBe("POST");
    expect(sent?.csrf).toBe("csrf-1");
    expect((sent?.body as { sql: string }).sql).toBe("SELECT id, tc_ref, status\nFROM previsit_record\nLIMIT 100;");
    expect(screen.getByText("3 satır · 4 ms", { selector: ".sqlx-status" })).toBeInTheDocument();
  });

  it("explains a refused query and still lets it be read in the history", async () => {
    serve({ "POST sql/query": () => json(REFUSED, 422) });
    render(<SqlExplorerScreen />);
    await screen.findByRole("button", { name: /^previsit_record 1 maskeli$/ });
    fireEvent.click(screen.getByRole("button", { name: "Çalıştır" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Bu işlev gezginin izin listesinde yok.");
    expect(alert).toHaveTextContent("Reddedilen sözcük: pg_sleep");
    expect(screen.queryByRole("grid")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Geçmiş" }));
    expect(screen.getByRole("tab", { name: "Geçmiş" })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByText("SELECT 1")).toBeInTheDocument();
  });

  it("exports the rows on the screen as CSV and saves the query under a name", async () => {
    serve();
    const created: Blob[] = [];
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: (b: Blob) => (created.push(b), "blob:sql"), revokeObjectURL: () => undefined }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    render(<SqlExplorerScreen />);
    await screen.findByRole("button", { name: /^previsit_record 1 maskeli$/ });
    fireEvent.click(screen.getByRole("button", { name: "Çalıştır" }));
    await screen.findByRole("grid");
    fireEvent.click(screen.getByRole("button", { name: "CSV indir" }));
    expect(click).toHaveBeenCalled();
    expect(await created[0]!.text()).toBe("status,n\r\nfilled,12\r\nempty,3\r\n,7\r\n");

    fireEvent.change(screen.getByLabelText("Bu sorguyu şu adla kaydet"), { target: { value: "Yeni" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Kaydet" }));
    });
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "sql/saved")).toBe(true));
    const saved = calls.find((c) => c.method === "POST" && c.path === "sql/saved");
    expect((saved?.body as { name: string }).name).toBe("Yeni");
    expect(screen.getByRole("button", { name: "Günlük sayım kayıtlı sorgusunu sil" })).toBeInTheDocument();
  });
});
