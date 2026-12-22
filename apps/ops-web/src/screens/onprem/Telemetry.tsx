"use client";
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useState } from "react";
import { adminApi, isAdminApiError, type Bucket, type PrevisitTelemetry, type ResearchTelemetry, type TelemetryFilters } from "@/lib/adminApi";
import { errorText, useI18n, type MessageKey } from "@/onprem/i18n";
import { shortId } from "@/onprem/recordsModel";

/**
 * Participation and drop-off (`/admin/v1/telemetry/*`, RB-65), for `platform_operator` only: how far the
 * pre-visit and the research read-aloud get, and where and when patients stop. Counts only, from the
 * de-identified conversation traces and the research readings: nothing here names a visit or a person. A
 * stopped session opens as its trace (`/izler/?id=`), a question in the catalogue (`/sorular/?item=`).
 *
 * Address: `/katilim/?from=…&to=…&department=…`.
 */
const FILTERS = ["from", "to", "department"] as const;

type Data = { previsit: PrevisitTelemetry; research: ResearchTelemetry };

const pct = (rate: number | null) => (rate === null ? "—" : `%${Math.round(rate * 100)}`);
const num = (v: number | null | undefined) => (v === null || v === undefined ? "—" : String(v));

function Bars({ items, label }: { items: Bucket[]; label: string }) {
  const top = Math.max(1, ...items.map((b) => b.n));
  return (
    <ul className="onp-bars" aria-label={label}>
      {items.map((b) => (
        <li key={b.bucket}>
          <span className="onp-bars__label">{b.bucket}</span>
          <span className="onp-bars__track" aria-hidden="true">
            <span className="onp-bars__fill" style={{ width: `${(100 * b.n) / top}%` }} />
          </span>
          <span className="onp-bars__n">{b.n}</span>
        </li>
      ))}
    </ul>
  );
}

function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="onp-kpi">
      <span className="onp-kpi__label">{label}</span>
      <strong className="onp-kpi__value">{value}</strong>
      {hint ? <span className="onp-kpi__hint">{hint}</span> : null}
    </div>
  );
}

