"use client";
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { useSearchParams } from "next/navigation";
import { useEffect, useId, useState } from "react";
import { adminApi, isAdminApiError, type ResearchDetail, type ResearchList } from "@/lib/adminApi";
import { errorText, useI18n } from "@/onprem/i18n";
import { shortId } from "@/onprem/recordsModel";

/**
 * The pod's research read-aloud recordings (`/admin/v1/research`, RB-37), for `platform_operator` only.
 * The list names a record by its random research id and date; one record opens with each sentence the
 * patient read aloud and a player for its voice-transformed audio. The API audits every opening and
 * every playback; nothing here changes or deletes a record (retention and the withdrawal code do).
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

function ResearchRecords() {
  const { t } = useI18n();
  const ids = useId();
  const offset = Math.max(0, Number(useSearchParams().get("offset") ?? 0) || 0);
  const [load, retry] = useLoaded<ResearchList>((signal) => adminApi.research.list(offset, signal), String(offset));
  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("research.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("research.intro")}</p>
        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("research.title")} reason={load.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {load.status === "ready" ? (
          <>
            <Retention days={load.data.retention_days} />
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
                      {load.data.items.map((r) => (
                        <tr key={r.research_id}>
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
      <button type="button" className="ov-btn ov-btn--secondary ov-btn--sm" onClick={() => void play()}>
        {t("research.play")}
      </button>
      {error ? <InlineError title={t("research.play")} reason={error} /> : null}
    </>
  );
}
