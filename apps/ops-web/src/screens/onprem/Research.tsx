"use client";
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { useSearchParams } from "next/navigation";
import { useEffect, useId, useState } from "react";
import { adminApi, isAdminApiError, type ReadalongSummary, type ResearchDetail, type ResearchList, type ResearchSelection, type ResearchSummary } from "@/lib/adminApi";
import { errorText, useI18n } from "@/onprem/i18n";
import { shortId } from "@/onprem/recordsModel";
import { VisitFilterBar } from "@/onprem/visitFilter";

/**
 * The pod's research read-aloud recordings (`/admin/v1/research`, RB-37), for `platform_operator` only.
 * The list names a record by its random research id and date; one record opens with each sentence the
 * patient read aloud and a player for its audio (the patient's own voice, owner decision 96). Records can be
 * ticked, or a date range given, and downloaded as one zip (decision 55). The API audits every opening,
 * playback and download; nothing here changes or deletes a record (retention and the withdrawal code do).
 *
 * Addresses: `/arastirma/` for the list and `/arastirma/?id=<research id>` for one record.
 */
export function PodResearchScreen() {
  const id = useSearchParams().get("id");
  return id ? <ResearchRecord id={id} /> : <ResearchRecords />;
}

type Loaded<T> = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: T };

function useLoaded<T>(load: (signal: AbortSignal) => Promise<T>, key: string): [Loaded<T>, () => void] {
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
  return [state, () => (setState({ status: "loading" }), setAttempt((n) => n + 1))];
}

function Retention({ days }: { days: number | null }) {
  const { t } = useI18n();
  return <p className="onp-audit">{days === null ? t("research.retentionOff") : t("research.retention", { days })}</p>;
}

