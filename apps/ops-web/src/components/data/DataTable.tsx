"use client";
import { Drawer } from "@onvizit/ui";
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { Button, type ButtonVariant } from "@/components/ui";
import { translateOr, useI18n } from "@/onprem/i18n";
import {
  applyView,
  csvName,
  distinctValues,
  EMPTY_VIEW,
  nextSort,
  PAGE_SIZES,
  pageSlice,
  readStored,
  toCsv,
  windowFor,
  withSaved,
  writeStored,
  type Density,
  type ModelColumn,
  type PageSize,
  type Stored,
  type View,
} from "./tableModel";

export type Column<R> = ModelColumn<R> & {
  /** What the cell shows; the plain `value` when left out. */
  cell?: (row: R) => ReactNode;
  /** Options of a `select` filter (value → label); the column's distinct values when left out. */
  options?: ReadonlyArray<{ value: string; label: string }>;
  align?: "start" | "end";
  /** Narrowest width before the table scrolls sideways (e.g. "14ch"). */
  minWidth?: string;
  /** Keeps the cell on one line. */
  nowrap?: boolean;
  /** A second, quieter line under the cell (outside the row's open button in the first column). */
  sub?: (row: R) => ReactNode;
};

export type BulkAction<R> = {
  id: string;
  label: string;
  variant?: ButtonVariant;
  /** Asks once before it runs on the selected rows. */
  confirm?: boolean;
  /** Whether the action applies to these rows (the button is disabled otherwise). */
  enabled?: (rows: R[]) => boolean;
  /** Runs on the selected rows; answers how many succeeded and failed (all succeeded when it answers nothing). */
  run: (rows: R[]) => Promise<{ ok: number; failed: number } | void | null>;
};

/** Server-side paging: the rows are one page of `total`; the addresses or the handler move between pages. */
export type ServerPaging = {
  total: number;
  offset: number;
  prev?: string | null;
  next?: string | null;
  /** "Load more" in place of next/previous. */
  more?: string | (() => void) | null;
  /** The page's own filters as a query string, kept with a saved filter; applying one loads `base?query`. */
  query?: string;
  base?: string;
};

export type TableNoun = "departments" | "mappings" | "versions" | "questions" | "records" | "reports" | "accounts" | "testPatients" | "traces" | "actions";

export type DataTableProps<R> = {
  /** Names the table in this browser's storage and in DOM ids; one per table, stable. */
  id: string;
  title: string;
  rows: ReadonlyArray<R>;
  rowKey: (row: R) => string;
  columns: ReadonlyArray<Column<R>>;
  /** The rows' noun in the count line (`departments`: "bölümden" in "89 bölümden 1–25"). */
  noun: TableNoun;
  server?: ServerPaging;
  /** The side drawer a row opens. */
  drawer?: { title: (row: R) => ReactNode; description?: (row: R) => ReactNode; body: (row: R) => ReactNode };
  /** A row opens something else (the screen's own drawer). */
  onOpen?: (row: R) => void;
  /** The row's name for its selection box ("Seç: {label}"); the open button is named by its visible text. */
  openLabel?: (row: R) => string;
  bulk?: ReadonlyArray<BulkAction<R>>;
  /** Selection held by the screen (its own actions on the selected rows); the table holds it otherwise. */
  selection?: { keys: ReadonlyArray<string>; onChange: (keys: string[]) => void };
  /** CSV of the matching rows; off for rows that must not leave the panel. */
  csv?: boolean;
  /** Saved filters keep the in-page search text; off where that text could name a person. */
  saveSearch?: boolean;
  /** Rows beyond which only the rows in view are drawn. */
  virtualizeAt?: number;
  rowClassName?: (row: R) => string | undefined;
  /** Extra controls at the end of the toolbar. */
  toolbar?: ReactNode;
};

const FALLBACK_ROW_H = 48;
const FALLBACK_VIEWPORT = 600;

/**
 * The admin panel's one table for long lists: in-page search, per-column filters, sorting, a sticky header
 * and first column inside its own scroller (the page never scrolls sideways), paging with a count, saved
 * filters and row density kept in this browser, CSV of the matching rows, a side drawer per row and bulk
 * actions on selected rows. Long pages draw only the rows in view.
 */
