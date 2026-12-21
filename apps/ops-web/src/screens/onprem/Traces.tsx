"use client";
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useState } from "react";
import { adminApi, isAdminApiError, type Latency, type TraceDetail, type TraceEvent, type TraceFilters, type TraceList, type TraceStats, type TraceTop } from "@/lib/adminApi";
import { errorText, translateOr, useI18n, type MessageKey } from "@/onprem/i18n";
import { shortId } from "@/onprem/recordsModel";

/**
 * Anonymised conversation traces (`/admin/v1/traces`, RB-50), for `platform_operator` only. The list
 * names a trace by its random id and day, with what went wrong in it (unread replies, re-asks, premise
 * denials, model errors); a summary names the questions most often unread or re-asked; one trace opens
 * as the conversation's flow: each question with the patient's de-identified reply and how it was read.
 * The filtered traces download as one JSON Lines file. The API audits every opening and download.
 *
 * Addresses: `/izler/?from=…&to=…&department=…&red=…&unread=1&…&offset=…` for the list (a plain GET form)
 * and `/izler/?id=<trace id>` for one trace.
 */
export function TracesScreen() {
  const params = useSearchParams();
  const id = params.get("id");
  return id ? <TraceView id={id} /> : <TraceListView params={params} />;
}

type Loaded<T> = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: T };

function useLoad<T>(load: (signal: AbortSignal) => Promise<T>, key: string): [Loaded<T>, () => void] {
  const { t, lang } = useI18n();
  const [state, setState] = useState<Loaded<T>>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    load(ctrl.signal)
      .then((data) => setState({ status: "ready", data }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        if (isAdminApiError(e) && e.status === 401) return; // on the way to the sign-in page
        setState({ status: "error", text: errorText(t, lang, e) });
      });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, attempt]);
  const retry = useCallback(() => {
    setState({ status: "loading" });
    setAttempt((n) => n + 1);
  }, []);
  return [state, retry];
}

const FILTERS = ["from", "to", "department", "red", "unread", "reasks", "premise_denials", "model_errors"] as const;
const FLAGS = ["unread", "reasks", "premise_denials", "model_errors"] as const;

function filtersOf(params: URLSearchParams): TraceFilters {
  const out: TraceFilters = {};
  for (const name of FILTERS) {
    const v = params.get(name);
    if (v) out[name] = v;
  }
  return out;
}

// --- list ----------------------------------------------------------------------------------------------

