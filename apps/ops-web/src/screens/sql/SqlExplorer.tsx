"use client";
/**
 * SQL gezgini (`/veritabani/`): the read-only SQL explorer of the on-prem admin panel, for
 * `platform_operator` and `auditor`. A tree of the masked views, the editor, the result grid with CSV and
 * JSON export, this account's saved queries and its query history.
 *
 * Everything runs through `/admin/v1/sql` (lib/sqlExplorer.ts): the API runs one read statement as a role
 * that sees only the masked views, stops it at the time and row limits and audits it before answering.
 * Export is made in this browser from the rows on the screen; nothing is fetched from anywhere else.
 */
import { InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui";
import { isAdminApiError } from "@/lib/adminApi";
import {
  completionSchema,
  download,
  exportName,
  selectFrom,
  sqlApi,
  storedTheme,
  storeTheme,
  toCsv,
  toJson,
  toTsv,
  type SavedQuery,
  type SqlHistoryItem,
  type SqlResult,
  type SqlSchema,
  type SqlView,
  type Theme,
} from "@/lib/sqlExplorer";
import { errorText, useI18n, type MessageKey } from "@/onprem/i18n";
import { ResultGrid } from "./ResultGrid";
import { SqlEditor, type SqlEditorHandle } from "./SqlEditor";

const START_SQL = "SELECT status, count(*) AS n\nFROM previsit_record\nGROUP BY status\nORDER BY n DESC;";

function initialTheme(): Theme {
  if (typeof window === "undefined") return "light";
  return storedTheme() ?? (window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light");
}

type Load<T> = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: T };

export function SqlExplorerScreen() {
  const { t, lang } = useI18n();
  const ids = useId();
  const editor = useRef<SqlEditorHandle>(null);
  // The page renders only once the session is known (onprem/session.tsx), never on the build machine.
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const [schema, setSchema] = useState<Load<SqlSchema>>({ status: "loading" });
  const [schemaAttempt, setSchemaAttempt] = useState(0);
  const [text, setText] = useState(START_SQL);
  const [result, setResult] = useState<SqlResult | null>(null);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [saved, setSaved] = useState<SavedQuery[]>([]);
  const [history, setHistory] = useState<SqlHistoryItem[]>([]);
  const [announce, setAnnounce] = useState("");
  const [panel, setPanel] = useState<"saved" | "history">("saved");

  useEffect(() => {
    const ctrl = new AbortController();
    sqlApi
      .schema(ctrl.signal)
      .then((data) => setSchema({ status: "ready", data }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        if (isAdminApiError(e) && e.status === 401) return;
        setSchema({ status: "error", text: errorText(t, lang, e) });
      });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [schemaAttempt]);

  const refreshLists = useCallback(() => {
    sqlApi.saved
      .list()
      .then((r) => setSaved(r.items))
      .catch(() => undefined);
    sqlApi
      .history()
      .then((r) => setHistory(r.items))
      .catch(() => undefined);
  }, []);
  useEffect(refreshLists, [refreshLists]);

  const completion = useMemo(() => completionSchema(schema.status === "ready" ? schema.data : null), [schema]);

  const run = useCallback(async () => {
    const sql = editor.current?.getDoc() ?? text;
    if (!sql.trim() || running) return;
    setRunning(true);
    setRunError(null);
    setAnnounce(t("sql.running"));
    try {
      const r = await sqlApi.query(sql);
      setResult(r);
      setAnnounce(r.status === "ok" ? t(r.truncated ? "sql.status.truncated" : "sql.status.rows", { n: r.row_count, ms: r.duration_ms, limit: r.row_limit }) : r.error?.message_tr ?? t("sql.status.failed"));
    } catch (e) {
      if (!(isAdminApiError(e) && e.status === 401)) {
        const msg = errorText(t, lang, e);
        setRunError(msg);
        setAnnounce(msg);
      }
    } finally {
      setRunning(false);
      refreshLists();
    }
  }, [text, running, t, lang, refreshLists]);

  const load = (sql: string) => {
    editor.current?.setDoc(sql);
    setText(sql);
    editor.current?.focus();
  };

  const toggleTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    storeTheme(next);
  };

  const exportAs = (kind: "csv" | "json") => {
    if (!result || result.status !== "ok") return;
    if (kind === "csv") download(exportName("csv"), toCsv(result.columns, result.rows), "text/csv;charset=utf-8");
    else download(exportName("json"), toJson(result.columns, result.rows), "application/json");
    setAnnounce(t("sql.exported"));
  };

  const copyAll = async () => {
    if (!result || result.status !== "ok") return;
    try {
      await navigator.clipboard.writeText(toTsv(result.columns, result.rows));
      setAnnounce(t("sql.copied.all", { n: result.row_count }));
    } catch {
      setAnnounce(t("sql.copied.failed"));
    }
  };

  const limits = schema.status === "ready" ? schema.data : null;

  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        title={t("sql.title")}
        subtitle={limits ? t("sql.subtitle", { rows: limits.row_limit, seconds: limits.timeout_s }) : t("sql.subtitle.short")}
        primaryAction={
          <Button variant="secondary" size="sm" onClick={toggleTheme} aria-pressed={theme === "dark"}>
            {t("sql.theme.dark")}
          </Button>
        }
      />
      <div className="sqlx" data-sqlx-theme={theme}>
        <p className="ops-msg onp-notice sqlx-notice">{t("sql.notice")}</p>
        <div className="sqlx-layout">
          <aside className="sqlx-side" aria-labelledby={`${ids}-tree`}>
            <h2 className="sqlx-side__title" id={`${ids}-tree`}>
              {t("sql.tree.title")}
            </h2>
            {schema.status === "loading" ? <Skeleton lines={6} /> : null}
            {schema.status === "error" ? (
              <InlineError title={t("sql.tree.error")} reason={schema.text} onRetry={() => setSchemaAttempt((n) => n + 1)} retryLabel={t("app.retry")} />
            ) : null}
            {schema.status === "ready" ? <SchemaTree views={schema.data.views} onPick={(v) => load(selectFrom(v))} /> : null}
          </aside>

          <section className="sqlx-main" aria-labelledby={`${ids}-editor`}>
            <div className="sqlx-toolbar">
              <h2 className="sqlx-side__title" id={`${ids}-editor`}>
                {t("sql.editor.title")}
              </h2>
              <Button size="sm" onClick={() => void run()} loading={running} aria-keyshortcuts="Control+Enter Meta+Enter">
                {t("sql.run")}
              </Button>
            </div>
            <p className="onp-hint" aria-hidden="true">
              {t("sql.editor.hint")}
            </p>
            <SqlEditor
              ref={editor}
              initial={START_SQL}
              schema={completion}
              label={t("sql.editor.label")}
              hint={t("sql.editor.hint")}
              placeholderText={t("sql.editor.placeholder")}
              onChange={setText}
              onRun={() => void run()}
            />

            <div className="sqlx-result" aria-labelledby={`${ids}-result`}>
              <div className="sqlx-toolbar">
                <h2 className="sqlx-side__title" id={`${ids}-result`}>
                  {t("sql.result.title")}
                </h2>
                <div className="sqlx-toolbar__actions">
                  <Button variant="secondary" size="sm" disabled={result?.status !== "ok"} onClick={() => void copyAll()}>
                    {t("sql.copy.all")}
                  </Button>
                  <Button variant="secondary" size="sm" disabled={result?.status !== "ok"} onClick={() => exportAs("csv")}>
                    {t("sql.export.csv")}
                  </Button>
                  <Button variant="secondary" size="sm" disabled={result?.status !== "ok"} onClick={() => exportAs("json")}>
                    {t("sql.export.json")}
                  </Button>
                </div>
              </div>
              {runError ? <InlineError title={t("sql.status.failed")} reason={runError} /> : null}
              <ResultView result={result} onCopied={setAnnounce} />
            </div>
          </section>

          <aside className="sqlx-side" aria-label={t("sql.lists")}>
            <div className="sqlx-tabs" role="tablist" aria-label={t("sql.lists")}>
              {(["saved", "history"] as const).map((p) => (
                <button
                  key={p}
                  type="button"
                  role="tab"
                  id={`${ids}-tab-${p}`}
                  aria-selected={panel === p}
                  aria-controls={`${ids}-panel-${p}`}
                  tabIndex={panel === p ? 0 : -1}
                  className="sqlx-tab"
                  onClick={() => setPanel(p)}
                  onKeyDown={(e) => {
                    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                      const other = p === "saved" ? "history" : "saved";
                      setPanel(other);
                      document.getElementById(`${ids}-tab-${other}`)?.focus();
                    }
                  }}
                >
                  {t(p === "saved" ? "sql.saved.title" : "sql.history.title")}
                </button>
              ))}
            </div>
            <div role="tabpanel" id={`${ids}-panel-saved`} aria-labelledby={`${ids}-tab-saved`} hidden={panel !== "saved"}>
              <SavedList items={saved} current={text} onLoad={load} onChanged={refreshLists} onAnnounce={setAnnounce} />
            </div>
            <div role="tabpanel" id={`${ids}-panel-history`} aria-labelledby={`${ids}-tab-history`} hidden={panel !== "history"}>
              <HistoryList items={history} onLoad={load} />
            </div>
          </aside>
        </div>
        <p className="ov-sr-only" role="status" aria-live="polite">
          {announce}
        </p>
      </div>
    </>
  );
}

