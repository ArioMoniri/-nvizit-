"use client";
import { useId, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { Icon } from "@onvizit/ui";
import type { Lang } from "@/i18n";
import { departmentName } from "@/lib/localize";
import type { Department } from "@/lib/schemas";
import { fold } from "@/lib/voiceMatch";

/** The picker's words, from the screen's dictionary (patient chat: session language; staff: Turkish). */
export interface PickerCopy {
  /** Accessible name of the list. */
  list: string;
  /** Visible label of the search field. */
  search: string;
  /** Shown when nothing matches. */
  none: string;
  /** "Aramayı temizle". */
  clear: string;
  /** Number of matches, announced while searching. */
  count: (n: number) => string;
  /** Tag on the booked department ("Randevunuz"). */
  suggested?: string;
}

const LOCALE: Record<Lang, string> = { tr: "tr-TR", en: "en-GB", ar: "ar", ru: "ru-RU" };

/**
 * Departments alphabetised by the name shown (the session language's collation, so Ç follows C and Ö
 * follows O in Turkish), filtered by every word of `query` with diacritics folded on both sides
 * ("cocuk" finds "Çocuk", "ic" finds "İç"). The Turkish name also matches in other languages.
 */
export function matchDepartments(list: readonly Department[], query: string, lang: Lang): Department[] {
  const collator = new Intl.Collator(LOCALE[lang], { sensitivity: "base", numeric: true });
  const words = fold(query, lang).split(" ").filter(Boolean);
  const hits = list.filter((d) => {
    const hay = `${fold(departmentName(d, lang), lang)} ${fold(d.name_tr, "tr")}`;
    return words.every((w) => hay.includes(w));
  });
  return hits.sort((a, b) => collator.compare(departmentName(a, lang), departmentName(b, lang)));
}

/** Options per row as laid out (1 without layout, e.g. jsdom). */
function columns(opts: HTMLElement[]): number {
  const first = opts[0]?.getBoundingClientRect();
  if (!first || first.height === 0) return 1;
  return Math.max(1, opts.filter((o) => Math.abs(o.getBoundingClientRect().top - first.top) < 2).length);
}

/**
 * One calm, searchable list of large options for choosing a department (patient chat and the staff
 * screen). A labelled search field, then a listbox in a grid: one tab stop, arrows move (left/right
 * follow the visual order, so they flip right-to-left; up/down move a row), Home/End, Enter or Space
 * chooses; ↓ from the search enters the list and Enter there picks the first match. The chosen option
 * shows a check and `aria-selected`. Motion only from the design tokens (zeroed for reduced motion).
 */
export function DepartmentPicker({
  departments,
  lang,
  value,
  onPick,
  copy,
  suggested,
  labelledBy,
  disabled,
  className,
}: {
  departments: readonly Department[];
  lang: Lang;
  /** The chosen department's code, if any. */
  value: string | null;
  onPick: (d: Department) => void;
  copy: PickerCopy;
  /** The booked department: tagged, never moved out of alphabetical order. */
  suggested?: string | null;
  /** Id of a visible label for the list (else `copy.list` names it). */
  labelledBy?: string;
  disabled?: boolean;
  className?: string;
}) {
  const uid = useId();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState<string | null>(null);
  const search = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const shown = useMemo(() => matchDepartments(departments, query, lang), [departments, query, lang]);
  const searching = query.trim() !== "";

  // The tab stop: the focused option, else the chosen one, else the first.
  const stop = shown.find((d) => d.code === active)?.code ?? shown.find((d) => d.code === value)?.code ?? shown[0]?.code ?? null;
  const options = () => Array.from(list.current?.querySelectorAll<HTMLElement>('[role="option"]') ?? []);
  const focusAt = (i: number) => {
    const opts = options();
    const n = Math.max(0, Math.min(opts.length - 1, i));
    const d = shown[n];
    if (!d) return;
    setActive(d.code);
    opts[n]?.focus();
  };
  const pick = (d: Department) => {
    if (disabled) return;
    setActive(d.code);
    onPick(d);
  };

  const onOptionKey = (e: KeyboardEvent<HTMLDivElement>, i: number) => {
    const rtl = getComputedStyle(e.currentTarget).direction === "rtl";
    const cols = columns(options());
    const next = rtl ? "ArrowLeft" : "ArrowRight";
    const prev = rtl ? "ArrowRight" : "ArrowLeft";
    let to: number | null = null;
    if (e.key === next) to = i + 1;
    else if (e.key === prev) to = i - 1;
    else if (e.key === "ArrowDown") to = i + cols;
    else if (e.key === "ArrowUp") {
      if (i - cols < 0) {
        e.preventDefault();
        search.current?.focus();
        return;
      }
      to = i - cols;
    } else if (e.key === "Home") to = 0;
    else if (e.key === "End") to = shown.length - 1;
    else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      const d = shown[i];
      if (d) pick(d);
      return;
    }
    if (to === null) return;
    e.preventDefault();
    focusAt(to);
  };

  const onSearchKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown" && shown.length) {
      e.preventDefault();
      focusAt(0);
    } else if (e.key === "Enter") {
      // Never submits a surrounding form: Enter here means "this one".
      e.preventDefault();
      const d = searching ? shown[0] : undefined;
      if (d) pick(d);
    } else if (e.key === "Escape" && query) {
      e.preventDefault();
      setQuery("");
    }
  };

  const searchId = `${uid}-search`;
  const listId = `${uid}-list`;
  return (
    <div className={["pw-dept", className].filter(Boolean).join(" ")}>
      <div className="pw-dept__search">
        <label className="pw-dept__label" htmlFor={searchId}>
          {copy.search}
        </label>
        <span className="pw-dept__field">
          <Icon name="search" size={24} className="pw-dept__glass" />
          <input
            ref={search}
            id={searchId}
            type="search"
            className="pw-dept__input"
            value={query}
            autoComplete="off"
            autoCorrect="off"
            spellCheck={false}
            enterKeyHint="go"
            aria-controls={listId}
            disabled={disabled}
            onChange={(e) => {
              setQuery(e.target.value);
              setActive(null);
            }}
            onKeyDown={onSearchKey}
          />
          {query && shown.length > 0 ? (
            <button
              type="button"
              className="pw-dept__clear"
              aria-label={copy.clear}
              onClick={() => {
                setQuery("");
                search.current?.focus();
              }}
            >
              <Icon name="close" size={22} />
            </button>
          ) : null}
        </span>
      </div>
      <p className="pw-sr-only" role="status">
        {searching && shown.length > 0 ? copy.count(shown.length) : ""}
      </p>
      {shown.length === 0 ? (
        <div className="pw-dept__none">
          <p>{copy.none}</p>
          <button
            type="button"
            className="pw-chip pw-chip--quiet"
            onClick={() => {
              setQuery("");
              search.current?.focus();
            }}
          >
            {copy.clear}
          </button>
        </div>
      ) : null}
      <div
        ref={list}
        id={listId}
        role="listbox"
        className="pw-dept__list"
        aria-label={labelledBy ? undefined : copy.list}
        aria-labelledby={labelledBy}
        aria-disabled={disabled || undefined}
        hidden={shown.length === 0}
      >
        {shown.map((d, i) => {
          const on = d.code === value;
          const name = departmentName(d, lang);
          return (
            <div
              key={d.code}
              id={`${uid}-${d.code}`}
              role="option"
              aria-selected={on}
              tabIndex={d.code === stop ? 0 : -1}
              className="pw-dept__opt"
              style={{ "--i": Math.min(i, 6) } as CSSProperties}
              onClick={() => pick(d)}
              onKeyDown={(e) => onOptionKey(e, i)}
              onFocus={() => setActive(d.code)}
            >
              <span className="pw-dept__name">{name}</span>
              {suggested === d.code && copy.suggested ? <span className="pw-dept__tag">{copy.suggested}</span> : null}
              <span className="pw-dept__mark" aria-hidden="true">
                {on ? <Icon name="check" size={22} /> : null}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
