"use client";
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { fmtDateTime } from "@onvizit/ui/format";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { adminApi, isAdminApiError, type PrevisitDetail, type PrevisitFilters, type PrevisitIdentity, type PrevisitList, type PrevisitSummary } from "@/lib/adminApi";
import { errorText, translateOr, useI18n, type Lang, type MessageKey } from "@/onprem/i18n";
import { pageSrcdoc, shortId, visitDate } from "@/onprem/recordsModel";
import { DataTable, DetailList } from "@/components/data";

/**
 * The pre-visit rows the booth wrote (`/admin/v1/previsit`), read-only (decision 82). The list shows no
 * content and no identity beyond the TC's last two digits and the initials; one row opens with the form
 * JSON, the stored page, the patient story, the ICD block and the revision list. The full identity of one
 * row is shown on request; the API audits and limits that. Nothing here exports or downloads.
 *
 * Addresses: `/kayitlar/?from=…&to=…&department=…&red=…&status=…&offset=…` for the list (a plain GET
 * form, so the browser's back button keeps the filters) and `/kayitlar/?id=<row id>` for one row.
 */
export function RecordsScreen() {
  const params = useSearchParams();
  const id = params.get("id");
  return id ? <RecordDetail id={id} back={params.get("geri")} /> : <RecordList params={params} />;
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
    // The texts follow the language; the data is read again only for another address or a retry.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, attempt]);
  const retry = useCallback(() => {
    setState({ status: "loading" });
    setAttempt((n) => n + 1);
  }, []);
  return [state, retry];
}

const yesNo = (t: (k: MessageKey) => string, v: boolean) => (v ? t("records.yes") : t("records.no"));
const statusText = (lang: Lang, s: string) => translateOr(lang, `records.status.${s}`, s);

// --- list ----------------------------------------------------------------------------------------------

const FILTERS = ["from", "to", "department", "red", "status"] as const;