// --- the schema tree ----------------------------------------------------------------------------------

function SchemaTree({ views, onPick }: { views: SqlView[]; onPick: (v: SqlView) => void }) {
  const { t } = useI18n();
  const ids = useId();
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [filter, setFilter] = useState("");
  const shown = views.filter((v) => !filter || v.name.includes(filter.toLowerCase()) || v.columns.some((c) => c.name.includes(filter.toLowerCase())));
  return (
    <div className="sqlx-tree">
      <label className="sqlx-label" htmlFor={`${ids}-filter`}>
        {t("sql.tree.filter")}
      </label>
      <input id={`${ids}-filter`} className="sqlx-input" type="search" value={filter} onChange={(e) => setFilter(e.target.value)} autoComplete="off" spellCheck={false} />
      <p className="onp-hint">{t("sql.tree.count", { n: shown.length })}</p>
      <ul className="sqlx-tree__list">
        {shown.map((v) => {
          const expanded = Boolean(open[v.name]) || (filter !== "" && !v.name.includes(filter.toLowerCase()));
          const masked = v.columns.filter((c) => c.masked).length;
          return (
            <li key={v.name} className="sqlx-tree__view">
              <div className="sqlx-tree__row">
                <button
                  type="button"
                  className="sqlx-tree__toggle"
                  aria-expanded={expanded}
                  aria-controls={`${ids}-${v.name}`}
                  onClick={() => setOpen((o) => ({ ...o, [v.name]: !expanded }))}
                >
                  <span aria-hidden="true" className="sqlx-tree__chev">
                    {expanded ? "▾" : "▸"}
                  </span>
                  <span className="sqlx-tree__name">{v.name}</span>{" "}
                  {masked ? <span className="sqlx-badge">{t("sql.tree.masked", { n: masked })}</span> : null}
                </button>
                <button type="button" className="sqlx-tree__pick" onClick={() => onPick(v)} aria-label={t("sql.tree.select", { view: v.name })}>
                  SELECT
                </button>
              </div>
              {expanded ? (
                <ul className="sqlx-tree__cols" id={`${ids}-${v.name}`}>
                  {v.columns.map((c) => (
                    <li key={c.name} className="sqlx-tree__col">
                      <span className="sqlx-tree__colname">{c.name}</span>
                      <span className="sqlx-tree__type">{c.type}</span>
                      {c.masked ? <span className="sqlx-tree__note">{c.note}</span> : null}
                    </li>
                  ))}
                </ul>
              ) : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

// --- the result ---------------------------------------------------------------------------------------

function ResultView({ result, onCopied }: { result: SqlResult | null; onCopied: (what: string) => void }) {
  const { t } = useI18n();
  if (!result) return <p className="onp-hint">{t("sql.result.none")}</p>;
  if (result.status !== "ok") {
    const e = result.error;
    return (
      <div className="ops-msg onp-alert sqlx-error" role="alert">
        <p className="sqlx-error__title">{e?.message_tr ?? t("sql.status.failed")}</p>
        {e?.word ? <p className="onp-hint">{t("sql.error.word", { word: e.word })}</p> : null}
        {e?.detail ? <pre className="sqlx-error__detail">{e.detail}</pre> : null}
        <p className="onp-hint">{t("sql.error.audited", { ms: result.duration_ms })}</p>
      </div>
    );
  }
  return (
    <>
      <p className="onp-hint sqlx-status">
        {t(result.truncated ? "sql.status.truncated" : "sql.status.rows", { n: result.row_count, ms: result.duration_ms, limit: result.row_limit })}
      </p>
      {result.columns.length ? (
        <ResultGrid key={result.audit_id} columns={result.columns} rows={result.rows} label={t("sql.grid.label")} onCopied={onCopied} />
      ) : null}
    </>
  );
}

// --- saved queries and history ------------------------------------------------------------------------

function SavedList({
  items,
  current,
  onLoad,
  onChanged,
  onAnnounce,
}: {
  items: SavedQuery[];
  current: string;
  onLoad: (sql: string) => void;
  onChanged: () => void;
  onAnnounce: (text: string) => void;
}) {
  const { t, lang } = useI18n();
  const ids = useId();
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !current.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const same = items.find((s) => s.name === name.trim().replace(/\s+/g, " "));
      if (same) await sqlApi.saved.update(same.id, same.name, current);
      else await sqlApi.saved.create(name, current);
      setName("");
      onAnnounce(t("sql.saved.done"));
      onChanged();
    } catch (err) {
      setError(errorText(t, lang, err));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (s: SavedQuery) => {
    try {
      await sqlApi.saved.remove(s.id);
      onAnnounce(t("sql.saved.removed", { name: s.name }));
      onChanged();
    } catch (err) {
      setError(errorText(t, lang, err));
    }
  };

  return (
    <div className="sqlx-list">
      <form className="sqlx-save" onSubmit={(e) => void save(e)}>
        <label className="sqlx-label" htmlFor={`${ids}-name`}>
          {t("sql.saved.name")}
        </label>
        <div className="sqlx-save__row">
          <input id={`${ids}-name`} className="sqlx-input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} autoComplete="off" />
          <Button type="submit" size="sm" variant="secondary" loading={busy} disabled={!name.trim()}>
            {t("sql.saved.save")}
          </Button>
        </div>
      </form>
      {error ? <InlineError title={t("sql.saved.error")} reason={error} /> : null}
      {items.length === 0 ? <p className="onp-hint">{t("sql.saved.none")}</p> : null}
      <ul className="sqlx-items">
        {items.map((s) => (
          <li key={s.id} className="sqlx-item">
            <button type="button" className="sqlx-item__open" onClick={() => onLoad(s.sql)}>
              <span className="sqlx-item__name">{s.name}</span>{" "}
              <span className="sqlx-item__sql">{s.sql}</span>
            </button>
            <Button variant="tertiary" size="sm" onClick={() => void remove(s)} aria-label={t("sql.saved.remove", { name: s.name })}>
              {t("sql.saved.removeShort")}
            </Button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function HistoryList({ items, onLoad }: { items: SqlHistoryItem[]; onLoad: (sql: string) => void }) {
  const { t, lang } = useI18n();
  const when = new Intl.DateTimeFormat(lang === "tr" ? "tr-TR" : "en-GB", { dateStyle: "short", timeStyle: "medium" });
  if (items.length === 0) return <p className="onp-hint">{t("sql.history.none")}</p>;
  return (
    <ul className="sqlx-items">
      {items.map((h) => (
        <li key={h.id} className="sqlx-item">
          <button type="button" className="sqlx-item__open" onClick={() => onLoad(h.sql)}>
            <span className="sqlx-item__meta">
              <span className={`sqlx-pill sqlx-pill--${h.status ?? "error"}`}>{t(`sql.outcome.${h.status ?? "error"}` as MessageKey)}</span>
              <time dateTime={h.at}>{when.format(new Date(h.at))}</time>
              {h.status === "ok" ? <span>{t("sql.history.rows", { n: h.rows ?? 0, ms: h.duration_ms ?? 0 })}</span> : null}
            </span>
            <span className="sqlx-item__sql">{h.sql}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
