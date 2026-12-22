"use client";
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useState } from "react";
import { adminApi, isAdminApiError, type LineReport, type LineReportFilters, type LineReportList } from "@/lib/adminApi";
import { errorText, translateOr, useI18n, type MessageKey } from "@/onprem/i18n";
import { shortId } from "@/onprem/recordsModel";

/**
 * Line reports from the booth (`/admin/v1/line-reports`, RB-57), for `platform_operator` only: what a patient
 * (or staff at the booth) reported about a line just spoken. A report names the line (question, wording, clip
 * or live, speaker, language) and the conversation trace only. Each line opens in the question catalogue,
 * where its clip is made again; a report is marked handled (audited by the API).
 *
 * Address: `/bildirimler/?category=…&speaker=…&clip=live|clip&language=…&from=…&to=…&handled=…&offset=…`.
 */
const FILTERS = ["category", "speaker", "clip", "language", "from", "to", "handled"] as const;
const CATEGORIES = ["pronunciation", "question", "media", "other"] as const;
const SPEAKERS = ["viva", "vida", "vela"] as const;
const LANGUAGES = ["tr", "en", "ar", "ru"] as const;

const speakerName = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function ReportsScreen() {
  const params = useSearchParams();
  const { t, lang } = useI18n();
  const ids = useId();
  const filters: LineReportFilters = {};
  for (const name of FILTERS) {
    const v = params.get(name);
    if (v) filters[name] = v;
  }
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);
  const key = JSON.stringify([filters, offset]);
  const [state, setState] = useState<{ status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: LineReportList }>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const ctrl = new AbortController();
    adminApi.lineReports
      .list({ ...filters, offset }, ctrl.signal)
      .then((data) => setState({ status: "ready", data }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        if (isAdminApiError(e) && e.status === 401) return;
        setState({ status: "error", text: errorText(t, lang, e) });
      });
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
  const catalogue = (r: LineReport) => (r.item_id ? `/sorular/?${new URLSearchParams({ ...(r.department ? { department: r.department } : {}), item: r.item_id }).toString()}` : null);
  const more = () => {
    const q = new URLSearchParams(Object.entries(filters) as Array<[string, string]>);
    if (state.status === "ready") q.set("offset", String(state.data.offset + state.data.limit));
    return `/bildirimler/?${q.toString()}`;
  };

  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("reports.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("reports.intro")}</p>
        <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-fh`}>
          <h2 className="onp-group__title" id={`${ids}-fh`}>
            {t("traces.filters")}
          </h2>
          <form className="ops-form onp-filters" method="get" action="/bildirimler/">
            <div className="onp-filters__grid">
              {select("category", CATEGORIES, (c) => t(`reports.category.${c}` as MessageKey))}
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
              <a className="onp-link" href="/bildirimler/">
                {t("traces.filter.clear")}
              </a>
            </div>
          </form>
        </Card>
        {error ? <InlineError title={t("reports.title")} reason={error} /> : null}
        {state.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {state.status === "error" ? <InlineError title={t("reports.title")} reason={state.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {state.status === "ready" && state.data.items.length === 0 ? (
          <p className="onp-notice" role="status">
            {t("reports.empty")}
          </p>
        ) : null}
        {state.status === "ready" && state.data.items.length > 0 ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-th`}>
            <h2 className="onp-group__title" id={`${ids}-th`}>
              {t("reports.title")}
            </h2>
            <p className="onp-audit">
              {t("reports.counts", { n: state.data.total })} · {CATEGORIES.map((c) => `${t(`reports.category.${c}` as MessageKey)}: ${state.data.counts[c] ?? 0}`).join(" · ")}
            </p>
            <div className="ops-table-scroll" tabIndex={0} role="region" aria-labelledby={`${ids}-th`}>
              <table className="ops-table" aria-label={t("reports.title")}>
                <thead>
                  <tr>
                    {(["date", "category", "line", "speaker", "clip", "note", "state"] as const).map((c) => (
                      <th key={c} scope="col">
                        {t(`reports.col.${c}` as MessageKey)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {state.data.items.map((r) => (
                    <tr key={r.id} data-search-anchor={`line_report:${r.id}`}>
                      <td>{r.reported_on}</td>
                      <td>{translateOr(lang, `reports.category.${r.category}`, r.category)}</td>
                      <td>
                        <code>{r.item_id ?? "—"}</code>
                        {r.department ? ` · ${r.department}` : ""} · {r.language}
                      </td>
                      <td>{r.speaker ? speakerName(r.speaker) : "—"}</td>
                      <td>{r.live ? t("reports.clip.live") : r.clip_id ? <code>{r.clip_id.slice(0, 12)}</code> : t("reports.clip.clip")}</td>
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
              <a className="onp-link" href={more()}>
                {t("traces.more")}
              </a>
            ) : null}
          </Card>
        ) : null}
      </div>
    </>
  );
}