function RecordList({ params }: { params: URLSearchParams }) {
  const { t, lang } = useI18n();
  const ids = useId();
  const filters: PrevisitFilters = {};
  for (const name of FILTERS) {
    const v = params.get(name);
    if (v) (filters as Record<string, string>)[name] = v;
  }
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);
  if (offset) filters.offset = offset;
  const key = JSON.stringify(filters);
  const [load, retry] = useLoad<PrevisitList>((signal) => adminApi.previsit.list(filters, signal), key);

  const here = (patch: Record<string, string | number | null>) => {
    const q = new URLSearchParams();
    for (const name of FILTERS) if (filters[name]) q.set(name, String(filters[name]));
    for (const [k, v] of Object.entries(patch)) if (v === null || v === "" || v === 0) q.delete(k);
    else q.set(k, String(v));
    const s = q.toString();
    return `/kayitlar/${s ? `?${s}` : ""}`;
  };
  const listAddress = here({ offset: offset || null });

  const total = load.status === "ready" ? load.data.total : 0;
  return (
    <>
      <PageHeader className="ops-header" module="ops" meta={t("records.meta", { total })} title={t("records.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("records.lead")}</p>
        <p className="onp-audit" role="note">
          {t("records.audit")}
        </p>
        <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-fh`}>
          <h2 className="onp-group__title" id={`${ids}-fh`}>
            {t("records.filters")}
          </h2>
          {/* A plain GET form: the filters are the page address, nothing is sent to the API from here. */}
          {/* Mounted again once the departments are known, so the chosen one shows as chosen. */}
          <form key={load.status} className="ops-form onp-filters" method="get" action="/kayitlar/">
            <div className="onp-filters__grid">
              <label>
                <span>{t("records.filter.from")}</span>
                <input type="date" name="from" defaultValue={filters.from ?? ""} />
              </label>
              <label>
                <span>{t("records.filter.to")}</span>
                <input type="date" name="to" defaultValue={filters.to ?? ""} />
              </label>
              <label>
                <span>{t("records.filter.department")}</span>
                <select name="department" defaultValue={filters.department ?? ""}>
                  <option value="">{t("records.filter.any")}</option>
                  {(load.status === "ready" ? load.data.departments : []).map((d) => (
                    <option key={d.code} value={d.code}>
                      {d.name ?? d.code}
                    </option>
                  ))}
                  {/* A code in the address that the list no longer knows stays choosable. */}
                  {filters.department && load.status === "ready" && !load.data.departments.some((d) => d.code === filters.department) ? (
                    <option value={filters.department}>{filters.department}</option>
                  ) : null}
                </select>
              </label>
              <label>
                <span>{t("records.filter.red")}</span>
                <select name="red" defaultValue={filters.red ?? ""}>
                  <option value="">{t("records.filter.any")}</option>
                  <option value="true">{t("records.yes")}</option>
                  <option value="false">{t("records.no")}</option>
                </select>
              </label>
              <label>
                <span>{t("records.filter.status")}</span>
                <select name="status" defaultValue={filters.status ?? ""}>
                  <option value="">{t("records.filter.any")}</option>
                  {(["empty", "in_progress", "filled"] as const).map((s) => (
                    <option key={s} value={s}>
                      {statusText(lang, s)}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="ops-actions">
              <button type="submit" className="ops-btn ops-btn--primary ops-btn--md">
                {t("records.filter.apply")}
              </button>
              <a className="onp-link" href="/kayitlar/">
                {t("records.filter.clear")}
              </a>
            </div>
          </form>
        </Card>

        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("records.loadError")} reason={load.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {load.status === "ready" ? <RecordTable data={load.data} listAddress={listAddress} here={here} /> : null}
      </div>
    </>
  );
}

function RecordTable({ data, listAddress, here }: { data: PrevisitList; listAddress: string; here: (patch: Record<string, string | number | null>) => string }) {
  const { t, lang } = useI18n();
  const ids = useId();
  if (data.items.length === 0) {
    return (
      <p className="onp-notice" role="status">
        {t("records.empty")}
      </p>
    );
  }
  const last = data.offset + data.items.length;
  const prev = data.offset > 0 ? Math.max(0, data.offset - data.limit) : null;
  const next = last < data.total ? data.offset + data.limit : null;
  const open = (r: PrevisitSummary) => `/kayitlar/?id=${encodeURIComponent(r.id)}&geri=${encodeURIComponent(listAddress)}`;
  const query = listAddress.includes("?") ? listAddress.slice(listAddress.indexOf("?") + 1) : "";
  const patient = (r: PrevisitSummary) => (r.erased ? t("records.erased") : `${r.tc_masked}${r.initials ? ` · ${r.initials}` : ""}`);
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-th`}>
      <h2 className="onp-group__title" id={`${ids}-th`}>
        {t("records.table")}
      </h2>
      {/* No CSV here, and the in-page search is not kept with a saved filter: the rows name patients (masked). */}
      <DataTable
        id="kayitlar"
        title={t("records.table")}
        rows={data.items}
        rowKey={(r) => r.id}
        noun="records"
        csv={false}
        saveSearch={false}
        server={{ total: data.total, offset: data.offset, prev: prev !== null ? here({ offset: prev || null }) : null, next: next !== null ? here({ offset: next }) : null, query, base: "/kayitlar/" }}
        openLabel={(r) => shortId(r.id)}
        drawer={{
          title: (r) => t("records.detail.title", { id: shortId(r.id) }),
          description: (r) => visitDate(lang, r.visit_date),
          body: (r) => (
            <>
              <DetailList
                items={[
                  [t("records.col.visitDate"), visitDate(lang, r.visit_date)],
                  [t("records.col.department"), r.department ?? t("records.none")],
                  [t("records.col.patient"), <span key="p" className="onp-mono">{patient(r)}</span>],
                  [t("records.col.status"), statusText(lang, r.status)],
                  [t("records.col.red"), yesNo(t, r.red)],
                  [t("records.col.revision"), String(r.revision)],
                  [t("records.col.updated"), fmtDateTime(r.updated_at)],
                  [t("records.col.story"), yesNo(t, r.story_approved)],
                  [t("records.col.icd"), yesNo(t, r.icd_present)],
                ]}
              />
              <div className="dt-actions">
                <a className="ops-btn ops-btn--primary ops-btn--md" href={open(r)} aria-label={t("records.open", { id: shortId(r.id) })}>
                  {t("records.openFull")}
                </a>
              </div>
            </>
          ),
        }}
        columns={[
          { id: "id", header: t("records.col.id"), value: (r) => shortId(r.id), sortable: false, cell: (r) => <span className="onp-mono">{shortId(r.id)}</span> },
          { id: "visit", header: t("records.col.visitDate"), value: (r) => visitDate(lang, r.visit_date), sortValue: (r) => r.visit_date, nowrap: true },
          { id: "department", header: t("records.col.department"), value: (r) => r.department ?? t("records.none") },
          { id: "patient", header: t("records.col.patient"), value: patient, searchable: false, sortable: false, cell: (r) => (r.erased ? t("records.erased") : <Masked row={r} />) },
          { id: "status", header: t("records.col.status"), value: (r) => statusText(lang, r.status) },
          { id: "red", header: t("records.col.red"), value: (r) => yesNo(t, r.red) },
          { id: "revision", header: t("records.col.revision"), value: (r) => r.revision, align: "end" },
          { id: "updated", header: t("records.col.updated"), value: (r) => fmtDateTime(r.updated_at), sortValue: (r) => r.updated_at, nowrap: true },
          { id: "story", header: t("records.col.story"), value: (r) => yesNo(t, r.story_approved) },
          { id: "icd", header: t("records.col.icd"), value: (r) => yesNo(t, r.icd_present) },
        ]}
      />
    </Card>
  );
}

