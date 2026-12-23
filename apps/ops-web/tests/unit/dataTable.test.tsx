import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DataTable, type Column, type DataTableProps } from "@/components/data";
import { applyView, csvField, fold, nextSort, pageSlice, readStored, toCsv, windowFor, withSaved, writeStored } from "@/components/data/tableModel";
import type { SettingsDoc } from "@/lib/adminApi";
import { groupByPage, scopeOf, visibleSettings } from "@/onprem/settingsModel";

/** The shared data table and the settings page's navigation. Department names are made up for the test. */
type Row = { code: string; name: string; pack: string; fields: number };
const ROWS: Row[] = Array.from({ length: 89 }, (_, i) => ({ code: String(1000 + i), name: i % 2 ? `Çocuk Kliniği ${i}` : `Dahiliye ${i}`, pack: i % 3 ? "genel" : "dahiliye", fields: (i * 7) % 30 }));
const COLUMNS: Column<Row>[] = [
  { id: "code", header: "Kod", value: (r) => r.code },
  { id: "name", header: "Bölüm", value: (r) => r.name, filter: "text" },
  { id: "pack", header: "Soru seti", value: (r) => r.pack, filter: "select" },
  { id: "fields", header: "Alan", value: (r) => r.fields, align: "end", searchable: false },
];

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("tableModel", () => {
  it("searches every word across columns, Turkish letters and case ignored", () => {
    expect(fold("ÇOCUK İlçe ışık")).toBe("cocuk ilce isik");
    const found = applyView(ROWS, COLUMNS, { search: "cocuk 11", filters: {}, sort: null });
    expect(found.map((r) => r.name)).toEqual(["Çocuk Kliniği 11"]);
  });

  it("filters per column (contains for text, equals for a choice) and sorts with empty values last", () => {
    const view = { search: "", filters: { pack: "dahiliye", name: "dahiliye" }, sort: { column: "fields", dir: "desc" as const } };
    const found = applyView(ROWS, COLUMNS, view);
    expect(found.length).toBeGreaterThan(0);
    expect(found.every((r) => r.pack === "dahiliye" && r.name.startsWith("Dahiliye"))).toBe(true);
    expect(found.map((r) => r.fields)).toEqual([...found.map((r) => r.fields)].sort((a, b) => b - a));
    const blanks = applyView([{ v: "" }, { v: "b" }, { v: "a" }], [{ id: "v", header: "V", value: (r: { v: string }) => r.v }], { search: "", filters: {}, sort: { column: "v", dir: "asc" } });
    expect(blanks.map((r) => r.v)).toEqual(["a", "b", ""]);
    expect(nextSort(null, "a")).toEqual({ column: "a", dir: "asc" });
    expect(nextSort({ column: "a", dir: "asc" }, "a")).toEqual({ column: "a", dir: "desc" });
    expect(nextSort({ column: "a", dir: "desc" }, "a")).toBeNull();
  });

  it("pages with a count and keeps the page in range", () => {
    expect(pageSlice(89, 25, 1)).toEqual({ from: 1, to: 25, pages: 4, page: 1 });
    expect(pageSlice(89, 25, 9)).toEqual({ from: 76, to: 89, pages: 4, page: 4 });
    expect(pageSlice(0, 25, 1)).toEqual({ from: 0, to: 0, pages: 1, page: 1 });
    expect(pageSlice(89, 0, 3)).toEqual({ from: 1, to: 89, pages: 1, page: 1 });
  });

  it("writes CSV that a spreadsheet reads as text: quoted, with a byte-order mark, formulas defused", () => {
    expect(csvField('a "b", c')).toBe('"a ""b"", c"');
    expect(csvField("=HYPERLINK(1)")).toBe("'=HYPERLINK(1)");
    expect(csvField("-3")).toBe("'-3");
    expect(toCsv(ROWS.slice(0, 2), COLUMNS).startsWith("\uFEFFKod,Bölüm,Soru seti,Alan\r\n1000,Dahiliye 0,dahiliye,0\r\n")).toBe(true);
  });

  it("keeps density, page size and saved filters in this browser, and ignores anything unreadable", () => {
    const saved = withSaved([], { name: " Çocuk ", view: { search: "çocuk", filters: {}, sort: null } });
    writeStored("t", { density: "compact", pageSize: 50, saved });
    expect(readStored("t")).toEqual({ density: "compact", pageSize: 50, saved: [{ name: "Çocuk", view: { search: "çocuk", filters: {}, sort: null } }] });
    window.localStorage.setItem("onvizit.admin.table.bad", '{"density":"huge","pageSize":7,"saved":[{"name":1}]}');
    expect(readStored("bad")).toEqual({ density: "comfortable", pageSize: 25, saved: [] });
    window.localStorage.setItem("onvizit.admin.table.worse", "{not json");
    expect(readStored("worse").pageSize).toBe(25);
  });

  it("draws the rows in view plus a margin, and keeps the height of the rest", () => {
    expect(windowFor(1000, 0, 600, 50, 5)).toEqual({ start: 0, end: 17, before: 0, after: 983 * 50 });
    expect(windowFor(1000, 5000, 600, 50, 5)).toEqual({ start: 95, end: 117, before: 95 * 50, after: 883 * 50 });
  });
});