export function TelemetryScreen() {
  const params = useSearchParams();
  const { t, lang } = useI18n();
  const ids = useId();
  const filters: TelemetryFilters = {};
  for (const name of FILTERS) {
    const v = params.get(name);
    if (v) filters[name] = v;
  }
  const key = JSON.stringify(filters);
  const [state, setState] = useState<{ status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: Data }>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    Promise.all([adminApi.telemetry.previsit(filters, ctrl.signal), adminApi.telemetry.research(filters, ctrl.signal)])
      .then(([previsit, research]) => setState({ status: "ready", data: { previsit, research } }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        if (isAdminApiError(e) && e.status === 401) return;
        setState({ status: "error", text: errorText(t, lang, e) });
      });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, attempt]);
  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  const known = state.status === "ready" ? state.data.previsit.departments : [];
  const departments = filters.department && !known.includes(filters.department) ? [filters.department, ...known] : known;

  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("telemetry.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("telemetry.intro")}</p>
        <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-fh`}>
          <h2 className="onp-group__title" id={`${ids}-fh`}>
            {t("traces.filters")}
          </h2>
          <form className="ops-form onp-filters" method="get" action="/katilim/">
            <div className="onp-filters__grid">
              <label>
                <span>{t("traces.filter.from")}</span>
                <input type="date" name="from" defaultValue={filters.from ?? ""} />
              </label>
              <label>
                <span>{t("traces.filter.to")}</span>
                <input type="date" name="to" defaultValue={filters.to ?? ""} />
              </label>
              <label>
                <span>{t("traces.filter.department")}</span>
                <select name="department" key={departments.join(",")} defaultValue={filters.department ?? ""}>
                  <option value="">{t("telemetry.department.all")}</option>
                  {departments.map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="ops-actions">
              <button type="submit" className="ov-btn ov-btn--primary ov-btn--md ops-primary">
                {t("traces.filter.apply")}
              </button>
              <a className="onp-link" href="/katilim/">
                {t("traces.filter.clear")}
              </a>
            </div>
          </form>
        </Card>
        {state.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {state.status === "error" ? <InlineError title={t("telemetry.title")} reason={state.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {state.status === "ready" ? <Previsit data={state.data.previsit} /> : null}
        {state.status === "ready" ? <Research data={state.data.research} /> : null}
      </div>
    </>
  );
}

function Previsit({ data }: { data: PrevisitTelemetry }) {
  const { t } = useI18n();
  const ids = useId();
  const outcome = (o: string) => t((o === "left" ? "telemetry.left" : "telemetry.timedOut") as MessageKey);
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-ph`} data-testid="telemetry-previsit">
      <h2 className="onp-group__title" id={`${ids}-ph`}>
        {t("telemetry.previsit")} · {t("telemetry.range", { from: data.from, to: data.to })}
      </h2>
      {data.sessions === 0 ? (
        <p className="onp-notice" role="status">
          {t("telemetry.empty")}
        </p>
      ) : (
        <>
          <div className="onp-kpis">
            <Kpi label={t("telemetry.sessions")} value={String(data.sessions)} />
            <Kpi label={t("telemetry.completed")} value={String(data.completed)} />
            <Kpi label={t("telemetry.left")} value={String(data.left)} />
            <Kpi label={t("telemetry.timedOut")} value={String(data.timed_out)} />
            <Kpi label={t("telemetry.inProgress")} value={String(data.in_progress)} />
            <Kpi label={t("telemetry.churn")} value={pct(data.churn_rate)} />
          </div>
          <div className="onp-telemetry-pair">
            <div>
              <h3 className="onp-trace-subtitle">{t("telemetry.stopMinutes")}</h3>
              <Bars items={data.stopped.minute_histogram} label={t("telemetry.stopMinutes")} />
            </div>
            <div>
              <h3 className="onp-trace-subtitle">{t("telemetry.doneMinutes")}</h3>
              <Bars items={data.completion.minute_histogram} label={t("telemetry.doneMinutes")} />
              <p className="onp-trace-meta">{t("telemetry.doneP50", { p50: num(data.completion.minute_p50), p90: num(data.completion.minute_p90) })}</p>
            </div>
          </div>
          {data.stopped.by_item.length > 0 ? (
            <>
              <h3 className="onp-trace-subtitle">{t("telemetry.stoppedAt")}</h3>
              <div className="ops-table-scroll" tabIndex={0} role="region" aria-label={t("telemetry.stoppedAt")}>
                <table className="ops-table" aria-label={t("telemetry.stoppedAt")}>
                  <thead>
                    <tr>
                      {(["item", "n", "minute", "asked", "answered"] as const).map((c) => (
                        <th key={c} scope="col">
                          {t(`telemetry.col.${c}` as MessageKey)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.stopped.by_item.map((d) => (
                      <tr key={d.item_id ?? "-"}>
                        <td>{d.item_id ? <a className="onp-link" href={`/sorular/?item=${encodeURIComponent(d.item_id)}`}><code>{d.item_id}</code></a> : t("telemetry.beforeFirst")}</td>
                        <td>{d.n}</td>
                        <td>{num(d.minute_p50)}</td>
                        <td>{num(d.asked_mean)}</td>
                        <td>{num(d.answered_mean)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : null}
          {data.stopped.recent.length > 0 ? (
            <>
              <h3 className="onp-trace-subtitle">{t("telemetry.recent")}</h3>
              <ul className="onp-trace-slow">
                {data.stopped.recent.map((r) => (
                  <li key={r.trace_id}>
                    {r.day} · {r.department ?? "—"} · {outcome(r.outcome)} · <code>{r.item_id ?? "—"}</code> · {t("telemetry.minuteShort", { n: r.minute })} · {r.asked}/{r.answered} ·{" "}
                    <a className="onp-link" href={`/izler/?id=${encodeURIComponent(r.trace_id)}`} aria-label={`${t("telemetry.col.trace")} ${shortId(r.trace_id)}`}>
                      {t("telemetry.col.trace")}
                    </a>
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </>
      )}
    </Card>
  );
}

function Research({ data }: { data: ResearchTelemetry }) {
  const { t } = useI18n();
  const ids = useId();
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-rh`} data-testid="telemetry-research">
      <h2 className="onp-group__title" id={`${ids}-rh`}>
        {t("telemetry.research")} · {t("telemetry.range", { from: data.from, to: data.to })}
      </h2>
      {data.participants === 0 && !data.joined ? (
        <p className="onp-notice" role="status">
          {t("telemetry.empty")}
        </p>
      ) : (
        <>
          <div className="onp-kpis">
            <Kpi label={t("telemetry.participants")} value={String(data.participants)} hint={data.joined !== null ? `${t("telemetry.joined")}: ${data.joined}` : undefined} />
            <Kpi label={t("telemetry.recordings")} value={String(data.recordings)} />
            <Kpi label={t("telemetry.minutes")} value={String(data.minutes)} />
            <Kpi label={t("telemetry.wordsRead")} value={`${data.words_read} / ${data.words_total}`} />
            <Kpi label={t("telemetry.wpm")} value={num(data.words_per_minute)} />
            <Kpi label={t("telemetry.churn")} value={pct(data.churn_rate)} />
          </div>
          <div className="onp-telemetry-pair">
            <div>
              <h3 className="onp-trace-subtitle">{t("telemetry.stopWords")}</h3>
              <Bars items={data.stop_words} label={t("telemetry.stopWords")} />
            </div>
            <div>
              <h3 className="onp-trace-subtitle">{t("telemetry.stopShare")}</h3>
              <Bars items={data.stop_share} label={t("telemetry.stopShare")} />
            </div>
          </div>
        </>
      )}
    </Card>
  );
}
