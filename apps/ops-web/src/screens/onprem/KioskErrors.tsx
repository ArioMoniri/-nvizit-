"use client";
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useState } from "react";
import { adminApi, isAdminApiError, type KioskErrorClass, type KioskErrorFilters, type KioskErrorList, type KioskLimitReset } from "@/lib/adminApi";
import { errorText, translateOr, useI18n, type MessageKey } from "@/onprem/i18n";
import { useAdminSession } from "@/onprem/session";

/**
 * "Kiosk hataları" (owner request): every error a booth met, under the short reference code the patient's
 * calm screen shows (`/admin/v1/kiosk-errors`). Search by code, filters by class, kiosk and time window; the
 * kiosks the lookup limit held, with "Bu kiosk için sınırı sıfırla" for `platform_operator` (audited by the
 * API; the limit itself stays). No record holds a TC number, an answer or patient text.
 *
 * A self-contained screen on the panel's tokens: it moves into the redesigned shell as it is.
 * Address: `/kiosk-hatalari/?q=…&class=…&kiosk=…&window=1h|24h|7d|30d&offset=…`.
 */
const FILTERS = ["q", "class", "kiosk", "window"] as const;
export const KIOSK_ERROR_CLASSES: ReadonlyArray<KioskErrorClass> = ["rate_limited", "lookup_failed", "start_failed", "network", "server", "client"];
const WINDOWS = ["1h", "24h", "7d", "30d"] as const;
const RESETTERS = ["platform_operator"];
const PAGE = "/kiosk-hatalari/";

const when = (iso: string, lang: string) =>
  new Date(iso).toLocaleString(lang === "en" ? "en-GB" : "tr-TR", { timeZone: "Europe/Istanbul", dateStyle: "short", timeStyle: "medium" });

