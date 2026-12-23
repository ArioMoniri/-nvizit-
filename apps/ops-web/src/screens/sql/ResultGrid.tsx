"use client";
/**
 * The result grid of the SQL explorer: sortable columns, resizable widths, one active cell moved with the
 * arrow keys (Home/End, Ctrl+Home/End, PageUp/PageDown), Ctrl+C (⌘+C) or Enter copies it. A WAI-ARIA grid
 * with one tab stop: Tab enters at the active cell and leaves the grid. The header buttons sort
 * (ascending, descending, the order the database gave); the handle beside each header resizes the column
 * with the pointer or the arrow keys.
 */
import { useCallback, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { cellText, nextSort, sortRows, type Cell, type Sort } from "@/lib/sqlExplorer";
import { useI18n } from "@/onprem/i18n";

type Props = {
  columns: ReadonlyArray<{ name: string; type: string }>;
  rows: ReadonlyArray<Cell[]>;
  label: string;
  onCopied: (what: string) => void;
};

const MIN_W = 64;
const MAX_W = 640;
const START_W = 160;
const PAGE = 10;

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export function ResultGrid({ columns, rows, label, onCopied }: Props) {
  const { t } = useI18n();
  const [sort, setSort] = useState<Sort>(null);
  const [widths, setWidths] = useState<number[]>(() => columns.map(() => START_W));
  const [active, setActive] = useState<{ r: number; c: number }>({ r: 0, c: 0 });
  const grid = useRef<HTMLTableElement>(null);
  const shown = useMemo(() => sortRows(rows, sort), [rows, sort]);

  const width = (c: number) => widths[c] ?? START_W;
  const resize = (c: number, w: number) => setWidths((ws) => columns.map((_, i) => (i === c ? Math.max(MIN_W, Math.min(MAX_W, Math.round(w))) : (ws[i] ?? START_W))));

  const focusCell = useCallback((r: number, c: number) => {
    setActive({ r, c });
    // After React has moved the tab stop.
    window.requestAnimationFrame(() => grid.current?.querySelector<HTMLElement>(`[data-cell="${r}:${c}"]`)?.focus());
  }, []);

  const copyCell = async (r: number, c: number) => {
    const row = shown[r - 1];
    const text = r === 0 ? (columns[c]?.name ?? "") : cellText(row?.[c] ?? null);
    if (await copyText(text)) onCopied(t("sql.copied.cell"));
  };

  const onKey = (e: KeyboardEvent<HTMLElement>, r: number, c: number) => {
    const last = shown.length;
    const lastCol = columns.length - 1;
    const move: Record<string, [number, number]> = {
      ArrowDown: [Math.min(last, r + 1), c],
      ArrowUp: [Math.max(0, r - 1), c],
      ArrowRight: [r, Math.min(lastCol, c + 1)],
      ArrowLeft: [r, Math.max(0, c - 1)],
      PageDown: [Math.min(last, r + PAGE), c],
      PageUp: [Math.max(0, r - PAGE), c],
      Home: e.ctrlKey || e.metaKey ? [0, 0] : [r, 0],
      End: e.ctrlKey || e.metaKey ? [last, lastCol] : [r, lastCol],
    };
    const to = move[e.key];
    if (to) {
      e.preventDefault();
      focusCell(to[0], to[1]);
      return;
    }
    if ((e.key === "c" || e.key === "C") && (e.ctrlKey || e.metaKey) && !window.getSelection()?.toString()) {
      e.preventDefault();
      void copyCell(r, c);
    } else if (e.key === "Enter" && r > 0) {
      e.preventDefault();
      void copyCell(r, c);
    }
  };

  const drag = useRef<{ c: number; x: number; w: number } | null>(null);
  const onPointerDown = (e: PointerEvent<HTMLSpanElement>, c: number) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { c, x: e.clientX, w: width(c) };
  };
  const onPointerMove = (e: PointerEvent<HTMLSpanElement>) => {
    if (drag.current) resize(drag.current.c, drag.current.w + e.clientX - drag.current.x);
  };
  const onPointerUp = () => {
    drag.current = null;
  };
  const onHandleKey = (e: KeyboardEvent<HTMLSpanElement>, c: number) => {
    const step = e.shiftKey ? 40 : 10;
    if (e.key === "ArrowRight") resize(c, width(c) + step);
    else if (e.key === "ArrowLeft") resize(c, width(c) - step);
    else return;
    e.preventDefault();
  };

  const sortLabel = (c: number) => (sort?.column !== c ? "none" : sort.direction === "asc" ? "ascending" : "descending");
  const tabStop = (r: number, c: number) => (active.r === r && active.c === c ? 0 : -1);

  return (
    <div className="sqlx-grid-wrap">
      <table ref={grid} className="sqlx-grid" role="grid" aria-label={label} aria-rowcount={shown.length + 1} aria-colcount={columns.length}>
        <colgroup>
          {columns.map((col, c) => (
            <col key={`${col.name}-${c}`} style={{ width: width(c) }} />
          ))}
        </colgroup>
        <thead>
          <tr role="row" aria-rowindex={1}>
            {columns.map((col, c) => (
              <th key={`${col.name}-${c}`} role="columnheader" scope="col" aria-colindex={c + 1} aria-sort={sortLabel(c)}>
                <span className="sqlx-grid__head">
                  <button
                    type="button"
                    className="sqlx-grid__sort"
                    data-cell={`0:${c}`}
                    tabIndex={tabStop(0, c)}
                    onFocus={() => setActive({ r: 0, c })}
                    onKeyDown={(e) => onKey(e, 0, c)}
                    onClick={() => setSort((s) => nextSort(s, c))}
                    title={t("sql.grid.sortHint")}
                  >
                    <span className="sqlx-grid__name">{col.name}</span>
                    <span className="sqlx-grid__type">{col.type}</span>
                    <span className="sqlx-grid__arrow" aria-hidden="true">
                      {sort?.column === c ? (sort.direction === "asc" ? "▲" : "▼") : ""}
                    </span>
                  </button>
                  <span
                    role="separator"
                    aria-orientation="vertical"
                    aria-label={t("sql.grid.resize", { column: col.name })}
                    aria-valuemin={MIN_W}
                    aria-valuemax={MAX_W}
                    aria-valuenow={width(c)}
                    tabIndex={0}
                    className="sqlx-grid__resize"
                    onPointerDown={(e) => onPointerDown(e, c)}
                    onPointerMove={onPointerMove}
                    onPointerUp={onPointerUp}
                    onKeyDown={(e) => onHandleKey(e, c)}
                  />
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shown.map((row, i) => (
            <tr key={i} role="row" aria-rowindex={i + 2}>
              {columns.map((col, c) => {
                const v = row[c] ?? null;
                return (
                  <td
                    key={`${col.name}-${c}`}
                    role="gridcell"
                    aria-colindex={c + 1}
                    data-cell={`${i + 1}:${c}`}
                    tabIndex={tabStop(i + 1, c)}
                    className={v === null ? "sqlx-grid__null" : typeof v === "number" ? "sqlx-grid__num" : undefined}
                    onFocus={() => setActive({ r: i + 1, c })}
                    onKeyDown={(e) => onKey(e, i + 1, c)}
                    onDoubleClick={() => void copyCell(i + 1, c)}
                  >
                    {v === null ? "NULL" : cellText(v)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
