"use client";
/**
 * The admin panel's global search (owner request 13): a button in the top bar, `/` or Ctrl/Cmd+K, and a
 * dialog that searches the panel's own pages, actions, settings and endpoints at once (clientIndex) and
 * the API's sources (`POST /admin/v1/search`: questions, ICD codes, forms, prompts, accounts, media jobs,
 * line reports, the audit log, traces and pre-visit rows by their keys). Results come in groups with
 * counts; the arrow keys move through them, Enter opens one (or runs a safe action), Esc closes.
 *
 * - The query and the filters are in the page address (`?ara=…&ara_tur=…`), so a reload or a shared link
 *   opens the same search; a result's own link (`/ayarlar/?hl=setting:tts.wire`) opens its page with the
 *   row marked, and that mark survives a reload too ({@link useSearchHighlight}).
 * - What may be a T.C. number is never sent, never put in the address and never kept: the dialog says
 *   why. Names find no pre-visit row: the API searches rows by id, appointment number, day and filters only.
 * - The API decides what each role sees; the dialog also offers only the types and filters the role has.
 */
import { useCallback, useEffect, useId, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { adminRequest, isAdminApiError } from "@/lib/adminApi";
import { useI18n } from "@/onprem/i18n";
import { anchorSelector, searchClient, type SearchResult } from "./clientIndex";
import { mayHoldTc, words } from "./fold";
import { GROUP_ORDER, SEARCH_SOURCES, SOURCE_BY_ID, canSee, type SourceId } from "./searchSources";
import { groupName, searchText, type SearchTextKey } from "./texts";
import "./search.css";

export type Filters = { type: string; department: string; from: string; to: string; severity: string; completion: string };
export const NO_FILTERS: Filters = { type: "", department: "", from: "", to: "", severity: "", completion: "" };

/** The page-address names of the query and the filters. */
export const URL_KEYS: Record<"q" | keyof Filters, string> = {
  q: "ara",
  type: "ara_tur",
  department: "ara_bolum",
  from: "ara_bas",
  to: "ara_son",
  severity: "ara_kirmizi",
  completion: "ara_tamam",
};

type ServerGroup = { source: SourceId; count: number; more: boolean; results: SearchResult[] };
type ServerAnswer = { groups: ServerGroup[]; total: number; refused: string | null; audited: boolean; took_ms: number };
type Facets = { sources: SourceId[]; patient_sources: SourceId[]; departments: Array<{ code: string; name: string }> };
type Group = { source: SourceId; count: number; more: boolean; results: SearchResult[] };
type Server = { status: "idle" } | { status: "loading" } | { status: "error" } | { status: "ready"; answer: ServerAnswer };

const DEBOUNCE_MS = 150;
const CLIENT_LIMIT = 5;

/** The query and filters a page address names (`?ara=…`), or null when it names no search. */
export function readSearchAddress(search: string): { q: string; filters: Filters } | null {
  const p = new URLSearchParams(search);
  if (!Object.values(URL_KEYS).some((k) => p.has(k))) return null;
  const q = p.get(URL_KEYS.q) ?? "";
  const filters = { ...NO_FILTERS };
  for (const key of Object.keys(NO_FILTERS) as Array<keyof Filters>) filters[key] = p.get(URL_KEYS[key]) ?? "";
  return { q: mayHoldTc(q) ? "" : q, filters };
}

/** The page address with this search in it (or without any, when closed); other parameters are kept. */
export function writeSearchAddress(href: string, state: { q: string; filters: Filters } | null): string {
  const url = new URL(href);
  for (const key of Object.values(URL_KEYS)) url.searchParams.delete(key);
  if (state) {
    url.searchParams.set(URL_KEYS.q, mayHoldTc(state.q) ? "" : state.q);
    for (const key of Object.keys(NO_FILTERS) as Array<keyof Filters>) if (state.filters[key]) url.searchParams.set(URL_KEYS[key], state.filters[key]);
  }
  return url.pathname + url.search + url.hash;
}

/** Marks the row a result's link names (`?hl=…`) once the page has drawn it, and moves to it. */
export function useSearchHighlight() {
  useEffect(() => {
    const anchor = new URLSearchParams(window.location.search).get("hl");
    if (!anchor) return;
    const selector = anchorSelector(anchor);
    const mark = () => {
      const el = document.querySelector<HTMLElement>(selector);
      if (!el) return false;
      el.classList.add("gs-hit");
      el.setAttribute("data-search-hit", "true");
      if (!el.hasAttribute("tabindex")) el.setAttribute("tabindex", "-1");
      el.scrollIntoView?.({ block: "center" });
      el.focus({ preventScroll: true });
      return true;
    };
    if (mark()) return;
    const observer = new MutationObserver(() => {
      if (mark()) observer.disconnect();
    });
    observer.observe(document.body, { childList: true, subtree: true });
    const stop = window.setTimeout(() => observer.disconnect(), 15_000);
    return () => {
      observer.disconnect();
      window.clearTimeout(stop);
    };
  }, []);
}

function editable(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  return el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName);
}