export function KioskErrorsScreen() {
  const params = useSearchParams();
  const { t, lang } = useI18n();
  const session = useAdminSession();
  const ids = useId();
  const filters: KioskErrorFilters = {};
  for (const name of FILTERS) {
    const v = params.get(name);
    if (v) filters[name] = v;
  }
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);
  const key = JSON.stringify([filters, offset]);
  const [state, setState] = useState<{ status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: KioskErrorList }>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Record<string, KioskLimitReset>>({});
  useEffect(() => {
    const ctrl = new AbortController();
    adminApi.kioskErrors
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
  const canReset = session.can(...RESETTERS);

  const reset = async (kiosk: string) => {
    setBusy(kiosk);
    setError(null);
    try {
      const r = await adminApi.kioskErrors.resetLimit(kiosk);
      setDone((d) => ({ ...d, [kiosk]: r }));
      setState((s) => (s.status === "ready" ? { status: "ready", data: { ...s.data, rate_limits: s.data.rate_limits.map((x) => (x.kiosk === kiosk ? { ...x, wait_s: 0 } : x)) } } : s));
    } catch (e) {
      setError(errorText(t, lang, e));
    } finally {
      setBusy(null);
    }
  };
  const className = (c: string) => translateOr(lang, `kioskErrors.class.${c}`, c);
  const more = () => {
    const q = new URLSearchParams(Object.entries(filters) as Array<[string, string]>);
    if (state.status === "ready") q.set("offset", String(state.data.offset + state.data.limit));
    return `${PAGE}?${q.toString()}`;
  };

  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("kioskErrors.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("kioskErrors.intro")}</p>
        <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-fh`}>
          <h2 className="onp-group__title" id={`${ids}-fh`}>
            {t("traces.filters")}
          </h2>
          <form className="ops-form onp-filters" method="get" action={PAGE} role="search">
            <div className="onp-filters__grid">
              <div>
                <label>
                  <span>{t("kioskErrors.search")}</span>
                  <input type="search" name="q" defaultValue={filters.q ?? ""} placeholder="B-7K3Q" autoComplete="off" spellCheck={false} aria-describedby={`${ids}-qh`} />
                </label>
                <small id={`${ids}-qh`} className="onp-audit">
                  {t("kioskErrors.search.hint")}
                </small>
              </div>
              <label>
                <span>{t("kioskErrors.filter.class")}</span>
                <select name="class" defaultValue={filters.class ?? ""}>
                  <option value="">{t("traces.filter.any")}</option>
                  {KIOSK_ERROR_CLASSES.map((c) => (
                    <option key={c} value={c}>
                      {className(c)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>{t("kioskErrors.filter.kiosk")}</span>
                <select name="kiosk" defaultValue={filters.kiosk ?? ""}>
                  <option value="">{t("traces.filter.any")}</option>
                  {filters.kiosk && state.status === "ready" && !state.data.kiosks.some((k) => k.kiosk === filters.kiosk) ? <option value={filters.kiosk}>{filters.kiosk}</option> : null}
                  {state.status === "ready"
                    ? state.data.kiosks.map((k) => (
                        <option key={k.kiosk} value={k.kiosk}>
                          {k.kiosk_label} ({k.count})
                        </option>
                      ))
                    : null}
                </select>
              </label>
              <label>
                <span>{t("kioskErrors.filter.window")}</span>
                <select name="window" defaultValue={filters.window ?? "24h"}>
                  {WINDOWS.map((w) => (
                    <option key={w} value={w}>
                      {t(`kioskErrors.window.${w}` as MessageKey)}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="ops-actions">
              <button type="submit" className="ops-btn ops-btn--primary ops-btn--md">
                {t("traces.filter.apply")}
              </button>
              <a className="onp-link" href={PAGE}>
                {t("traces.filter.clear")}
              </a>
            </div>
          </form>
        </Card>
        {error ? <InlineError title={t("kioskErrors.title")} reason={error} /> : null}
        {state.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {state.status === "error" ? <InlineError title={t("kioskErrors.title")} reason={state.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {state.status === "ready" ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-lh`}>
            <h2 className="onp-group__title" id={`${ids}-lh`}>
              {t("kioskErrors.limits.title")}
            </h2>
            <p className="onp-audit">{t("kioskErrors.limits.intro")}</p>
            {state.data.rate_limits.length === 0 ? (
              <p className="onp-notice" role="status">
                {t("kioskErrors.limits.none")}
              </p>
            ) : (
              <ul className="onp-limits">
                {state.data.rate_limits.map((k) => (
                  <li key={k.kiosk} data-kiosk={k.kiosk}>
                    <span className="onp-limits__who">{k.kiosk_label}</span>
                    <span className="onp-limits__meta">{t("kioskErrors.limits.hits", { n: k.hits, at: when(k.last_at, lang) })}</span>
                    <span className={k.wait_s > 0 ? "onp-trace-chip onp-trace-chip--warn" : "onp-trace-chip"}>{k.wait_s > 0 ? t("kioskErrors.limits.held", { s: k.wait_s }) : t("kioskErrors.limits.free")}</span>
                    {done[k.kiosk] ? (
                      <span className="onp-limits__meta" role="status">
                        {t("kioskErrors.limits.resetDone", { who: done[k.kiosk]!.reset_by, at: when(done[k.kiosk]!.reset_at, lang) })}
                      </span>
                    ) : null}
                    {canReset ? (
                      <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" disabled={busy === k.kiosk} aria-busy={busy === k.kiosk} onClick={() => void reset(k.kiosk)}>
                        {t("kioskErrors.limits.reset")}
                      </button>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
            {!canReset && state.data.rate_limits.length > 0 ? <p className="onp-audit">{t("kioskErrors.limits.operatorOnly")}</p> : null}
          </Card>
        ) : null}
        {state.status === "ready" && state.data.items.length === 0 ? (
          <p className="onp-notice" role="status">
            {t("kioskErrors.empty")}
          </p>
        ) : null}
        {state.status === "ready" && state.data.items.length > 0 ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-th`}>
            <h2 className="onp-group__title" id={`${ids}-th`}>
              {t("kioskErrors.title")}
            </h2>
            <p className="onp-audit">
              {t("kioskErrors.counts", { n: state.data.total })} ·{" "}
              {KIOSK_ERROR_CLASSES.filter((c) => state.data.counts[c])
                .map((c) => `${className(c)}: ${state.data.counts[c]}`)
                .join(" · ")}
            </p>
            <div className="ops-table-scroll" tabIndex={0} role="region" aria-labelledby={`${ids}-th`}>
              <table className="ops-table" aria-label={t("kioskErrors.title")}>
                <thead>
                  <tr>
                    {(["reference", "at", "kiosk", "class", "endpoint", "correlation"] as const).map((c) => (
                      <th key={c} scope="col">
                        {t(`kioskErrors.col.${c}` as MessageKey)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {state.data.items.map((r) => (
                    <tr key={r.id} data-reference={r.reference}>
                      <td>
                        <span className="onp-ref">{r.reference}</span>
                      </td>
                      <td>{when(r.at, lang)}</td>
                      <td>
                        <a className="onp-link" href={`${PAGE}?${new URLSearchParams({ kiosk: r.kiosk, window: filters.window ?? "24h" }).toString()}`}>
                          {r.kiosk_label}
                        </a>
                      </td>
                      <td>
                        {className(r.error_class)}
                        {r.source === "booth" ? <small> · {t("kioskErrors.source.booth")}</small> : null}
                      </td>
                      <td>
                        <code>
                          {r.method} {r.endpoint}
                        </code>
                        <small>
                          {" "}
                          · {r.code}
                          {r.status ? ` · ${r.status}` : ""}
                        </small>
                      </td>
                      <td>
                        <code>{r.correlation_id}</code>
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
