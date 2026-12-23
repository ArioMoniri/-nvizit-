"use client";
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { fmtDateTime } from "@onvizit/ui/format";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useState } from "react";
import { adminApi, isAdminApiError, type LineReport, type LineReportFilters, type LineReportLine, type LineReportLines, type LineReportList } from "@/lib/adminApi";
import { changeCatalogue, mediaUrl, readCatalogue, type QuestionDetail, type Quote } from "@/lib/catalogue";
import { errorText, translateOr, useI18n, type MessageKey } from "@/onprem/i18n";
import { shortId } from "@/onprem/recordsModel";
import { QuoteDialog } from "@/screens/QuoteDialog";

/**
 * Line reports from the booth (`/admin/v1/line-reports`, RB-57), for `platform_operator` only: what a patient
 * (or staff at the booth) reported about a line ("Sorun bildir"). A report names the line (question, wording,
 * clip or live, speaker, language), its full time, the booth screen and build and the conversation trace only.
 *
 * "Satırlara göre" (the default) lists the reports by line (`/line-reports/lines`), the line reported most first,
 * with its count, its reasons and latest notes: the line's clip plays here, the line opens in Sorular, and "Bu
 * satırı yeniden üret" asks the quote for its clip (owner decision 72) before anything is rendered. A whole line
 * is marked handled at once. "Tüm bildirimler" is every report, one row each (audited marks as before).
 *
 * Address: `/bildirimler/?view=lines|all&category=…&speaker=…&clip=live|clip&language=…&from=…&to=…&handled=…&offset=…`.
 */
const FILTERS = ["category", "speaker", "clip", "language", "from", "to", "handled"] as const;
// The booth's reasons ("Sorun bildir"), then an older booth's two.
const CATEGORIES = ["no_sound", "pronunciation", "not_understood", "misheard", "slow", "display", "other", "question", "media"] as const;
const SHA = /^[0-9a-f]{64}$/;
const SPEAKERS = ["viva", "vida", "vela"] as const;
const LANGUAGES = ["tr", "en", "ar", "ru"] as const;

const speakerName = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

type Load<T> = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: T };
type View = "lines" | "all";

/** First 16 hex of the sha256 of a text: the booth's wording id of a line. */
async function wordingOf(text: string): Promise<string | null> {
  try {
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 16);
  } catch {
    return null;
  }
}

/** The catalogue key of a reported line: the text whose clip it was, else whose wording it was, else the
 * question's own text. Null when the line names no question. */
export async function lineKeyOf(line: Pick<LineReportLine, "department" | "item_id" | "clip_id" | "wording_id" | "language">): Promise<string | null> {
  if (!line.department || !line.item_id) return null;
  const detail = await readCatalogue<QuestionDetail>(`departments/${encodeURIComponent(line.department)}/questions/${encodeURIComponent(line.item_id)}`, { language: line.language ?? "tr" });
  const byClip = line.clip_id ? detail.texts.find((x) => x.voice?.clip_sha256 === line.clip_id) : undefined;
  if (byClip) return byClip.key;
  if (line.wording_id) {
    for (const x of detail.texts) if ((await wordingOf(x.text)) === line.wording_id) return x.key;
  }
  return detail.texts.find((x) => x.field === "text")?.key ?? null;
}

