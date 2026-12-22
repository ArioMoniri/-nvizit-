"use client";
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useState } from "react";
import { isAdminApiError } from "@/lib/adminApi";
import { stepsApi, type StepGroup, type StepGroups, type TraceExplanation, type WaterfallBar } from "@/lib/stepsApi";
import { errorText, useI18n, type MessageKey } from "@/onprem/i18n";
import "./errorOrigin.css";

/**
 * "Hata kaynağı" (where it broke; `/admin/v1/steps/*`), for `platform_operator` only. Every error the step
 * tracer saw is grouped by the step it began at (its origin), the check that failed there, its error class
 * and code: how often, first and last seen, per day. A group's example trace opens as its step chain and
 * waterfall. Spans carry step names, check ids and numbers only; nothing here names a visit or a person.
 * A step that called an outside endpoint links to its row in Bağlantılar.
 *
 * Address: `/hata-kaynagi/?days=…&trace=<trace id>`.
 */
const DAYS = [1, 7, 14] as const;
type Load<T> = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: T };

/** One read per address (the page's links are full page loads, so `key` changes only with a retry). */
function useLoad<T>(run: (signal: AbortSignal) => Promise<T>, key: string): [Load<T>, () => void] {
  const { t, lang } = useI18n();
  const [state, setState] = useState<Load<T>>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    run(ctrl.signal)
      .then((data) => setState({ status: "ready", data }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        if (isAdminApiError(e) && e.status === 401) return;
        setState({ status: "error", text: errorText(t, lang, e) });
      });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, attempt]);
  return [state, useCallback(() => setAttempt((n) => n + 1), [])];
}

const day = (iso: string) => iso.slice(0, 16).replace("T", " ");

function Timeline({ group, label }: { group: StepGroup; label: string }) {
  const top = Math.max(1, ...group.timeline.map((d) => d.count));
  return (
    <ul className="onp-bars onp-origin__timeline" aria-label={label}>
      {group.timeline.map((d) => (
        <li key={d.day}>
          <span className="onp-bars__label">{d.day.slice(5)}</span>
          <span className="onp-bars__track" aria-hidden="true">
            <span className="onp-bars__fill" style={{ width: `${(100 * d.count) / top}%` }} />
          </span>
          <span className="onp-bars__n">{d.count}</span>
        </li>
      ))}
    </ul>
  );
}