export function DataTable<R>(props: DataTableProps<R>) {
  const { id, title, rows, rowKey, columns, noun, server, drawer, onOpen, openLabel, bulk, selection, csv = true, saveSearch = true, virtualizeAt = 60, rowClassName, toolbar } = props;
  const { t, lang } = useI18n();
  const uid = useId();
  const [stored, setStored] = useState<Stored>(() => readStored(id));
  const [view, setView] = useState<View>(EMPTY_VIEW);
  const [page, setPage] = useState(1);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [naming, setNaming] = useState(false);
  const [savedName, setSavedName] = useState("");
  const [chosenSaved, setChosenSaved] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [ownSelected, setOwnSelected] = useState<ReadonlySet<string>>(new Set());
  const keys = useMemo(() => new Set(rows.map(rowKey)), [rows, rowKey]);
  // A row that left the data leaves the selection.
  const selected: ReadonlySet<string> = useMemo(() => new Set([...(selection ? selection.keys : ownSelected)].filter((k) => keys.has(k))), [selection, ownSelected, keys]);
  const selectionChange = selection?.onChange;
  const setSelected = useCallback(
    (next: ReadonlySet<string> | ((s: ReadonlySet<string>) => ReadonlySet<string>)) => {
      if (selectionChange) selectionChange([...(typeof next === "function" ? next(selected) : next)]);
      else setOwnSelected(next);
    },
    [selectionChange, selected],
  );
  const [confirming, setConfirming] = useState<string | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [openKey, setOpenKey] = useState<string | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const tbody = useRef<HTMLTableSectionElement>(null);

  const remember = useCallback(
    (patch: Partial<Stored>) =>
      setStored((s) => {
        const next = { ...s, ...patch };
        writeStored(id, next);
        return next;
      }),
    [id],
  );

  const shown = useMemo(() => applyView(rows, columns, view), [rows, columns, view]);
  const pageSize: PageSize = server ? 0 : stored.pageSize;
  const slice = pageSlice(shown.length, pageSize, page);
  const pageRows = pageSize === 0 ? shown : shown.slice(slice.from - 1, slice.to);
  const filterable = server ? [] : columns.filter((c) => c.filter && c.value);
  const activeFilters = Object.values(view.filters).filter((v) => v !== "").length;
  const selectable = !!bulk?.length || !!selection;
  const opens = !!drawer || !!onOpen;
  const chosen = useMemo(() => rows.filter((r) => selected.has(rowKey(r))), [rows, rowKey, selected]);


  // --- windowing: long pages draw the rows in view and keep the scroll height ---
  const virtual = pageRows.length > virtualizeAt;
  const [scroll, setScroll] = useState({ top: 0, height: FALLBACK_VIEWPORT, rowH: FALLBACK_ROW_H });
  const frame = useRef(0);
  const onScroll = useCallback(() => {
    if (!virtual) return;
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      const el = scroller.current;
      if (el) setScroll((s) => (s.top === el.scrollTop && s.height === (el.clientHeight || FALLBACK_VIEWPORT) ? s : { ...s, top: el.scrollTop, height: el.clientHeight || FALLBACK_VIEWPORT }));
    });
  }, [virtual]);
  useLayoutEffect(() => {
    if (!virtual || !tbody.current) return;
    const drawn = [...tbody.current.querySelectorAll<HTMLTableRowElement>("tr[data-row]")];
    const total = drawn.reduce((n, r) => n + r.offsetHeight, 0);
    const avg = drawn.length && total ? total / drawn.length : FALLBACK_ROW_H;
    const height = scroller.current?.clientHeight || FALLBACK_VIEWPORT;
    if (Math.abs(avg - scroll.rowH) > 0.5 || height !== scroll.height) setScroll((s) => ({ ...s, rowH: avg, height }));
  }, [virtual, pageRows, scroll.top, scroll.rowH, scroll.height]);
  useEffect(() => () => cancelAnimationFrame(frame.current), []);
  const win = virtual ? windowFor(pageRows.length, scroll.top, scroll.height, scroll.rowH) : { start: 0, end: pageRows.length, before: 0, after: 0 };
  const drawnRows = pageRows.slice(win.start, win.end);

  const changeView = (next: View) => {
    setView(next);
    setPage(1);
    setChosenSaved("");
    if (scroller.current) scroller.current.scrollTop = 0;
  };
  const setFilter = (col: string, value: string) => changeView({ ...view, filters: { ...view.filters, [col]: value } });

  const saveCurrent = () => {
    const name = savedName.trim();
    if (!name) return;
    const entry = { name, view: saveSearch ? view : { ...view, search: "" }, ...(server?.query !== undefined ? { query: server.query } : {}) };
    remember({ saved: withSaved(stored.saved, entry) });
    setChosenSaved(name);
    setNaming(false);
    setSavedName("");
    setMessage(t("table.saved.done", { name }));
  };
  const applySaved = (name: string) => {
    setChosenSaved(name);
    const entry = stored.saved.find((s) => s.name === name);
    if (!entry) return;
    if (server?.base !== undefined && entry.query !== undefined && entry.query !== (server.query ?? "")) {
      // The panel is plain files: a page's filters are its address, loaded in full.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign(`${server.base}${entry.query ? `?${entry.query}` : ""}`);
      return;
    }
    setView(entry.view);
    setPage(1);
    setMessage(t("table.saved.applied", { name }));
  };
  const removeSaved = () => {
    if (!chosenSaved) return;
    remember({ saved: stored.saved.filter((s) => s.name !== chosenSaved) });
    setMessage(t("table.saved.removed", { name: chosenSaved }));
    setChosenSaved("");
  };

  const downloadCsv = () => {
    const text = toCsv(shown, columns);
    if (typeof URL.createObjectURL !== "function") return;
    const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = csvName(id);
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setMessage(t("table.csv.done", { n: shown.length }));
  };

  const toggle = (key: string) =>
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  const shownKeys = shown.map(rowKey);
  const allShownSelected = shownKeys.length > 0 && shownKeys.every((k) => selected.has(k));
  const someShownSelected = shownKeys.some((k) => selected.has(k));
  const headerBox = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (headerBox.current) headerBox.current.indeterminate = someShownSelected && !allShownSelected;
  }, [someShownSelected, allShownSelected]);

  const runBulk = async (action: BulkAction<R>) => {
    setConfirming(null);
    setRunning(action.id);
    setMessage(null);
    try {
      const result = await action.run(chosen);
      // null: the action says what happened itself (a quote to confirm, a dialog).
      if (result !== null) {
        const ok = result ? result.ok : chosen.length;
        const failed = result ? result.failed : 0;
        setMessage(failed ? t("table.bulk.partial", { ok, failed }) : t("table.bulk.done", { n: ok }));
        setSelected(new Set());
      }
    } finally {
      setRunning(null);
    }
  };

  const openRow = (row: R) => {
    if (onOpen) onOpen(row);
    else if (drawer) setOpenKey(rowKey(row));
  };
  const onRowClick = (e: MouseEvent<HTMLTableRowElement>, row: R) => {
    if (!opens) return;
    // A press on a control of the row does what the control does.
    if ((e.target as HTMLElement).closest("a, button, input, select, textarea, label, summary, [role=button]")) return;
    if (window.getSelection?.()?.toString()) return;
    openRow(row);
  };
  const openRowData = openKey === null ? undefined : rows.find((r) => rowKey(r) === openKey);

  // --- the count line: "89 bölümden 1–25" ---
  const total = server ? server.total : shown.length;
  const from = server ? (rows.length ? server.offset + 1 : 0) : slice.from;
  const to = server ? server.offset + rows.length : slice.to;
  const filtered = !server && shown.length !== rows.length;
  const colCount = columns.length + (selectable ? 1 : 0);
  const sortOf = (c: Column<R>) => (view.sort?.column === c.id ? view.sort.dir : null);

  return (
    <div className="dt" data-density={stored.density} data-table={id}>
      <div className="dt-toolbar">
        <label className="dt-search">
          <span className="dt-label">{t(server ? "table.search.page" : "table.search")}</span>
          <input type="search" value={view.search} autoComplete="off" spellCheck={false} onChange={(e) => changeView({ ...view, search: e.currentTarget.value })} />
        </label>
        {filterable.length ? (
          <Button variant="secondary" size="md" aria-expanded={filtersOpen} aria-controls={`${uid}-filters`} onClick={() => setFiltersOpen((o) => !o)}>
            {activeFilters ? t("table.filters.on", { n: activeFilters }) : t("table.filters")}
          </Button>
        ) : null}
        <div className="dt-saved" role="group" aria-label={t("table.saved")}>
          <label className="dt-saved__pick">
            <span className="ops-visually-hidden">{t("table.saved")}</span>
            <select value={chosenSaved} onChange={(e) => applySaved(e.currentTarget.value)}>
              <option value="">{stored.saved.length ? t("table.saved.choose") : t("table.saved")}</option>
              {stored.saved.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
          {chosenSaved ? (
            <Button variant="tertiary" size="md" onClick={removeSaved}>
              {t("table.saved.remove")}
            </Button>
          ) : null}
          {naming ? (
            <form
              className="dt-saved__name"
              onSubmit={(e) => {
                e.preventDefault();
                saveCurrent();
              }}
            >
              <label>
                <span className="ops-visually-hidden">{t("table.saved.name")}</span>
                <input type="text" value={savedName} maxLength={60} placeholder={t("table.saved.name")} autoFocus onChange={(e) => setSavedName(e.currentTarget.value)} />
              </label>
              <Button type="submit" variant="primary" size="md" disabled={!savedName.trim()}>
                {t("table.saved.save")}
              </Button>
              <Button variant="tertiary" size="md" onClick={() => setNaming(false)}>
                {t("table.bulk.no")}
              </Button>
            </form>
          ) : (
            <Button variant="secondary" size="md" onClick={() => setNaming(true)}>
              {t("table.saved.save")}
            </Button>
          )}
        </div>
        <div className="dt-tools">
          <Button
            variant="secondary"
            size="md"
            aria-pressed={stored.density === "compact"}
            title={t("table.density")}
            onClick={() => remember({ density: (stored.density === "compact" ? "comfortable" : "compact") as Density })}
          >
            {t("table.density")}: {t(stored.density === "compact" ? "table.density.compact" : "table.density.comfortable")}
          </Button>
          {csv ? (
            <Button variant="secondary" size="md" disabled={!shown.length} onClick={downloadCsv}>
              {t("table.csv")}
            </Button>
          ) : null}
          {toolbar}
        </div>
      </div>

      {filterable.length && filtersOpen ? (
        <div className="dt-filters" id={`${uid}-filters`} role="group" aria-label={t("table.filters")}>
          {filterable.map((c) => (
            <label key={c.id}>
              <span className="dt-label">{c.header}</span>
              {c.filter === "select" ? (
                <select value={view.filters[c.id] ?? ""} onChange={(e) => setFilter(c.id, e.currentTarget.value)}>
                  <option value="">{t("table.filter.any")}</option>
                  {(c.options ?? distinctValues(rows, c).map((v) => ({ value: v, label: v }))).map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              ) : (
                <input type="text" value={view.filters[c.id] ?? ""} autoComplete="off" spellCheck={false} onChange={(e) => setFilter(c.id, e.currentTarget.value)} />
              )}
            </label>
          ))}
          <Button variant="tertiary" size="md" disabled={!activeFilters} onClick={() => changeView({ ...view, filters: {} })}>
            {t("table.filter.clear")}
          </Button>
        </div>
      ) : null}

      {bulk?.length && selected.size ? (
        <div className="dt-bulk" role="group" aria-label={t("table.bulk")}>
          <span className="dt-bulk__count">{t("table.selected", { n: selected.size })}</span>
          {confirming ? (
            <>
              <span className="dt-bulk__ask">{t("table.bulk.confirm", { action: bulk!.find((b) => b.id === confirming)?.label ?? "", n: chosen.length })}</span>
              <Button variant="danger" size="md" onClick={() => void runBulk(bulk!.find((b) => b.id === confirming)!)}>
                {t("table.bulk.yes")}
              </Button>
              <Button variant="tertiary" size="md" onClick={() => setConfirming(null)}>
                {t("table.bulk.no")}
              </Button>
            </>
          ) : (
            bulk!.map((b) => (
              <Button
                key={b.id}
                variant={b.variant ?? "secondary"}
                size="md"
                loading={running === b.id}
                disabled={running !== null || (b.enabled ? !b.enabled(chosen) : false)}
                onClick={() => (b.confirm ? setConfirming(b.id) : void runBulk(b))}
              >
                {b.label}
              </Button>
            ))
          )}
          <Button variant="tertiary" size="md" disabled={running !== null} onClick={() => setSelected(new Set())}>
            {t("table.selection.clear")}
          </Button>
        </div>
      ) : null}

      {message ? (
        <p className="dt-message" role="status">
          {message}
        </p>
      ) : null}

      <div className="dt-scroll" ref={scroller} role="region" aria-label={t("table.region", { title })} tabIndex={0} onScroll={onScroll} data-virtual={virtual || undefined}>
        <table className="ops-table dt-table" aria-label={title} aria-rowcount={virtual ? pageRows.length + 1 : undefined}>
          <thead>
            <tr>
              {selectable ? (
                <th scope="col" className="dt-sel">
                  <label className="dt-check">
                    <input
                      ref={headerBox}
                      type="checkbox"
                      aria-label={t("table.selectAll", { n: shown.length })}
                      checked={allShownSelected}
                      disabled={!shown.length}
                      onChange={() => setSelected(allShownSelected ? new Set() : new Set([...selected, ...shownKeys]))}
                    />
                  </label>
                </th>
              ) : null}
              {columns.map((c, i) => {
                const dir = sortOf(c);
                const sortable = (c.sortable ?? true) && !!(c.sortValue ?? c.value);
                return (
                  <th
                    key={c.id}
                    scope="col"
                    className={[i === 0 ? "dt-first" : null, c.align === "end" ? "num" : null].filter(Boolean).join(" ") || undefined}
                    style={c.minWidth ? { minWidth: c.minWidth } : undefined}
                    aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : undefined}
                  >
                    {sortable ? (
                      <button type="button" className="dt-sort" data-dir={dir ?? undefined} title={t("table.sort", { column: c.header })} onClick={() => changeView({ ...view, sort: nextSort(view.sort, c.id) })}>
                        {c.header}
                      </button>
                    ) : (
                      c.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody ref={tbody}>
            {win.before > 0 ? (
              <tr className="dt-spacer" aria-hidden="true">
                <td colSpan={colCount} style={{ height: win.before }} />
              </tr>
            ) : null}
            {drawnRows.map((row, i) => {
              const key = rowKey(row);
              const extra = rowClassName?.(row);
              return (
                <tr
                  key={key}
                  data-row=""
                  data-key={key}
                  aria-rowindex={virtual ? win.start + i + 2 : undefined}
                  className={[opens ? "dt-opens" : null, extra].filter(Boolean).join(" ") || undefined}
                  onClick={(e) => onRowClick(e, row)}
                >
                  {selectable ? (
                    <td className="dt-sel">
                      {/* The label around the box is the target: the whole 40 px cell. */}
                      <label className="dt-check">
                        <input type="checkbox" aria-label={t("table.select", { label: openLabel?.(row) ?? key })} checked={selected.has(key)} onChange={() => toggle(key)} />
                      </label>
                    </td>
                  ) : null}
                  {columns.map((c, ci) => {
                    const content = c.cell ? c.cell(row) : (c.value?.(row) ?? "");
                    const sub = c.sub?.(row);
                    const second = sub === null || sub === undefined || sub === "" ? null : <span className="ops-sub dt-block">{sub}</span>;
                    const cls = [ci === 0 ? "dt-first" : null, c.align === "end" ? "num" : null, c.nowrap ? "dt-nowrap" : null].filter(Boolean).join(" ") || undefined;
                    if (ci === 0) {
                      return (
                        <th key={c.id} scope="row" className={cls}>
                          {opens ? (
                            <button type="button" className="dt-open" aria-haspopup={drawer ? "dialog" : undefined} onClick={() => openRow(row)}>
                              {/* The name says what the press does and keeps the visible text whole (WCAG 2.5.3). */}
                              <span className="ops-visually-hidden">{t("table.openPrefix")}</span> {content}
                            </button>
                          ) : (
                            content
                          )}
                          {second}
                        </th>
                      );
                    }
                    return (
                      <td key={c.id} className={cls}>
                        {content}
                        {second}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
            {win.after > 0 ? (
              <tr className="dt-spacer" aria-hidden="true">
                <td colSpan={colCount} style={{ height: win.after }} />
              </tr>
            ) : null}
            {!shown.length ? (
              <tr>
                <td colSpan={colCount} className="dt-empty">
                  {t("table.count.none")}
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>

      <div className="dt-foot">
        <p className="dt-count">
          {total ? t("table.count", { total, noun: translateOr(lang, `table.noun.${noun}`, noun), from, to }) : t("table.count.none")}
          {filtered ? ` ${t("table.count.of", { all: rows.length })}` : ""}
        </p>
        {server ? (
          <ServerPager server={server} />
        ) : (
          <nav className="dt-pager" aria-label={t("table.pages")}>
            <label className="dt-pagesize">
              <span className="dt-label">{t("table.pageSize")}</span>
              <select
                value={String(stored.pageSize)}
                onChange={(e) => {
                  remember({ pageSize: Number(e.currentTarget.value) as PageSize });
                  setPage(1);
                }}
              >
                {PAGE_SIZES.map((n) => (
                  <option key={n} value={n}>
                    {n === 0 ? t("table.pageSize.all") : n}
                  </option>
                ))}
              </select>
            </label>
            {slice.pages > 1 ? (
              <>
                <Button variant="secondary" size="md" disabled={slice.page <= 1} onClick={() => setPage(slice.page - 1)}>
                  {t("table.prev")}
                </Button>
                <span className="dt-pageof">{t("table.page", { page: slice.page, pages: slice.pages })}</span>
                <Button variant="secondary" size="md" disabled={slice.page >= slice.pages} onClick={() => setPage(slice.page + 1)}>
                  {t("table.next")}
                </Button>
              </>
            ) : null}
          </nav>
        )}
      </div>

      {drawer ? (
        <Drawer open={openRowData !== undefined} onClose={() => setOpenKey(null)} closeLabel={t("table.close")} title={openRowData ? drawer.title(openRowData) : ""} description={openRowData && drawer.description ? drawer.description(openRowData) : undefined} className="dt-drawer">
          {openRowData ? drawer.body(openRowData) : null}
        </Drawer>
      ) : null}
    </div>
  );
}

function ServerPager({ server }: { server: ServerPaging }) {
  const { t } = useI18n();
  const link = (href: string, label: string) => (
    <a className="ops-btn ops-btn--secondary ops-btn--md" href={href}>
      {label}
    </a>
  );
  const { more } = server;
  return (
    <nav className="dt-pager" aria-label={t("table.pages")}>
      {server.prev ? link(server.prev, t("table.prev")) : null}
      {server.next ? link(server.next, t("table.next")) : null}
      {typeof more === "string" ? link(more, t("table.more")) : null}
      {typeof more === "function" ? (
        <Button variant="secondary" size="md" onClick={more}>
          {t("table.more")}
        </Button>
      ) : null}
    </nav>
  );
}

/** The fields of one row in a drawer: label and value pairs; empty values are left out. */
export function DetailList({ items }: { items: ReadonlyArray<readonly [ReactNode, ReactNode]> }) {
  return (
    <dl className="dt-kv">
      {items
        .filter(([, v]) => v !== null && v !== undefined && v !== "")
        .map(([k, v], i) => (
          <div key={i} className="dt-kv__row">
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
    </dl>
  );
}