const Masked = ({ row }: { row: PrevisitSummary }) => (
  <span className="onp-mono">
    {row.tc_masked}
    {row.initials ? ` · ${row.initials}` : ""}
  </span>
);

// --- one row -------------------------------------------------------------------------------------------

const TABS = ["json", "page", "story", "icd", "revisions"] as const;
type Tab = (typeof TABS)[number];

/** Only a list address of this page is followed back; anything else returns to the plain list. */
const safeBack = (back: string | null) => (back && /^\/kayitlar\/(\?[A-Za-z0-9=&%._-]*)?$/.test(back) ? back : "/kayitlar/");

function RecordDetail({ id, back }: { id: string; back: string | null }) {
  const { t, lang } = useI18n();
  const ids = useId();
  const [load, retry] = useLoad<PrevisitDetail>((signal) => adminApi.previsit.open(id, signal), id);
  const [tab, setTab] = useState<Tab>("json");
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const [identity, setIdentity] = useState<PrevisitIdentity | null>(null);
  const [revealing, setRevealing] = useState(false);
  const [revealError, setRevealError] = useState<string | null>(null);

  const reveal = async () => {
    setRevealing(true);
    setRevealError(null);
    try {
      setIdentity(await adminApi.previsit.reveal(id));
    } catch (e) {
      if (!(isAdminApiError(e) && e.status === 401)) setRevealError(errorText(t, lang, e));
    } finally {
      setRevealing(false);
    }
  };

  const onTabKey = (e: KeyboardEvent<HTMLButtonElement>, i: number) => {
    const move = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    const to = e.key === "Home" ? 0 : e.key === "End" ? TABS.length - 1 : move ? (i + move + TABS.length) % TABS.length : null;
    if (to === null) return;
    e.preventDefault();
    setTab(TABS[to]!);
    tabRefs.current[to]?.focus();
  };

  const short = shortId(id);
  const title = t("records.detail.title", { id: short });
  const r = load.status === "ready" ? load.data : null;
  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        meta={r ? t("records.detail.meta", { date: visitDate(lang, r.visit_date), department: r.department ?? t("records.none"), revision: r.revision }) : ""}
        title={title}
      />
      <div className="onp-page">
        <p>
          <a className="onp-link" href={safeBack(back)}>
            {t("records.back")}
          </a>
        </p>
        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("records.loadError")} reason={load.text} onRetry={retry} retryLabel={t("app.retry")} /> : null}
        {r ? (
          <>
            <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-sh`}>
              <h2 className="onp-group__title" id={`${ids}-sh`}>
                {t("records.detail.summary")}
              </h2>
              <dl className="onp-facts">
                <div>
                  <dt>{t("records.col.id")}</dt>
                  <dd className="onp-mono">{r.id}</dd>
                </div>
                <div>
                  <dt>{t("records.col.visitDate")}</dt>
                  <dd>{visitDate(lang, r.visit_date)}</dd>
                </div>
                <div>
                  <dt>{t("records.detail.appointment")}</dt>
                  <dd>{r.appointment_time ?? t("records.none")}</dd>
                </div>
                <div>
                  <dt>{t("records.col.department")}</dt>
                  <dd>{r.department ?? t("records.none")}</dd>
                </div>
                <div>
                  <dt>{t("records.col.status")}</dt>
                  <dd>{statusText(lang, r.status)}</dd>
                </div>
                <div>
                  <dt>{t("records.col.red")}</dt>
                  <dd>{yesNo(t, r.red_detail.value)}</dd>
                </div>
                {r.red_detail.value ? (
                  <>
                    <div>
                      <dt>{t("records.detail.redRules")}</dt>
                      <dd className="onp-mono">{r.red_detail.rule_ids.length ? r.red_detail.rule_ids.join(", ") : t("records.none")}</dd>
                    </div>
                    <div>
                      <dt>{t("records.detail.redAt")}</dt>
                      <dd>{r.red_detail.at ? fmtDateTime(r.red_detail.at) : t("records.none")}</dd>
                    </div>
                  </>
                ) : null}
                <div>
                  <dt>{t("records.col.revision")}</dt>
                  <dd>{r.revision}</dd>
                </div>
                <div>
                  <dt>{t("records.detail.created")}</dt>
                  <dd>{fmtDateTime(r.created_at)}</dd>
                </div>
                <div>
                  <dt>{t("records.detail.written")}</dt>
                  <dd>{r.written_at ? fmtDateTime(r.written_at) : t("records.none")}</dd>
                </div>
                <div>
                  <dt>{t("records.col.updated")}</dt>
                  <dd>{fmtDateTime(r.updated_at)}</dd>
                </div>
                <div>
                  <dt>{t("records.detail.patient")}</dt>
                  <dd>
                    {r.erased ? t("records.erased") : identity ? t("records.detail.revealed", { tc: identity.tc, name: `${identity.first_name} ${identity.last_name}`.trim() }) : <Masked row={r} />}
                  </dd>
                </div>
              </dl>
              {r.erased ? null : (
                <div className="onp-reveal">
                  <p className="onp-hint">{t("records.detail.revealNote")}</p>
                  <div className="ops-actions">
                    {identity ? (
                      <button type="button" className="ops-btn ops-btn--secondary ops-btn--md" onClick={() => setIdentity(null)}>
                        {t("records.detail.hide")}
                      </button>
                    ) : (
                      <button type="button" className="ops-btn ops-btn--secondary ops-btn--md" onClick={() => void reveal()} disabled={revealing} aria-busy={revealing}>
                        {revealing ? t("records.detail.revealing") : t("records.detail.reveal")}
                      </button>
                    )}
                  </div>
                  {revealError ? (
                    <p className="onp-alert" role="alert">
                      {revealError}
                    </p>
                  ) : null}
                </div>
              )}
              {r.structure ? (
                <div className="onp-parts">
                  <p className="onp-hint">
                    <strong>{t("records.detail.parts")}:</strong>{" "}
                    {r.structure.missing.length === 0 && r.structure.unknown.length === 0 ? t("records.detail.parts.complete") : null}
                    {r.structure.missing.length ? t("records.detail.parts.missing", { parts: r.structure.missing.join(", ") }) : null}
                    {r.structure.missing.length && r.structure.unknown.length ? " · " : null}
                    {r.structure.unknown.length ? t("records.detail.parts.unknown", { parts: r.structure.unknown.join(", ") }) : null}
                  </p>
                  <p className="onp-hint">{t("records.detail.parts.note")}</p>
                </div>
              ) : null}
              {r.checks?.length ? (
                <div className="onp-parts">
                  <p className="onp-hint">
                    <strong>{t("records.detail.checks")}:</strong>
                  </p>
                  <ul className="onp-checks">
                    {r.checks.map((c) => (
                      <li key={c.check} data-check={c.check} data-ok={c.ok ? "true" : "false"}>
                        {translateOr(lang, `records.check.${c.check}`, c.check)}:{" "}
                        {c.ok ? t("records.detail.checks.ok") : t("records.detail.checks.failed", { problems: c.problems.join(", ") })}
                      </li>
                    ))}
                  </ul>
                  <p className="onp-hint">{t("records.detail.checks.note")}</p>
                </div>
              ) : null}
            </Card>

            <Card as="section" className="ops-card glass-thick" aria-label={t("records.tabs")}>
              <div className="onp-tabs" role="tablist" aria-label={t("records.tabs")}>
                {TABS.map((name, i) => (
                  <button
                    key={name}
                    ref={(el) => {
                      tabRefs.current[i] = el;
                    }}
                    type="button"
                    role="tab"
                    id={`${ids}-tab-${name}`}
                    aria-selected={tab === name}
                    aria-controls={`${ids}-panel-${name}`}
                    tabIndex={tab === name ? 0 : -1}
                    className={tab === name ? "onp-tab is-on" : "onp-tab"}
                    onClick={() => setTab(name)}
                    onKeyDown={(e) => onTabKey(e, i)}
                  >
                    {t(`records.tab.${name}` as MessageKey)}
                  </button>
                ))}
              </div>
              {TABS.map((name) => (
                <div key={name} role="tabpanel" id={`${ids}-panel-${name}`} aria-labelledby={`${ids}-tab-${name}`} hidden={tab !== name} className="onp-tabpanel">
                  {tab === name ? <TabBody name={name} row={r} /> : null}
                </div>
              ))}
            </Card>
          </>
        ) : null}
      </div>
    </>
  );
}

function TabBody({ name, row }: { name: Tab; row: PrevisitDetail }) {
  const { t, lang } = useI18n();
  if (name === "json") {
    if (row.content_json === null || row.content_json === undefined) return <p className="onp-hint">{t("records.json.empty")}</p>;
    return (
      <pre className="onp-code" tabIndex={0} aria-label={t("records.json.label")}>
        {JSON.stringify(row.content_json, null, 2)}
      </pre>
    );
  }
  if (name === "page") {
    if (!row.html) return <p className="onp-hint">{t("records.page.empty")}</p>;
    return (
      <div className="onp-pageview">
        <p className="onp-hint">{t("records.page.note")}</p>
        {/* No allow-* token: no script, no form, no navigation, no same-origin access; and a strict policy inside. */}
        <iframe className="onp-frame" sandbox="" referrerPolicy="no-referrer" title={t("records.page.frame")} srcDoc={pageSrcdoc(row.html)} />
        <details className="onp-source">
          <summary>{t("records.page.source")}</summary>
          <pre className="onp-code" tabIndex={0} aria-label={t("records.page.source")}>
            {row.html}
          </pre>
        </details>
      </div>
    );
  }
  if (name === "story") {
    if (!row.patient_story) return <p className="onp-hint">{t("records.story.empty")}</p>;
    return (
      <div className="onp-story">
        <p className="onp-hint">{row.patient_story_approved_at ? t("records.story.approved", { at: fmtDateTime(row.patient_story_approved_at) }) : t("records.story.notApproved")}</p>
        <div className="onp-story__text">{row.patient_story}</div>
      </div>
    );
  }
  if (name === "icd") return <IcdBlock block={row.icd} />;
  if (row.revisions.length === 0) return <p className="onp-hint">{t("records.revisions.empty")}</p>;
  return (
    <div className="ops-table-scroll" tabIndex={0} role="region" aria-label={t("records.revisions.table")}>
      <table className="ops-table">
        <thead>
          <tr>
            <th scope="col" className="num">
              {t("records.rev.number")}
            </th>
            <th scope="col">{t("records.rev.kind")}</th>
            <th scope="col">{t("records.rev.parts")}</th>
            <th scope="col">{t("records.rev.at")}</th>
            <th scope="col">{t("records.rev.red")}</th>
            <th scope="col">{t("records.rev.hash")}</th>
          </tr>
        </thead>
        <tbody>
          {row.revisions.map((rev) => (
            <tr key={rev.revision}>
              <th scope="row" className="num">
                {rev.revision}
              </th>
              <td>{translateOr(lang, `records.kind.${rev.change_kind}`, rev.change_kind)}</td>
              <td className="onp-mono">{rev.changed_parts.length ? rev.changed_parts.join(", ") : t("records.none")}</td>
              <td>{fmtDateTime(rev.written_at)}</td>
              <td>{yesNo(t, rev.red)}</td>
              <td className="onp-mono" title={rev.content_sha256}>
                {rev.content_sha256.slice(0, 12)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

type IcdEntry = { code?: unknown; title?: unknown } | null | undefined;
const entry = (e: IcdEntry) => (e && typeof e === "object" && typeof e.code === "string" ? `${e.code}${typeof e.title === "string" ? ` · ${e.title}` : ""}` : "—");

/** The ICD block as written: its status and items when they have the contract's shape, and the block itself. */
function IcdBlock({ block }: { block: Record<string, unknown> | null }) {
  const { t } = useI18n();
  if (!block) return <p className="onp-hint">{t("records.icd.empty")}</p>;
  const items = Array.isArray(block.items) ? (block.items as Array<Record<string, IcdEntry>>).filter((i) => i && typeof i === "object") : [];
  return (
    <div className="onp-icd">
      {items.length ? (
        <div className="ops-table-scroll" tabIndex={0} role="region" aria-label={t("records.icd.label")}>
          <table className="ops-table">
            <thead>
              <tr>
                <th scope="col">ICD-10</th>
                <th scope="col">ICD-11</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item, i) => (
                <tr key={i}>
                  <td>{entry(item.icd10)}</td>
                  <td>{entry(item.icd11)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <pre className="onp-code" tabIndex={0} aria-label={t("records.icd.label")}>
        {JSON.stringify(block, null, 2)}
      </pre>
    </div>
  );
}