function TraceListView({ params }: { params: URLSearchParams }) {
  const { t } = useI18n();
  const ids = useId();
  const filters = filtersOf(params);
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);
  const key = JSON.stringify([filters, offset]);
  const [load, retry] = useLoad<TraceList>((signal) => adminApi.traces.list({ ...filters, offset }, signal), key);
  const [stats] = useLoad<TraceStats>((signal) => adminApi.traces.summary(filters, signal), JSON.stringify(filters));
  const more = () => {
    const q = new URLSearchParams(Object.entries(filters) as Array<[string, string]>);
    if (load.status === "ready") q.set("offset", String(load.data.offset + load.data.limit));
    return `/izler/?${q.toString()}`;
  };
  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("traces.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("traces.intro")}</p>
        {load.status === "ready" && !load.data.enabled ? (
          <p className="onp-notice" role="status">
            {t("traces.off")}
          </p>
        ) : null}
        {load.status === "ready" && load.data.retention_days !== null ? <p className="onp-audit">{t("traces.retention", { days: load.data.retention_days })}</p> : null}
        <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-fh`}>
          <h2 className="onp-group__title" id={`${ids}-fh`}>
            {t("traces.filters")}
          </h2>
          <form key={load.status} className="ops-form onp-filters" method="get" action="/izler/">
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
                <select name="department" defaultValue={filters.department ?? ""}>
                  <option value="">{t("traces.filter.any")}</option>
                  {(load.status === "ready" ? load.data.departments : []).map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>{t("traces.filter.red")}</span>
                <select name="red" defaultValue={filters.red ?? ""}>
                  <option value="">{t("traces.filter.any")}</option>
                  <option value="true">{t("traces.yes")}</option>
                  <option value="false">{t("traces.no")}</option>
                </select>
              </label>
            </div>
            <div className="onp-trace-flags">
              {FLAGS.map((f) => (
                <label key={f} className="onp-trace-flag">
                  <input type="checkbox" name={f} value="1" defaultChecked={filters[f] === "1"} />
                  <span>{t(`traces.filter.${f}` as MessageKey)}</span>
                </label>
              ))}
            </div>
            <div className="ops-actions">
              <button type="submit" className="ov-btn ov-btn--primary ov-btn--md ops-primary">
                {t("traces.filter.apply")}
              </button>
              <a className="onp-link" href="/izler/">
                {t("traces.filter.clear")}
              </a>
            </div>
          </form>
        </Card>
        {stats.status === "ready" ? <Summary stats={stats.data} /> : null}
        <LatencyCard from={filters.from} to={filters.to} />
        <Export filters={filters} />
        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("traces.title")} reason={load.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {load.status === "ready" && load.data.items.length === 0 ? (
          <p className="onp-notice" role="status">
            {t("traces.empty")}
          </p>
        ) : null}
        {load.status === "ready" && load.data.items.length > 0 ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-th`}>
            <h2 className="onp-group__title" id={`${ids}-th`}>
              {t("traces.title")}
            </h2>
            <div className="ops-table-scroll" tabIndex={0} role="region" aria-labelledby={`${ids}-th`}>
              <table className="ops-table" aria-label={t("traces.title")}>
                <thead>
                  <tr>
                    <th scope="col">{t("traces.col.id")}</th>
                    <th scope="col">{t("traces.col.date")}</th>
                    <th scope="col">{t("traces.col.department")}</th>
                    <th scope="col">{t("traces.col.red")}</th>
                    <th scope="col" className="num">
                      {t("traces.col.questions")}
                    </th>
                    <th scope="col" className="num">
                      {t("traces.col.unread")}
                    </th>
                    <th scope="col" className="num">
                      {t("traces.col.reasks")}
                    </th>
                    <th scope="col" className="num">
                      {t("traces.col.premise")}
                    </th>
                    <th scope="col" className="num">
                      {t("traces.col.modelErrors")}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {load.data.items.map((r) => (
                    <tr key={r.trace_id}>
                      <td>
                        <a className="onp-link" href={`/izler/?id=${encodeURIComponent(r.trace_id)}`} aria-label={`${t("traces.open")} ${shortId(r.trace_id)}`}>
                          {shortId(r.trace_id)}
                        </a>
                        {r.open ? <span className="onp-trace-chip"> {t("traces.live")}</span> : null}
                      </td>
                      <td>{r.started_on}</td>
                      <td>{r.department ?? "—"}</td>
                      <td>{r.red ? <span className="onp-trace-chip onp-trace-chip--red">{t("traces.yes")}</span> : t("traces.no")}</td>
                      <td className="num">{r.questions}</td>
                      <td className="num">{r.unread}</td>
                      <td className="num">{r.reasks}</td>
                      <td className="num">{r.premise_denials}</td>
                      <td className="num">{r.model_errors}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {load.data.offset + load.data.items.length < load.data.total ? (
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

function Top({ title, rows }: { title: string; rows: TraceTop }) {
  const { t } = useI18n();
  return (
    <div className="onp-trace-top">
      <h3>{title}</h3>
      {rows.length === 0 ? (
        <p className="onp-audit">{t("traces.summary.none")}</p>
      ) : (
        <ol>
          {rows.map((r) => (
            <li key={r.item_id}>
              <code>{r.item_id}</code> <span className="onp-trace-chip">{r.n}</span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function Summary({ stats }: { stats: TraceStats }) {
  const { t } = useI18n();
  const ids = useId();
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-sh`}>
      <h2 className="onp-group__title" id={`${ids}-sh`}>
        {t("traces.summary.title")}
      </h2>
      <p className="onp-audit">{t("traces.summary.traces", { n: stats.traces, red: stats.red })}</p>
      <div className="onp-trace-tops">
        <Top title={t("traces.summary.unread")} rows={stats.most_unread} />
        <Top title={t("traces.summary.reasked")} rows={stats.most_reasked} />
        <Top title={t("traces.summary.premise")} rows={stats.most_premise_denied} />
      </div>
    </Card>
  );
}

/** RB-57: p50 / p95 per day and route over the list's days (default the last 14), and the slowest lines. */
function LatencyCard({ from, to }: { from?: string; to?: string }) {
  const { t, lang } = useI18n();
  const ids = useId();
  const [load] = useLoad<Latency>((signal) => adminApi.traces.latency({ from, to }, signal), `${from ?? ""}|${to ?? ""}`);
  const route = (r: string) => (r.startsWith("model:") ? r : translateOr(lang, `latency.route.${r}`, r));
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-lt`}>
      <h2 className="onp-group__title" id={`${ids}-lt`}>
        {t("latency.title")}
      </h2>
      <p className="onp-audit">{t("latency.intro")}</p>
      {load.status === "ready" && load.data.days.length === 0 ? <p className="onp-notice">{t("latency.empty")}</p> : null}
      {load.status === "ready" && load.data.days.length > 0 ? (
        <>
          <div className="ops-table-scroll" tabIndex={0} role="region" aria-labelledby={`${ids}-lt`}>
            <table className="ops-table" aria-label={t("latency.title")}>
              <thead>
                <tr>
                  <th scope="col">{t("latency.col.day")}</th>
                  <th scope="col">{t("latency.col.route")}</th>
                  <th scope="col" className="num">
                    {t("latency.col.n")}
                  </th>
                  <th scope="col" className="num">
                    {t("latency.col.p50")}
                  </th>
                  <th scope="col" className="num">
                    {t("latency.col.p95")}
                  </th>
                  <th scope="col" className="num">
                    {t("latency.col.max")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {load.data.days.map((d) => (
                  <tr key={`${d.day}-${d.route}`}>
                    <td>{d.day}</td>
                    <td>{route(d.route)}</td>
                    <td className="num">{d.n}</td>
                    <td className="num">{d.p50}</td>
                    <td className="num">{d.p95}</td>
                    <td className="num">{d.max}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h3 className="onp-trace-subtitle">{t("latency.slowest")}</h3>
          <ol className="onp-trace-slow" aria-label={t("latency.slowest")}>
            {load.data.slowest.map((x, n) => (
              <li key={`${x.trace_id}-${n}`}>
                <span className="onp-trace-chip">{x.ms} ms</span> {route(x.route)} · <code>{x.item_id ?? "—"}</code>
                {x.speaker ? ` · ${speakerName(x.speaker)}` : ""} · {x.day} ·{" "}
                <a className="onp-link" href={`/izler/?id=${encodeURIComponent(x.trace_id)}`}>
                  {shortId(x.trace_id)}
                </a>
              </li>
            ))}
          </ol>
        </>
      ) : null}
    </Card>
  );
}

/** The filtered traces as one JSONL file, saved through a page-local object URL. */
function Export({ filters }: { filters: TraceFilters }) {
  const { t, lang } = useI18n();
  const ids = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const blob = await adminApi.traces.export(filters);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `gorusme-izleri-${new Date().toISOString().slice(0, 10)}.jsonl`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (e) {
      setError(errorText(t, lang, e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-ex`}>
      <h2 className="onp-group__title" id={`${ids}-ex`}>
        {t("traces.export.title")}
      </h2>
      <p className="onp-audit">{t("traces.export.note")}</p>
      <button type="button" className="ov-btn ov-btn--secondary ov-btn--sm" disabled={busy} onClick={() => void save()}>
        {t("traces.export.button")}
      </button>
      {error ? <InlineError title={t("traces.export.title")} reason={error} /> : null}
    </Card>
  );
}

// --- one trace -------------------------------------------------------------------------------------------

/** The events in turns: a question (or prompt, or check) with what followed it until the next one. */
export function turnsOf(events: TraceEvent[]): Array<{ head: TraceEvent | null; rest: TraceEvent[] }> {
  const turns: Array<{ head: TraceEvent | null; rest: TraceEvent[] }> = [{ head: null, rest: [] }];
  for (const e of events) {
    if (e.kind === "question" || e.kind === "prompt" || e.kind === "premise_check") turns.push({ head: e, rest: [] });
    else turns[turns.length - 1]!.rest.push(e);
  }
  return turns.filter((turn) => turn.head || turn.rest.length);
}

const str = (v: unknown) => (typeof v === "string" ? v : v === null || v === undefined ? "" : JSON.stringify(v));
const seconds = (ms: number) => `${(ms / 1000).toFixed(1)} s`;
/** Viva, Vida and Vela are the booth's characters (owner decisions 103, 104). */
const speakerName = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function Flags({ data }: { data: Record<string, unknown> }) {
  const { t } = useI18n();
  const flags: Array<[string, MessageKey, string]> = [
    ["unread", "traces.flag.unread", "onp-trace-chip--warn"],
    ["reask", "traces.flag.reask", "onp-trace-chip--warn"],
    ["premise_denied", "traces.flag.premise", "onp-trace-chip--warn"],
    ["needs_check", "traces.flag.needsCheck", ""],
    ["unsure", "traces.flag.unsure", ""],
    ["skipped", "traces.flag.skipped", ""],
  ];
  const on = flags.filter(([k]) => data[k] === true);
  if (!on.length) return null;
  return (
    <span className="onp-trace-flagset">
      {on.map(([k, label, tone]) => (
        <span key={k} className={`onp-trace-chip ${tone}`}>
          {t(label)}
        </span>
      ))}
    </span>
  );
}

function EventLine({ e }: { e: TraceEvent }) {
  const { t, lang } = useI18n();
  const d = e.data;
  const time = <span className="onp-trace-time">{seconds(e.t_ms)}</span>;
  if (e.kind === "reply" || e.kind === "side_question") {
    const candidates = Array.isArray(d.candidates) ? (d.candidates as Array<{ value: unknown; confidence?: string }>) : [];
    const values = candidates.map((c) => `${str(c.value)}${c.confidence ? ` (${c.confidence})` : ""}`).join(", ");
    return (
      <li className="onp-trace-reply" aria-label={t(`traces.kind.${e.kind}` as MessageKey)}>
        <p className="onp-trace-who">
          {e.item_id === "narrative" ? t("traces.story") : t("traces.patient")} · {t(`traces.kind.${e.kind}` as MessageKey)} {time}
        </p>
        <blockquote>{str(d.text) || t("traces.noText")}</blockquote>
        <p className="onp-trace-meta">
          {values ? t("traces.reading", { values }) : null}
          {d.intent ? ` · ${str(d.intent)}` : ""}
          {d.topic ? ` · ${str(d.topic)}` : ""}
          {d.source ? ` · ${str(d.source)}` : ""} <Flags data={d} />
        </p>
      </li>
    );
  }
  if (e.kind === "answer") {
    const text = d.recorded === "facts" ? t("traces.facts", { count: Number(d.count ?? 0), items: (Array.isArray(d.items) ? d.items : []).join(", ") || "—" }) : `${e.item_id ?? ""}: ${str(d.value)}`;
    return (
      <li className="onp-trace-answer">
        <span className="onp-trace-kind">{t("traces.kind.answer")}</span> {text} <Flags data={d} /> {time}
      </li>
    );
  }
  if (e.kind === "model_call") {
    const text = d.ok
      ? t("traces.model", { lane: str(d.lane), ms: Number(d.latency_ms ?? 0), verdict: str(d.verdict) || "—" })
      : t("traces.model.failed", { lane: str(d.lane), outcome: str(d.outcome) || "—" });
    const bad = !d.ok || d.verdict === "invalid" || d.verdict === "refused";
    return (
      <li className={`onp-trace-model${bad ? " onp-trace-model--bad" : ""}`}>
        <span className="onp-trace-kind">{t("traces.kind.model_call")}</span> {text} {time}
      </li>
    );
  }
  const label = translateOr(lang, `traces.kind.${e.kind}`, e.kind);
  const detail = e.kind === "screen" ? str(d.screen) : e.kind === "end" ? str(d.reason) : e.kind === "red" ? str(d.screen) : "";
  return (
    <li className={`onp-trace-mark onp-trace-mark--${e.kind}`}>
      <span className="onp-trace-kind">{label}</span> {detail} {time}
    </li>
  );
}

function Turn({ head, rest }: { head: TraceEvent | null; rest: TraceEvent[] }) {
  const { t } = useI18n();
  return (
    <li className="onp-trace-turn">
      {head ? (
        <div className={`onp-trace-ask onp-trace-ask--${head.speaker ?? "none"}`}>
          <p className="onp-trace-who">
            {head.speaker ? `${speakerName(head.speaker)} · ` : ""}
            {t(`traces.kind.${head.kind}` as MessageKey)} · <code>{head.item_id}</code> <span className="onp-trace-time">{seconds(head.t_ms)}</span>
          </p>
          <p className="onp-trace-text">{str(head.data.text) || t("traces.noText")}</p>
        </div>
      ) : null}
      {rest.length ? (
        <ul className="onp-trace-after">
          {rest.map((e) => (
            <EventLine key={e.seq} e={e} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

function TraceView({ id }: { id: string }) {
  const { t } = useI18n();
  const [load, retry] = useLoad<TraceDetail>((signal) => adminApi.traces.open(id, signal), id);
  return (
    <>
      <PageHeader className="ops-header" module="ops" title={`${t("traces.title")} · ${shortId(id)}`} />
      <div className="onp-page">
        <a className="onp-link" href="/izler/">
          {t("traces.back")}
        </a>
        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("traces.title")} reason={load.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {load.status === "ready" ? (
          <Card as="section" className="ops-card glass-thick" aria-label={t("traces.timeline")}>
            <p className="onp-audit">
              {load.data.started_on} · {load.data.department ?? "—"} · {load.data.language}
              {load.data.red ? ` · ${t("traces.kind.red")}` : ""}
              {load.data.open ? ` · ${t("traces.live")}` : ""}
            </p>
            <p className="onp-trace-counts">
              {t("traces.counts", {
                questions: load.data.questions,
                replies: load.data.replies,
                unread: load.data.unread,
                reasks: load.data.reasks,
                model_calls: load.data.model_calls,
                model_errors: load.data.model_errors,
              })}
            </p>
            <ol className="onp-trace">
              {turnsOf(load.data.events).map((turn, n) => (
                <Turn key={turn.head?.seq ?? `pre-${n}`} head={turn.head} rest={turn.rest} />
              ))}
            </ol>
          </Card>
        ) : null}
      </div>
    </>
  );
}