describe("DataTable", () => {
  const table = (extra: Partial<DataTableProps<Row>> = {}) => render(<DataTable id="test" title="Bölümler" rows={ROWS} rowKey={(r) => r.code} columns={COLUMNS} noun="departments" {...extra} />);
  const bodyRows = () => within(screen.getByRole("table", { name: "Bölümler" })).getAllByRole("row").slice(1);
  const count = () => document.querySelector(".dt-count")!.textContent;

  it("counts 89 bölümden 1–25, pages, and changes the page size", () => {
    table();
    expect(count()).toBe("89 bölümden 1–25");
    expect(bodyRows()).toHaveLength(25);
    fireEvent.click(screen.getByRole("button", { name: "Sonraki sayfa" }));
    expect(count()).toBe("89 bölümden 26–50");
    expect(screen.getByText("Sayfa 2 / 4")).toBeTruthy();
    fireEvent.change(screen.getByRole("combobox", { name: "Sayfa başına" }), { target: { value: "50" } });
    expect(bodyRows()).toHaveLength(50);
    expect(count()).toBe("89 bölümden 1–50");
    expect(readStored("test").pageSize).toBe(50);
  });

  it("searches, filters per column and sorts from the header, and says how many match", () => {
    table();
    fireEvent.change(screen.getByRole("searchbox", { name: "Bu tabloda ara" }), { target: { value: "çocuk" } });
    expect(count()).toBe("44 bölümden 1–25 (toplam 89)");
    fireEvent.click(screen.getByRole("button", { name: "Sütun süzgeçleri" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Soru seti" }), { target: { value: "dahiliye" } });
    expect(screen.getByRole("button", { name: "Sütun süzgeçleri (1 açık)" })).toBeTruthy();
    expect(bodyRows().every((r) => r.textContent!.includes("dahiliye"))).toBe(true);
    const head = screen.getByRole("columnheader", { name: "Alan" });
    fireEvent.click(within(head).getByRole("button"));
    expect(head.getAttribute("aria-sort")).toBe("ascending");
    const values = bodyRows().map((r) => Number(r.lastElementChild!.textContent));
    expect(values).toEqual([...values].sort((a, b) => a - b));
    fireEvent.click(within(head).getByRole("button"));
    expect(head.getAttribute("aria-sort")).toBe("descending");
  });

  it("saves a filter by name in this browser and applies it again", () => {
    table();
    const search = () => screen.getByRole("searchbox", { name: "Bu tabloda ara" }) as HTMLInputElement;
    fireEvent.change(search(), { target: { value: "dahiliye 1" } });
    fireEvent.click(screen.getByRole("button", { name: "Süzgeci kaydet" }));
    const name = screen.getByRole("textbox", { name: "Süzgecin adı" });
    fireEvent.change(name, { target: { value: "Dahiliye on" } });
    fireEvent.submit(name.closest("form")!);
    expect(screen.getByRole("status").textContent).toContain("Dahiliye on");
    fireEvent.change(search(), { target: { value: "" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Kayıtlı süzgeçler" }), { target: { value: "Dahiliye on" } });
    expect(search().value).toBe("dahiliye 1");
    expect(readStored("test").saved.map((s) => s.name)).toEqual(["Dahiliye on"]);
  });

  it("switches row density and keeps it", () => {
    table();
    const button = screen.getByRole("button", { name: /Satır yoğunluğu/ });
    expect(button.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(button);
    expect(document.querySelector(".dt")!.getAttribute("data-density")).toBe("compact");
    expect(readStored("test").density).toBe("compact");
  });

  it("downloads the matching rows as CSV, every page of them", () => {
    const blobs: Blob[] = [];
    const created = vi.fn((b: Blob) => (blobs.push(b), "blob:test"));
    Object.assign(URL, { createObjectURL: created, revokeObjectURL: () => undefined });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    table();
    fireEvent.change(screen.getByRole("searchbox", { name: "Bu tabloda ara" }), { target: { value: "çocuk" } });
    fireEvent.click(screen.getByRole("button", { name: "CSV indir" }));
    expect(click).toHaveBeenCalledTimes(1);
    expect(blobs[0]!.type).toBe("text/csv;charset=utf-8");
    expect(screen.getByRole("status").textContent).toBe("44 satır CSV olarak indirildi.");
  });

  it("offers no CSV where the rows must not leave the panel", () => {
    table({ csv: false });
    expect(screen.queryByRole("button", { name: "CSV indir" })).toBeNull();
  });

  it("opens a row in a side drawer, from its button or the row, and closes it with Escape", async () => {
    table({ openLabel: (r) => r.code, drawer: { title: (r) => r.name, body: (r) => <p>Alan sayısı {r.fields}</p> } });
    fireEvent.click(screen.getByRole("button", { name: "Ayrıntıyı aç: 1003" }));
    const drawer = await screen.findByRole("dialog", { name: "Çocuk Kliniği 3" });
    expect(drawer.textContent).toContain("Alan sayısı 21");
    fireEvent.keyDown(drawer, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(bodyRows()[4]!.lastElementChild!);
    expect(await screen.findByRole("dialog", { name: "Dahiliye 4" })).toBeTruthy();
  });

  it("runs a bulk action on the selected rows after asking, and reports the result", async () => {
    const run = vi.fn(async (rows: Row[]) => ({ ok: rows.length - 1, failed: 1 }));
    table({ openLabel: (r) => r.code, bulk: [{ id: "x", label: "Genel sete yönlendir", confirm: true, run }] });
    fireEvent.click(screen.getByRole("checkbox", { name: "Seç: 1000" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Seç: 1001" }));
    const bar = screen.getByRole("group", { name: "Seçili satırlar" });
    expect(bar.textContent).toContain("2 satır seçili");
    fireEvent.click(within(bar).getByRole("button", { name: "Genel sete yönlendir" }));
    expect(run).not.toHaveBeenCalled();
    expect(bar.textContent).toContain("Genel sete yönlendir: 2 satıra uygulansın mı?");
    fireEvent.click(within(bar).getByRole("button", { name: "Evet, uygula" }));
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
    expect(run.mock.calls[0]![0].map((r) => r.code)).toEqual(["1000", "1001"]);
    expect(await screen.findByText("1 satıra uygulandı, 1 satırda uygulanamadı.")).toBeTruthy();
    // Select-all takes every matching row, across pages.
    fireEvent.click(screen.getByRole("checkbox", { name: "Süzgece uyan tüm satırları seç (89)" }));
    expect(screen.getByRole("group", { name: "Seçili satırlar" }).textContent).toContain("89 satır seçili");
  });

  it("draws a window of a long list and keeps the full row count for assistive technology", () => {
    const many = Array.from({ length: 500 }, (_, i) => ({ code: String(i), name: `Bölüm ${i}`, pack: "genel", fields: i }));
    render(<DataTable id="many" title="Çok" rows={many} rowKey={(r) => r.code} columns={COLUMNS} noun="departments" />);
    fireEvent.change(screen.getByRole("combobox", { name: "Sayfa başına" }), { target: { value: "0" } });
    const t = screen.getByRole("table", { name: "Çok" });
    expect(t.getAttribute("aria-rowcount")).toBe("501");
    const drawn = t.querySelectorAll("tbody tr[data-row]").length;
    expect(drawn).toBeGreaterThan(0);
    expect(drawn).toBeLessThan(60);
    expect(count()).toBe("500 bölümden 1–500");
  });

  it("pages on the server with links, and keeps the page's own filters with a saved filter", () => {
    render(
      <DataTable
        id="srv"
        title="Kayıtlar"
        rows={ROWS.slice(0, 25)}
        rowKey={(r) => r.code}
        columns={COLUMNS}
        noun="records"
        server={{ total: 60, offset: 25, prev: "/kayitlar/?red=true", next: "/kayitlar/?red=true&offset=50", query: "red=true", base: "/kayitlar/" }}
      />,
    );
    expect(count()).toBe("60 kayıttan 26–50");
    const pages = within(screen.getByRole("navigation", { name: "Sayfalar" }));
    expect(pages.getByRole("link", { name: "Sonraki sayfa" }).getAttribute("href")).toBe("/kayitlar/?red=true&offset=50");
    expect(screen.queryByRole("combobox", { name: "Sayfa başına" })).toBeNull();
    expect(screen.getByRole("searchbox", { name: "Bu sayfadaki satırlarda ara" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Süzgeci kaydet" }));
    const name = screen.getByRole("textbox", { name: "Süzgecin adı" });
    fireEvent.change(name, { target: { value: "Kırmızılar" } });
    fireEvent.submit(name.closest("form")!);
    expect(readStored("srv").saved).toEqual([{ name: "Kırmızılar", view: { search: "", filters: {}, sort: null }, query: "red=true" }]);
  });
});

describe("settings navigation", () => {
  const DOC = JSON.parse(readFileSync(join(process.cwd(), "tests/fixtures/onprem/settings.json"), "utf8")) as SettingsDoc;
  const groups = groupByPage(DOC);

  it("opens the group the address names, every group, or the restart ones; the first group otherwise", () => {
    expect(scopeOf("", groups)).toEqual({ kind: "group", page: groups[0]!.page });
    expect(scopeOf("#grup-voice", groups)).toEqual({ kind: "group", page: "Settings › Voice" });
    expect(scopeOf("#tum", groups)).toEqual({ kind: "all" });
    expect(scopeOf("#yeniden-baslatma", groups)).toEqual({ kind: "restart" });
    expect(scopeOf("#grup-yok", groups)).toEqual({ kind: "group", page: groups[0]!.page });
  });

  it("searches every group by name, help and key, and keeps only changed settings on request", () => {
    expect([...visibleSettings(DOC, { kind: "group", page: "Settings › Voice" }, "", false, "tr").groups]).toEqual(["Settings › Voice"]);
    expect(visibleSettings(DOC, { kind: "group", page: "Access" }, "konuşma hızı", false, "tr").items.has("voice.rate_default")).toBe(true);
    expect(visibleSettings(DOC, { kind: "all" }, "pen_sound.volume", false, "tr").items).toEqual(new Set(["pen_sound.volume"]));
    expect(visibleSettings({ ...DOC, changed: ["voice.rate_default"] }, { kind: "all" }, "", true, "tr").items).toEqual(new Set(["voice.rate_default"]));
    const restart = visibleSettings(DOC, { kind: "restart" }, "", false, "tr");
    expect(restart.items.size).toBe(DOC.items.filter((i) => i.takes_effect !== "live").length);
    expect(restart.items.has("access.booth_port")).toBe(true);
    expect(restart.items.has("voice.rate_default")).toBe(false);
  });
});