/** Ticked records or a date range, saved as one zip through a page-local object URL. */
function BatchDownload({ selected, range }: { selected: string[]; range: { from: string; to: string } }) {
  const { t, lang } = useI18n();
  const ids = useId();
  // The shared filter of the Görüşmeler group sets the range to download.
  const [from, setFrom] = useState(range.from);
  const [to, setTo] = useState(range.to);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async (selection: ResearchSelection) => {
    setBusy(true);
    setError(null);
    try {
      const blob = await adminApi.research.download(selection);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `arastirma-${new Date().toISOString().slice(0, 10)}.zip`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (e) {
      setError(errorText(t, lang, e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-dl`}>
      <h2 className="onp-group__title" id={`${ids}-dl`}>
        {t("research.download.title")}
      </h2>
      <p className="onp-audit">{t("research.download.note")}</p>
      <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" disabled={busy || selected.length === 0} onClick={() => void save({ research_ids: selected })}>
        {t("research.download.selected", { n: selected.length })}
      </button>
      <label htmlFor={`${ids}-from`}>{t("research.download.from")}</label>
      <input id={`${ids}-from`} type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
      <label htmlFor={`${ids}-to`}>{t("research.download.to")}</label>
      <input id={`${ids}-to`} type="date" value={to} onChange={(e) => setTo(e.target.value)} />
      <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" disabled={busy || !from || !to} onClick={() => void save({ from, to })}>
        {t("research.download.range")}
      </button>
      {error ? <InlineError title={t("research.download.title")} reason={error} /> : null}
    </Card>
  );
}

const pct = (v: number | null) => (v === null ? "—" : `${Math.round(v * 100)} %`);
const secs = (ms: number | null) => (ms === null ? "—" : `${(ms / 1000).toFixed(1)} s`);
const num = (v: number | null) => (v === null ? "—" : v.toFixed(2));

/**
 * The read-along's research reading data (`GET /research/readalong`, migration 0033): per spoken line the
 * average time a full reading took, replays and "read again from here" taps per reading, the share that
 * stopped before the end (drop-off), the share that scrolled ahead of the voice, and where the letter timing
 * came from; plus every reading as a CSV file. The API audits both.
 */
function ReadingData() {
  const { t, lang } = useI18n();
  const ids = useId();
  const [load, retry] = useLoaded<ReadalongSummary>((signal) => adminApi.research.readalong(signal), "readalong");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const csv = async () => {
    setBusy(true);
    setError(null);
    try {
      const url = URL.createObjectURL(await adminApi.research.readalongCsv());
      const a = document.createElement("a");
      a.href = url;
      a.download = `okuma-verisi-${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (e) {
      setError(errorText(t, lang, e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-ra`} data-testid="readalong">
      <h2 className="onp-group__title" id={`${ids}-ra`}>
        {t("research.readalong.title")}
      </h2>
      <p className="onp-audit">{t("research.readalong.intro")}</p>
      {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
      {load.status === "error" ? <InlineError title={t("research.readalong.title")} reason={load.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
      {load.status === "ready" && load.data.readings === 0 ? (
        <p className="onp-notice" role="status">
          {t("research.readalong.empty")}
        </p>
      ) : null}
      {load.status === "ready" && load.data.readings > 0 ? (
        <>
          <p>{t("research.readalong.totals", { readings: load.data.readings, participants: load.data.participants, dropOff: pct(load.data.drop_off) })}</p>
          <div className="ops-table-scroll" tabIndex={0} role="region" aria-labelledby={`${ids}-ra`}>
            <table className="ops-table">
              <thead>
                <tr>
                  <th scope="col">{t("research.readalong.col.line")}</th>
                  <th scope="col">{t("research.readalong.col.screen")}</th>
                  <th scope="col" className="num">
                    {t("research.readalong.col.readings")}
                  </th>
                  <th scope="col" className="num">
                    {t("research.readalong.col.readTime")}
                  </th>
                  <th scope="col" className="num">
                    {t("research.readalong.col.replays")}
                  </th>
                  <th scope="col" className="num">
                    {t("research.readalong.col.fromHere")}
                  </th>
                  <th scope="col" className="num">
                    {t("research.readalong.col.dropOff")}
                  </th>
                  <th scope="col" className="num">
                    {t("research.readalong.col.scrolledAhead")}
                  </th>
                  <th scope="col">{t("research.readalong.col.sources")}</th>
                </tr>
              </thead>
              <tbody>
                {load.data.lines.map((l) => (
                  <tr key={`${l.screen}|${l.wording_id ?? ""}|${l.text_sha256 ?? ""}`}>
                    <td>
                      {l.wording_id ?? "—"}
                      {l.text_sha256 ? <span className="onp-audit"> · {l.text_sha256.slice(0, 12)}</span> : null}
                    </td>
                    <td>{l.screen}</td>
                    <td className="num">{l.readings}</td>
                    <td className="num">{secs(l.avg_read_ms)}</td>
                    <td className="num">{num(l.replays_per_reading)}</td>
                    <td className="num">{num(l.from_here_per_reading)}</td>
                    <td className="num">{pct(l.drop_off)}</td>
                    <td className="num">{pct(l.scrolled_ahead)}</td>
                    <td>{`${l.sources.provider} / ${l.sources.forced} / ${l.sources.estimated} / ${l.sources.none}`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
      <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" disabled={busy || load.status !== "ready" || load.data.readings === 0} onClick={() => void csv()}>
        {t("research.readalong.csv")}
      </button>
      {error ? <InlineError title={t("research.readalong.csv")} reason={error} /> : null}
    </Card>
  );
}

function ResearchRecords() {
  const { t } = useI18n();
  const ids = useId();
  const [selected, setSelected] = useState<string[]>([]);
  const toggle = (rid: string) => setSelected((s) => (s.includes(rid) ? s.filter((x) => x !== rid) : [...s, rid]));
  const params = useSearchParams();
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);
  const range = { from: params.get("from") ?? "", to: params.get("to") ?? "" };
  const [load, retry] = useLoaded<ResearchList>((signal) => adminApi.research.list(offset, signal), String(offset));
  /** The rows of this page within the shared range (the list itself is paged by the API, newest first). */
  const inRange = (r: ResearchSummary) => (!range.from || r.created_at.slice(0, 10) >= range.from) && (!range.to || r.created_at.slice(0, 10) <= range.to);
  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("research.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("research.intro")}</p>
        <VisitFilterBar action="/arastirma/" from={range.from} to={range.to} />
        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("research.title")} reason={load.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {load.status === "ready" ? (
          <>
            <Retention days={load.data.retention_days} />
            <BatchDownload key={`${range.from}:${range.to}`} selected={selected} range={range} />
            <ReadingData />
            {load.data.items.length === 0 ? (
              <p className="onp-notice" role="status">
                {t("research.empty")}
              </p>
            ) : (
              <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-th`}>
                <h2 className="onp-group__title" id={`${ids}-th`}>
                  {t("research.title")}
                </h2>
                <div className="ops-table-scroll" tabIndex={0} role="region" aria-labelledby={`${ids}-th`}>
                  <table className="ops-table">
                    <thead>
                      <tr>
                        <th scope="col">
                          <span className="ov-sr-only">{t("research.download.title")}</span>
                        </th>
                        <th scope="col">{t("research.col.id")}</th>
                        <th scope="col">{t("research.col.date")}</th>
                        <th scope="col">{t("research.col.language")}</th>
                        <th scope="col" className="num">
                          {t("research.col.chunks")}
                        </th>
                        <th scope="col">{t("research.col.deleteAfter")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {load.data.items.filter(inRange).map((r) => (
                        <tr key={r.research_id}>
                          <td>
                            <input
                              type="checkbox"
                              checked={selected.includes(r.research_id)}
                              onChange={() => toggle(r.research_id)}
                              aria-label={t("research.select", { id: shortId(r.research_id) })}
                            />
                          </td>
                          <td>
                            <a className="onp-link" href={`/arastirma/?id=${encodeURIComponent(r.research_id)}`} aria-label={`${t("research.open")} ${shortId(r.research_id)}`}>
                              {shortId(r.research_id)}
                            </a>
                          </td>
                          <td>{r.created_at}</td>
                          <td>{r.language}</td>
                          <td className="num">{r.chunks}</td>
                          <td>{r.delete_after ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {load.data.offset + load.data.items.length < load.data.total ? (
                  <a className="onp-link" href={`/arastirma/?offset=${load.data.offset + load.data.limit}`}>
                    {t("research.more")}
                  </a>
                ) : null}
              </Card>
            )}
          </>
        ) : null}
      </div>
    </>
  );
}

function ResearchRecord({ id }: { id: string }) {
  const { t } = useI18n();
  const [load, retry] = useLoaded<ResearchDetail>((signal) => adminApi.research.open(id, signal), id);
  return (
    <>
      <PageHeader className="ops-header" module="ops" title={`${t("research.title")} · ${shortId(id)}`} />
      <div className="onp-page">
        <a className="onp-link" href="/arastirma/">
          {t("research.back")}
        </a>
        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("research.title")} reason={load.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {load.status === "ready" ? (
          <Card as="section" className="ops-card glass-thick">
            <p className="onp-audit">
              {load.data.created_at} · {load.data.language}
              {load.data.delete_after ? ` · ${t("research.col.deleteAfter")}: ${load.data.delete_after}` : ""}
            </p>
            <ol className="onp-research">
              {load.data.chunks.map((c) => (
                <li key={c.n} aria-label={t("research.chunk", { n: c.n })}>
                  <p>{c.text ?? t("research.noText")}</p>
                  {c.audio ? <Player researchId={load.data.research_id} n={c.n} /> : <p className="onp-audit">{t("research.noAudio")}</p>}
                </li>
              ))}
            </ol>
          </Card>
        ) : null}
      </div>
    </>
  );
}

/** The audio is fetched only when asked for (each playback is audited) and kept as a page-local object URL. */
function Player({ researchId, n }: { researchId: string; n: number }) {
  const { t, lang } = useI18n();
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url]);
  const play = async () => {
    setError(null);
    try {
      const blob = await adminApi.research.audio(researchId, n);
      setUrl(URL.createObjectURL(blob));
    } catch (e) {
      setError(errorText(t, lang, e));
    }
  };
  if (url) return <audio controls autoPlay src={url} aria-label={t("research.chunk", { n })} />;
  return (
    <>
      <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" onClick={() => void play()}>
        {t("research.play")}
      </button>
      {error ? <InlineError title={t("research.play")} reason={error} /> : null}
    </>
  );
}