type Props = {
  roles: ReadonlyArray<string>;
  navigate?: (href: string) => void;
  /** Where the page address is kept (tests pass their own). */
  history?: Pick<History, "replaceState">;
};

export function GlobalSearch({ roles, navigate = (href) => window.location.assign(href), history }: Props) {
  const { lang, setLang } = useI18n();
  const tx = useCallback((key: SearchTextKey, vars?: Record<string, string | number>) => searchText(lang, key, vars), [lang]);
  const ids = useId();
  // What the address names (a reload, a shared link) opens again. The panel's shell is drawn in the
  // browser only, so the address is there on the first render.
  const [named] = useState(() => (typeof window === "undefined" ? null : readSearchAddress(window.location.search)));
  const [open, setOpen] = useState(named !== null);
  const [query, setQueryState] = useState(named?.q ?? "");
  const [filters, setFilters] = useState<Filters>(named?.filters ?? NO_FILTERS);
  const [server, setServer] = useState<Server & { key: string }>({ status: "idle", key: "" });
  const [facets, setFacets] = useState<Facets | null>(null);
  const [active, setActive] = useState(0);
  const [note, setNote] = useState<string | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const dialog = useRef<HTMLDivElement>(null);
  useSearchHighlight();

  const visible = useMemo(() => SEARCH_SOURCES.filter((s) => canSee(roles, s)), [roles]);
  const patient = useMemo(() => visible.filter((s) => s.patient_data).map((s) => s.id), [visible]);
  const types = useMemo(() => (filters.type ? (filters.type.split(",") as SourceId[]) : []), [filters.type]);
  const refused = mayHoldTc(query);

  // `/` (outside a field) and Ctrl/Cmd+K open the search from anywhere in the panel.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const k = e.key.toLowerCase();
      if ((k === "k" && (e.ctrlKey || e.metaKey) && !e.altKey) || (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !editable(e.target))) {
        e.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!open) return;
    input.current?.focus();
    if (facets) return;
    const ctrl = new AbortController();
    adminRequest<Facets>("GET", "/search/facets", { signal: ctrl.signal })
      .then(setFacets)
      .catch(() => undefined); // the search works without the department list
    return () => ctrl.abort();
  }, [open, facets]);

  // The address follows the search, so a reload opens it again.
  const keep = history ?? (typeof window !== "undefined" ? window.history : undefined);
  useEffect(() => {
    if (!keep) return;
    const next = writeSearchAddress(window.location.href, open ? { q: query, filters } : null);
    if (next !== window.location.pathname + window.location.search + window.location.hash) keep.replaceState(window.history.state, "", next);
  }, [open, query, filters, keep]);

  // The API's sources, a moment after the last key; an answer counts only for the query it was asked for.
  const listing = words(query).length === 0 && (types.some((t) => patient.includes(t)) || Boolean(filters.severity || filters.completion));
  const wanted = open && !refused && (words(query).length > 0 || listing);
  const key = JSON.stringify([query, filters]);
  useEffect(() => {
    if (!wanted) return;
    const ctrl = new AbortController();
    const id = window.setTimeout(() => {
      const body = { q: query, type: filters.type || null, department: filters.department || null, from: filters.from || null, to: filters.to || null, severity: filters.severity || null, completion: filters.completion || null };
      adminRequest<ServerAnswer>("POST", "/search", { body, signal: ctrl.signal })
        .then((answer) => setServer({ status: "ready", answer, key }))
        .catch((e: unknown) => {
          if ((e as { name?: string }).name === "AbortError" || (isAdminApiError(e) && e.status === 401)) return;
          setServer({ status: "error", key });
        });
    }, DEBOUNCE_MS);
    return () => {
      ctrl.abort();
      window.clearTimeout(id);
    };
    // `key` names the query and the filters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted, key]);
  const answer = useMemo<Server>(() => (!wanted ? { status: "idle" } : server.key === key ? server : { status: "loading" }), [wanted, server, key]);

  const groups = useMemo<Group[]>(() => {
    const out = new Map<SourceId, Group>();
    if (!refused && !filters.department && !filters.from && !filters.to && !filters.severity && !filters.completion) {
      const limit = types.length === 1 ? 25 : CLIENT_LIMIT;
      for (const [source, results] of searchClient(query, roles, lang, types)) {
        out.set(source, { source, count: results.length, more: false, results: results.slice(0, limit) });
      }
    }
    if (answer.status === "ready") for (const g of answer.answer.groups) if (SOURCE_BY_ID.has(g.source)) out.set(g.source, g);
    return GROUP_ORDER.filter((s) => out.has(s)).map((s) => out.get(s)!);
  }, [query, roles, lang, types, filters, answer, refused]);

  const flat = useMemo(() => groups.flatMap((g) => g.results), [groups]);
  /** Where each group's first result is in {@link flat}. */
  const starts = useMemo(() => groups.reduce<number[]>((acc, g, i) => [...acc, i === 0 ? 0 : acc[i - 1]! + groups[i - 1]!.results.length], []), [groups]);
  const current = flat[Math.min(active, flat.length - 1)];
  const optionId = (n: number) => `${ids}-o${n}`;

  const close = useCallback(() => {
    setOpen(false);
    setNote(null);
    window.setTimeout(() => trigger.current?.focus(), 0);
  }, []);

  const activate = async (r: SearchResult | undefined) => {
    if (!r) return;
    if (r.action?.kind === "lang") {
      setLang(r.action.lang);
      return;
    }
    if (r.action?.kind === "probe") {
      setNote(tx("searching"));
      try {
        const res = await adminRequest<{ ok: boolean; latency_ms: number | null }>("POST", `/probe/${r.action.target}`);
        setNote(tx("ran", { label: r.title, result: `${res.ok ? tx("ok") : tx("notOk")}${res.latency_ms !== null ? ` · ${res.latency_ms} ms` : ""}` }));
      } catch (e) {
        setNote(tx("ran", { label: r.title, result: isAdminApiError(e) ? (e.serverMessage ?? e.code) : tx("failed") }));
      }
      return;
    }
    if (!r.href) {
      setNote(tx("noLink"));
      return;
    }
    setOpen(false);
    // The address loses the search first, so "back" returns to the page and not to the open dialog.
    keep?.replaceState(window.history.state, "", writeSearchAddress(window.location.href, null));
    navigate(r.href);
  };

  const onKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
      return;
    }
    if (e.key === "Tab" && dialog.current) {
      const focusable = Array.from(dialog.current.querySelectorAll<HTMLElement>("input, select, button, [href]")).filter((el) => !el.hasAttribute("disabled"));
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last?.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first?.focus();
      }
      return;
    }
    if (e.target !== input.current || flat.length === 0) return;
    const moves: Record<string, number> = { ArrowDown: active + 1, ArrowUp: active - 1, Home: 0, End: flat.length - 1, PageDown: active + 5, PageUp: active - 5 };
    if (e.key in moves) {
      e.preventDefault();
      const next = Math.max(0, Math.min(flat.length - 1, moves[e.key]!));
      setActive(next);
      document.getElementById(optionId(next))?.scrollIntoView?.({ block: "nearest" });
    } else if (e.key === "Enter") {
      e.preventDefault();
      void activate(current);
    }
  };

  const setQuery = (value: string) => {
    setQueryState(value);
    setActive(0);
  };
  const setFilter = (name: keyof Filters, value: string) => {
    setFilters((f) => ({ ...f, [name]: value }));
    setActive(0);
  };
  const typeChoices = visible.map((s) => s.id);
  const hasPatient = patient.length > 0;
  const status = (() => {
    if (refused) return tx("tcRefused");
    if (answer.status === "loading") return tx("searching");
    if (answer.status === "error") return tx("failed");
    if (!words(query).length && !groups.length) return tx("keys");
    const n = groups.reduce((sum, g) => sum + g.count, 0);
    const more = groups.some((g) => g.more);
    const took = answer.status === "ready" ? ` · ${tx("took", { ms: Math.round(answer.answer.took_ms) })}` : "";
    return n ? `${tx(more ? "countMore" : "count", { n })}${took}` : tx("none");
  })();

  return (
    <>
      <button ref={trigger} type="button" className="gs-trigger" aria-haspopup="dialog" aria-keyshortcuts="/ Control+K Meta+K" onClick={() => setOpen(true)}>
        <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <circle cx="11" cy="11" r="7" />
          <path d="m20 20-3.5-3.5" />
        </svg>
        <span className="gs-trigger__label">{tx("open")}</span>
        <kbd className="gs-kbd" aria-hidden="true">
          ⌘K
        </kbd>
      </button>
      {open ? (
        <div className="gs-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
          <div ref={dialog} className="gs-dialog glass-thick" role="dialog" aria-modal="true" aria-labelledby={`${ids}-t`} onKeyDown={onKeyDown}>
            <div className="gs-head">
              <h2 className="gs-title" id={`${ids}-t`}>
                {tx("title")}
              </h2>
              <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" onClick={close}>
                {tx("close")}
              </button>
            </div>
            <label className="gs-field" htmlFor={`${ids}-q`}>
              <span className="gs-sr">{tx("label")}</span>
              <input
                ref={input}
                id={`${ids}-q`}
                className="gs-input"
                type="search"
                role="combobox"
                aria-expanded={flat.length > 0}
                aria-controls={`${ids}-l`}
                aria-autocomplete="list"
                aria-activedescendant={flat.length ? optionId(Math.min(active, flat.length - 1)) : undefined}
                aria-describedby={`${ids}-s`}
                autoComplete="off"
                spellCheck={false}
                placeholder={tx("placeholder")}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <fieldset className="gs-filters">
              <legend className="gs-sr">{tx("filters")}</legend>
              <label>
                <span>{tx("type")}</span>
                <select value={filters.type} onChange={(e) => setFilter("type", e.target.value)}>
                  <option value="">{tx("any")}</option>
                  {typeChoices.map((id) => (
                    <option key={id} value={id}>
                      {groupName(lang, id)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>{tx("department")}</span>
                <select value={filters.department} onChange={(e) => setFilter("department", e.target.value)}>
                  <option value="">{tx("any")}</option>
                  {(facets?.departments ?? []).map((d) => (
                    <option key={d.code} value={d.code}>
                      {d.name}
                    </option>
                  ))}
                  {filters.department && !facets?.departments.some((d) => d.code === filters.department) ? <option value={filters.department}>{filters.department}</option> : null}
                </select>
              </label>
              <label>
                <span>{tx("from")}</span>
                <input type="date" value={filters.from} onChange={(e) => setFilter("from", e.target.value)} />
              </label>
              <label>
                <span>{tx("to")}</span>
                <input type="date" value={filters.to} onChange={(e) => setFilter("to", e.target.value)} />
              </label>
              {hasPatient ? (
                <>
                  <label>
                    <span>{tx("severity")}</span>
                    <select value={filters.severity} onChange={(e) => setFilter("severity", e.target.value)}>
                      <option value="">{tx("any")}</option>
                      <option value="red">{tx("severityRed")}</option>
                      <option value="non_red">{tx("severityNonRed")}</option>
                    </select>
                  </label>
                  {patient.includes("record") ? (
                    <label>
                      <span>{tx("completion")}</span>
                      <select value={filters.completion} onChange={(e) => setFilter("completion", e.target.value)}>
                        <option value="">{tx("any")}</option>
                        <option value="complete">{tx("complete")}</option>
                        <option value="incomplete">{tx("incomplete")}</option>
                      </select>
                    </label>
                  ) : null}
                </>
              ) : null}
            </fieldset>
            <p className={refused ? "gs-status gs-status--refused" : "gs-status"} id={`${ids}-s`} role="status" aria-live="polite">
              {status}
            </p>
            {note ? (
              <p className="gs-note" role="status">
                {note}
              </p>
            ) : null}
            {hasPatient ? <p className="gs-hint">{answer.status === "ready" && answer.answer.audited ? tx("audited") : tx("patientNote")}</p> : null}
            <div className="gs-results" id={`${ids}-l`} role="listbox" aria-label={tx("results")}>
              {groups.map((g, gi) => (
                <div key={g.source} className="gs-group" role="group" aria-labelledby={`${ids}-g-${g.source}`}>
                  <div className="gs-group__head" id={`${ids}-g-${g.source}`} role="presentation">
                    <span>{groupName(lang, g.source)}</span>
                    <span className="gs-count">{g.more ? `${g.count}+` : g.count}</span>
                  </div>
                  {g.results.map((r, ri) => {
                    const index = starts[gi]! + ri;
                    const on = index === Math.min(active, flat.length - 1);
                    return (
                      <div
                        key={`${r.source}:${r.ref}`}
                        id={optionId(index)}
                        role="option"
                        aria-selected={on}
                        className={on ? "gs-option is-active" : "gs-option"}
                        data-source={r.source}
                        onMouseMove={() => setActive(index)}
                        onClick={() => void activate(r)}
                      >
                        <span className="gs-option__title">{r.title}</span>
                        <span className="gs-option__detail">
                          {r.detail}
                          {r.clinical_severity ? <span className={r.clinical_severity === "red" ? "gs-badge gs-badge--red" : "gs-badge"}>{tx(`sev.${r.clinical_severity}`)}</span> : null}
                          {r.completion === "complete" || r.completion === "incomplete" ? <span className="gs-badge">{tx(`comp.${r.completion}`)}</span> : null}
                        </span>
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