function Waterfall({ bars, label }: { bars: WaterfallBar[]; label: string }) {
  const { t } = useI18n();
  const end = Math.max(1, ...bars.map((b) => b.offset_ms + b.duration_ms));
  return (
    <ol className="onp-waterfall" aria-label={label}>
      {bars.map((b) => {
        const state = b.origin ? t("origin.bar.origin") : b.check ? t("origin.bar.check") : b.status === "error" ? t("origin.bar.error") : t("origin.bar.ok");
        const endpoint = typeof b.attrs.endpoint === "string" && b.attrs.endpoint !== "other" ? b.attrs.endpoint : null;
        return (
          <li key={b.span_id} className={b.origin ? "onp-waterfall__row onp-waterfall__row--origin" : "onp-waterfall__row"} data-status={b.status}>
            <span className="onp-waterfall__step" style={{ paddingInlineStart: `${Math.min(b.depth, 8) * 14}px` }}>
              <code>{b.step}</code> <span className="onp-waterfall__svc">{b.service}</span>
            </span>
            <span className="onp-waterfall__track" aria-hidden="true">
              <span className="onp-waterfall__fill" style={{ insetInlineStart: `${(100 * b.offset_ms) / end}%`, width: `${Math.max(0.5, (100 * b.duration_ms) / end)}%` }} />
            </span>
            <span className="onp-waterfall__meta">
              {state} · {b.duration_ms.toFixed(1)} ms
              {b.check ? (
                <>
                  {" · "}
                  <code>{b.check}</code>
                </>
              ) : null}
              {b.error_class ? ` · ${b.error_class}${b.error_code ? `:${b.error_code}` : ""}` : ""}
              {endpoint ? (
                <>
                  {" · "}
                  <a className="onp-link" href={`/baglantilar/?endpoint=${encodeURIComponent(endpoint)}`}>
                    {t("origin.endpoint", { name: endpoint })}
                  </a>
                </>
              ) : null}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function TraceCard({ traceId }: { traceId: string }) {
  const { t } = useI18n();
  const ids = useId();
  const [load, retry] = useLoad<TraceExplanation>((signal) => stepsApi.trace(traceId, signal), traceId);
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-h`}>
      <h2 className="onp-group__title" id={`${ids}-h`}>
        {t("origin.trace.title")} <code>{traceId.slice(0, 8)}</code>
      </h2>
      {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
      {load.status === "error" ? <InlineError title={t("origin.trace.title")} reason={load.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
      {load.status === "ready" ? (
        <>
          {load.data.status === "ok" ? (
            <p className="onp-notice" role="status">
              {t("origin.trace.ok")}
            </p>
          ) : (
            <dl className="onp-origin__summary">
              <dt>{t("origin.col.origin")}</dt>
              <dd>
                {load.data.origin_label} <code>{load.data.origin_step}</code>
              </dd>
              {load.data.check ? (
                <>
                  <dt>{t("origin.col.check")}</dt>
                  <dd>
                    {load.data.check_label} <code>{load.data.check}</code>
                  </dd>
                </>
              ) : null}
              {load.data.surfaced_step && load.data.surfaced_step !== load.data.origin_step ? (
                <>
                  <dt>{t("origin.trace.surfaced")}</dt>
                  <dd>
                    <code>{load.data.surfaced_step}</code>
                  </dd>
                </>
              ) : null}
              <dt>{t("origin.trace.chain")}</dt>
              <dd>
                <ol className="onp-origin__chain" aria-label={t("origin.trace.chain")}>
                  {load.data.chain.map((s, i) => (
                    <li key={`${s}-${i}`}>
                      <code>{s}</code>
                    </li>
                  ))}
                </ol>
              </dd>
              {load.data.downstream.length ? (
                <>
                  <dt>{t("origin.trace.downstream")}</dt>
                  <dd>{load.data.downstream.join(", ")}</dd>
                </>
              ) : null}
            </dl>
          )}
          <h3 className="onp-group__title">{t("origin.trace.waterfall")}</h3>
          <Waterfall bars={load.data.waterfall} label={t("origin.trace.waterfall")} />
          <p className="onp-audit">
            {t("origin.trace.cli")} <code>onvizitctl trace explain {traceId}</code>
          </p>
        </>
      ) : null}
    </Card>
  );
}

export function ErrorOriginScreen() {
  const params = useSearchParams();
  const { t } = useI18n();
  const ids = useId();
  const asked = Number(params.get("days") ?? 7);
  const days = (DAYS as ReadonlyArray<number>).includes(asked) ? asked : 7;
  const traceParam = (params.get("trace") ?? "").toLowerCase();
  const trace = /^[0-9a-f]{32}$/.test(traceParam) ? traceParam : null;
  const [load, retry] = useLoad<StepGroups>((signal) => stepsApi.groups(days, signal), String(days));
  const href = (q: Record<string, string>) => `/hata-kaynagi/?${new URLSearchParams({ days: String(days), ...q }).toString()}`;

  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("origin.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("origin.intro")}</p>
        <nav className="onp-origin__days" aria-label={t("origin.days")}>
          {DAYS.map((d) => (
            <a key={d} className="onp-link" href={`/hata-kaynagi/?days=${d}`} aria-current={d === days ? "page" : undefined}>
              {t("origin.daysN", { n: d })}
            </a>
          ))}
        </nav>
        {trace ? <TraceCard traceId={trace} /> : null}
        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("origin.title")} reason={load.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {load.status === "ready" && load.data.groups.length === 0 ? (
          <p className="onp-notice" role="status">
            {t("origin.empty", { n: load.data.days })}
          </p>
        ) : null}
        {load.status === "ready" && load.data.groups.length > 0 ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-gh`}>
            <h2 className="onp-group__title" id={`${ids}-gh`}>
              {t("origin.groups")}
            </h2>
            <div className="ops-table-scroll" tabIndex={0} role="region" aria-labelledby={`${ids}-gh`}>
              <table className="ops-table" aria-label={t("origin.groups")}>
                <thead>
                  <tr>
                    {(["origin", "check", "error", "count", "seen", "timeline", "trace"] as const).map((c) => (
                      <th key={c} scope="col">
                        {t(`origin.col.${c}` as MessageKey)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {load.data.groups.map((g) => (
                    <tr key={g.fingerprint}>
                      <th scope="row">
                        {g.origin_label}
                        <br />
                        <code>{g.origin_step}</code>
                      </th>
                      <td>{g.check ? <>{g.check_label} <code>{g.check}</code></> : "—"}</td>
                      <td>{g.error_class ? `${g.error_class}${g.error_code ? `:${g.error_code}` : ""}` : "—"}</td>
                      <td className="onp-num">{g.count}</td>
                      <td>
                        {day(g.first_seen)} – {day(g.last_seen)}
                      </td>
                      <td>
                        <Timeline group={g} label={t("origin.timelineOf", { step: g.origin_step })} />
                      </td>
                      <td>
                        <a className="onp-link" href={href({ trace: g.example_trace_id })} aria-label={`${t("origin.openTrace")} ${g.example_trace_id.slice(0, 8)}`}>
                          {t("origin.openTrace")}
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="onp-audit">{t("origin.retention", { n: load.data.retention_days })}</p>
          </Card>
        ) : null}
      </div>
    </>
  );
}