export function ReportsScreen() {
  const params = useSearchParams();
  const { t, lang } = useI18n();
  const ids = useId();
  const filters: LineReportFilters = {};
  for (const name of FILTERS) {
    const v = params.get(name);
    if (v) filters[name] = v;
  }
  const view: View = params.get("view") === "all" ? "all" : "lines";
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);
  const key = JSON.stringify([view, filters, offset]);
  const [state, setState] = useState<Load<LineReportList>>({ status: "loading" });
  const [lines, setLines] = useState<Load<LineReportLines>>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [quote, setQuote] = useState<Quote | null>(null);
  useEffect(() => {
    const ctrl = new AbortController();
    const fail = (e: unknown) => {
      if ((e as { name?: string }).name === "AbortError") return;
      if (isAdminApiError(e) && e.status === 401) return;
      const text = errorText(t, lang, e);
      if (view === "all") setState({ status: "error", text });
      else setLines({ status: "error", text });
    };
    if (view === "all")
      adminApi.lineReports
        .list({ ...filters, offset }, ctrl.signal)
        .then((data) => setState({ status: "ready", data }))
        .catch(fail);
    else
      adminApi.lineReports
        .lines({ ...filters, offset }, ctrl.signal)
        .then((data) => setLines({ status: "ready", data }))
        .catch(fail);
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, attempt]);
  const retry = useCallback(() => setAttempt((n) => n + 1), []);

  const mark = async (r: LineReport) => {
    setBusy(r.id);
    setError(null);
    try {
      const saved = await adminApi.lineReports.handled(r.id, r.handled_at === null);
      setState((s) => (s.status === "ready" ? { status: "ready", data: { ...s.data, items: s.data.items.map((x) => (x.id === saved.id ? saved : x)) } } : s));
    } catch (e) {
      setError(errorText(t, lang, e));
    } finally {
      setBusy(null);
    }
  };
  const markLine = async (l: LineReportLine) => {
    setBusy(l.line_key);
    setError(null);
    try {
      const saved = await adminApi.lineReports.lineHandled(l.line_key, l.open > 0);
      setLines((s) => (s.status === "ready" ? { status: "ready", data: { ...s.data, items: s.data.items.map((x) => (x.line_key === saved.line_key ? { ...x, open: saved.open } : x)) } } : s));
    } catch (e) {
      setError(errorText(t, lang, e));
    } finally {
      setBusy(null);
    }
  };
  const rerender = async (l: LineReportLine) => {
    setBusy(l.line_key);
    setError(null);
    setNotice(null);
    try {
      const k = await lineKeyOf(l);
      if (!k || !l.department) {
        setNotice(t("reports.lines.rerenderNone"));
        return;
      }
      setQuote(await changeCatalogue<Quote>("POST", "media/quote", { kind: "voice", department: l.department, language: l.language ?? "tr", keys: [k] }));
    } catch (e) {
      setError(errorText(t, lang, e));
    } finally {
      setBusy(null);
    }
  };
  const confirmQuote = async () => {
    const token = quote?.confirm_token;
    setQuote(null);
    if (!token) return;
    try {
      await changeCatalogue("POST", "media/regenerate", { confirm_token: token });
      setNotice(t("reports.lines.rerenderStarted"));
    } catch (e) {
      setError(errorText(t, lang, e));
    }
  };

  const select = (name: (typeof FILTERS)[number], options: ReadonlyArray<string>, label: (v: string) => string) => (
    <label>
      <span>{t(`reports.filter.${name}` as MessageKey)}</span>
      <select name={name} defaultValue={filters[name] ?? ""}>
        <option value="">{t("traces.filter.any")}</option>
        {options.map((o) => (
          <option key={o} value={o}>
            {label(o)}
          </option>
        ))}
      </select>
    </label>
  );
  const catalogue = (r: { department: string | null; item_id: string | null }) => (r.item_id ? `/sorular/?${new URLSearchParams({ ...(r.department ? { department: r.department } : {}), item: r.item_id }).toString()}` : null);
  const address = (next: Record<string, string>) => {
    const q = new URLSearchParams(Object.entries(filters) as Array<[string, string]>);
    for (const [k, v] of Object.entries(next)) q.set(k, v);
    return `/bildirimler/?${q.toString()}`;
  };
  const more = (data: { offset: number; limit: number }) => address({ view, offset: String(data.offset + data.limit) });
  const category = (c: string) => translateOr(lang, `reports.category.${c}`, c);
  const viewLink = (v: View) => {
    const q = new URLSearchParams(Object.entries(filters) as Array<[string, string]>);
    q.set("view", v);
    return `/bildirimler/?${q.toString()}`;
  };

  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("reports.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("reports.intro")}</p>
        <nav className="onp-report-views" aria-label={t("reports.view.label")}>
          {(["lines", "all"] as const).map((v) => (
            <a key={v} className={v === view ? "onp-report-view is-on" : "onp-report-view"} aria-current={v === view ? "page" : undefined} href={viewLink(v)}>
              {t(`reports.view.${v}` as MessageKey)}
            </a>
          ))}
        </nav>
        <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-fh`}>
          <h2 className="onp-group__title" id={`${ids}-fh`}>
            {t("traces.filters")}
          </h2>
          <form className="ops-form onp-filters" method="get" action="/bildirimler/">
            <input type="hidden" name="view" value={view} />
            <div className="onp-filters__grid">
              {select("category", CATEGORIES, category)}
              {select("speaker", SPEAKERS, speakerName)}
              {select("clip", ["clip", "live"], (c) => t(`reports.clip.${c}` as MessageKey))}
              {select("language", LANGUAGES, (l) => l)}
              {select("handled", ["false", "true"], (h) => t(`reports.handled.${h}` as MessageKey))}
              <label>
                <span>{t("traces.filter.from")}</span>
                <input type="date" name="from" defaultValue={filters.from ?? ""} />
              </label>
              <label>
                <span>{t("traces.filter.to")}</span>
                <input type="date" name="to" defaultValue={filters.to ?? ""} />
              </label>
            </div>
            <div className="ops-actions">
              <button type="submit" className="ops-btn ops-btn--primary ops-btn--md">
                {t("traces.filter.apply")}
              </button>
              <a className="onp-link" href={`/bildirimler/?view=${view}`}>
                {t("traces.filter.clear")}
              </a>
            </div>
          </form>
        </Card>
        {error ? <InlineError title={t("reports.title")} reason={error} /> : null}
        {notice ? (
          <p className="onp-ok" role="status">
            {notice}
          </p>
        ) : null}
        {quote ? <QuoteDialog quote={quote} onConfirm={() => void confirmQuote()} onCancel={() => setQuote(null)} /> : null}
        {view === "lines" ? (
          <>
            {lines.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
            {lines.status === "error" ? <InlineError title={t("reports.title")} reason={lines.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
            {lines.status === "ready" && lines.data.items.length === 0 ? (
              <p className="onp-notice" role="status">
                {t("reports.empty")}
              </p>
            ) : null}
            {lines.status === "ready" && lines.data.items.length > 0 ? (
              <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-lh`}>
                <h2 className="onp-group__title" id={`${ids}-lh`}>
                  {t("reports.lines.title")}
                </h2>
                <p className="onp-audit">{t("reports.lines.count", { n: lines.data.total })}</p>
                <ul className="onp-report-lines">
                  {lines.data.items.map((l) => (
                    <li key={l.line_key} className="onp-report-line" data-line-key={l.line_key}>
                      <div className="onp-report-line__head">
                        <h3 className="onp-report-line__title">{l.label ?? t("reports.lines.unknownLine")}</h3>
                        <span className="onp-report-line__count" aria-label={t("reports.lines.reports", { n: l.count })}>
                          {l.count}
                        </span>
                      </div>
                      <p className="onp-report-line__meta">
                        <code>{l.item_id ?? "—"}</code>
                        {l.department ? ` · ${l.department}` : ""} · {l.language ?? "—"} · {l.speaker ? speakerName(l.speaker) : "—"} · {l.live ? t("reports.clip.live") : l.clip_id ? <code>{l.clip_id.slice(0, 12)}</code> : t("reports.clip.clip")}
                      </p>
                      <p className="onp-report-line__meta">
                        {t("reports.lines.open", { n: l.open })} · {t("reports.lines.first", { at: fmtDateTime(l.first_at) })} · {t("reports.lines.last", { at: fmtDateTime(l.last_at) })}
                      </p>
                      <p className="onp-report-line__reasons">
                        <span className="ops-sub">{t("reports.col.reasons")}:</span>
                        {Object.entries(l.categories)
                          .sort((a, b) => b[1] - a[1])
                          .map(([c, n]) => (
                            <span key={c} className="onp-trace-chip" data-category={c}>
                              {category(c)}: {n}
                            </span>
                          ))}
                      </p>
                      <p className="onp-report-line__meta">
                        {t("reports.lines.screens")}: {l.screens.join(", ") || "—"} · {t("reports.lines.versions")}: {l.app_versions.join(", ") || "—"} · {t("reports.lines.kit")}: {l.kit_versions.map((k) => k.slice(0, 8)).join(", ") || "—"}
                      </p>
                      {l.notes.length ? (
                        <div className="onp-report-line__notes">
                          <h4>{t("reports.lines.notes")}</h4>
                          <ul>
                            {l.notes.map((n, i) => (
                              <li key={i}>
                                <span className="ops-sub">
                                  {fmtDateTime(n.at)} · {category(n.category)}:
                                </span>{" "}
                                {n.note}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                      <div className="onp-report-actions">
                        {l.clip_id && SHA.test(l.clip_id) ? (
                          <audio className="onp-report-line__audio" controls preload="none" src={mediaUrl("voice", l.clip_id)} aria-label={`${t("reports.lines.play")}: ${l.label ?? l.item_id ?? ""}`} />
                        ) : (
                          <span className="ops-sub">{t("reports.lines.noClip")}</span>
                        )}
                        {catalogue(l) ? (
                          <a className="onp-link" href={catalogue(l)!}>
                            {t("reports.openCatalogue")}
                          </a>
                        ) : null}
                        {l.trace_ids[0] ? (
                          <a className="onp-link" href={`/izler/?id=${encodeURIComponent(l.trace_ids[0])}`} aria-label={`${t("reports.openTrace")} ${shortId(l.trace_ids[0])}`}>
                            {t("reports.openTrace")}
                          </a>
                        ) : null}
                        {l.item_id && l.department ? (
                          <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" disabled={busy === l.line_key} onClick={() => void rerender(l)}>
                            {t("reports.lines.rerender")}
                          </button>
                        ) : null}
                        <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" disabled={busy === l.line_key} onClick={() => void markLine(l)}>
                          {l.open > 0 ? t("reports.lines.markAll") : t("reports.lines.reopenAll")}
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
                {lines.data.offset + lines.data.items.length < lines.data.total ? (
                  <a className="onp-link" href={more(lines.data)}>
                    {t("traces.more")}
                  </a>
                ) : null}
              </Card>
            ) : null}
          </>
        ) : null}
        {view === "all" && state.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {view === "all" && state.status === "error" ? <InlineError title={t("reports.title")} reason={state.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {view === "all" && state.status === "ready" && state.data.items.length === 0 ? (
          <p className="onp-notice" role="status">
            {t("reports.empty")}
          </p>
        ) : null}
        {view === "all" && state.status === "ready" && state.data.items.length > 0 ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-th`}>
            <h2 className="onp-group__title" id={`${ids}-th`}>
              {t("reports.title")}
            </h2>
            <p className="onp-audit">
              {t("reports.counts", { n: state.data.total })} ·{" "}
              {CATEGORIES.filter((c) => state.data.counts[c])
                .map((c) => `${category(c)}: ${state.data.counts[c]}`)
                .join(" · ")}
            </p>
            <div className="ops-table-scroll" tabIndex={0} role="region" aria-labelledby={`${ids}-th`}>
              <table className="ops-table" aria-label={t("reports.title")}>
                <thead>
                  <tr>
                    {(["time", "category", "line", "speaker", "clip", "screen", "note", "state"] as const).map((c) => (
                      <th key={c} scope="col">
                        {t(`reports.col.${c}` as MessageKey)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {state.data.items.map((r) => (
                    <tr key={r.id} data-search-anchor={`line_report:${r.id}`}>
                      <td>{r.reported_at ? fmtDateTime(r.reported_at) : r.reported_on}</td>
                      <td>{category(r.category)}</td>
                      <td>
                        <code>{r.item_id ?? "—"}</code>
                        {r.department ? ` · ${r.department}` : ""} · {r.language}
                      </td>
                      <td>{r.speaker ? speakerName(r.speaker) : "—"}</td>
                      <td>{r.live ? t("reports.clip.live") : r.clip_id ? <code>{r.clip_id.slice(0, 12)}</code> : t("reports.clip.clip")}</td>
                      <td>
                        {r.screen ?? "—"}
                        {r.app_version ? ` · ${r.app_version}` : ""}
                      </td>
                      <td>{r.note ?? "—"}</td>
                      <td>
                        <div className="onp-report-actions">
                          {catalogue(r) ? (
                            <a className="onp-link" href={catalogue(r)!}>
                              {t("reports.openCatalogue")}
                            </a>
                          ) : null}
                          {r.trace_id ? (
                            <a className="onp-link" href={`/izler/?id=${encodeURIComponent(r.trace_id)}`} aria-label={`${t("reports.openTrace")} ${shortId(r.trace_id)}`}>
                              {t("reports.openTrace")}
                            </a>
                          ) : null}
                          {r.handled_at ? <span className="onp-trace-chip">{t("reports.handledOn", { at: r.handled_at.slice(0, 10) })}</span> : null}
                          <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" disabled={busy === r.id} onClick={() => void mark(r)}>
                            {r.handled_at ? t("reports.reopen") : t("reports.markHandled")}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {state.data.offset + state.data.items.length < state.data.total ? (
              <a className="onp-link" href={more(state.data)}>
                {t("traces.more")}
              </a>
            ) : null}
          </Card>
        ) : null}
      </div>
    </>
  );
}
