"use client";
import { Card, InlineError, PageHeader, Skeleton, StatusBadge, type Status } from "@onvizit/ui";
import { fmtDateTime } from "@onvizit/ui/format";
import { useEffect, useId, useState } from "react";
import { adminApi, isAdminApiError, type BackupView } from "@/lib/adminApi";
import { errorText, translateOr, useI18n, type MessageKey } from "@/onprem/i18n";
import { SETTINGS_WRITERS } from "@/onprem/nav";
import { useAdminSession } from "@/onprem/session";
import { groupAnchor } from "@/onprem/settingsModel";

/**
 * The backup view (owner decision 186): the last scheduled database backup, the folder its copy goes to
 * (`backup.copy_to`) and the last copy's result (`GET /admin/v1/backups`). Every signed-in admin reads it;
 * the folder is a runtime setting, changed by `platform_operator` on the Settings page ("Settings › Backups").
 * With no folder (the default) the page says so plainly: no copy, the backups are on the server only.
 */

const COPY_BADGE: Record<string, Status> = { ok: "ok", off: "neutral", failed: "action" };
export const BACKUP_SETTINGS_HREF = `/ayarlar/#${groupAnchor("Settings › Backups")}`;

function size(bytes: number, lang: string): string {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let n = bytes;
  let unit = 0;
  while (n >= 1024 && unit < units.length - 1) {
    n /= 1024;
    unit += 1;
  }
  return `${new Intl.NumberFormat(lang === "tr" ? "tr-TR" : "en-GB", { maximumFractionDigits: unit ? 1 : 0 }).format(n)} ${units[unit]}`;
}

export function BackupsScreen() {
  const { t, lang } = useI18n();
  const session = useAdminSession();
  const canChange = session.can(...SETTINGS_WRITERS);
  const ids = useId();
  const [view, setView] = useState<BackupView | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    adminApi.backups
      .read(ctrl.signal)
      .then(setView)
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        if (isAdminApiError(e) && e.status === 401) return;
        setError(errorText(t, lang, e));
      });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const when = (iso: string | null | undefined) => (iso ? fmtDateTime(iso) : "—");
  const last = view?.last ?? null;
  const folder = view?.copy_to.value ?? "";
  const fromFile = !folder && view?.copy?.source === "file";
  const copy = view?.copy ?? null;

  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("backups.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("backups.intro")}</p>
        {error ? <InlineError title={t("backups.title")} reason={error} /> : null}
        {view === null && !error ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {view !== null && !view.available ? (
          <p className="onp-notice" role="status">
            {t("backups.unavailable")}
          </p>
        ) : null}
        {view !== null && view.available ? (
          <>
            <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-last`}>
              <h2 className="onp-group__title" id={`${ids}-last`}>
                {t("backups.last")}
              </h2>
              {last === null ? (
                <p className="onp-notice" role="status">
                  {t("backups.none")}
                </p>
              ) : (
                <dl className="onp-facts">
                  <div>
                    <dt>{t("backups.last")}</dt>
                    <dd>
                      <StatusBadge status={last.status === "ok" ? "ok" : "action"} label={t(`backups.status.${last.status}` as MessageKey)} />
                    </dd>
                  </div>
                  <div>
                    <dt>{t("backups.at")}</dt>
                    <dd>{when(last.ok_at)}</dd>
                  </div>
                  {last.status === "failed" ? (
                    <>
                      <div>
                        <dt>{t("backups.attempted")}</dt>
                        <dd>{when(last.attempted_at)}</dd>
                      </div>
                      <div>
                        <dt>{t("backups.reason")}</dt>
                        <dd className="onp-mono">{last.reason ?? "—"}</dd>
                      </div>
                    </>
                  ) : (
                    <>
                      <div>
                        <dt>{t("backups.file")}</dt>
                        <dd className="onp-mono">{last.file ?? "—"}</dd>
                      </div>
                      <div>
                        <dt>{t("backups.size")}</dt>
                        <dd>{last.bytes !== undefined ? size(last.bytes, lang) : "—"}</dd>
                      </div>
                      <div>
                        <dt>{t("backups.tables")}</dt>
                        <dd>{last.tables ?? "—"}</dd>
                      </div>
                      <div>
                        <dt>{t("backups.kept")}</dt>
                        <dd>{last.kept ?? "—"}</dd>
                      </div>
                    </>
                  )}
                </dl>
              )}
            </Card>

            <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-copy`}>
              <h2 className="onp-group__title" id={`${ids}-copy`}>
                {t("backups.copyTo")}
              </h2>
              {folder ? (
                <p className="onp-mono" data-testid="backup-folder">
                  {folder}
                </p>
              ) : fromFile ? (
                <p className="onp-notice" role="note">
                  {t("backups.fromFile")}
                </p>
              ) : (
                <div className="onp-notice" role="note">
                  <p>
                    <strong>{t("backups.noCopy")}</strong>
                  </p>
                  <p>{t("backups.noCopyHelp")}</p>
                </div>
              )}
              {canChange ? (
                <p>
                  <a href={BACKUP_SETTINGS_HREF}>{t("backups.change")}</a>
                </p>
              ) : (
                <p className="onp-help">{t("backups.readOnly")}</p>
              )}
            </Card>

            <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-result`}>
              <h2 className="onp-group__title" id={`${ids}-result`}>
                {t("backups.copy")}
              </h2>
              {copy === null ? (
                <p className="onp-notice" role="status">
                  {t("backups.copy.none")}
                </p>
              ) : (
                <dl className="onp-facts">
                  <div>
                    <dt>{t("backups.copy")}</dt>
                    <dd>
                      <StatusBadge status={COPY_BADGE[copy.result] ?? "action"} label={translateOr(lang, `backups.copy.${copy.result}`, copy.result)} />
                    </dd>
                  </div>
                  <div>
                    <dt>{t("backups.at")}</dt>
                    <dd>{when(copy.at)}</dd>
                  </div>
                  {copy.result === "failed" ? (
                    <div>
                      <dt>{t("backups.reason")}</dt>
                      <dd>{translateOr(lang, `backups.copy.failed.${copy.code ?? ""}`, `${t("backups.copy.failedHelp")} (${copy.code ?? "?"})`)}</dd>
                    </div>
                  ) : null}
                </dl>
              )}
            </Card>
          </>
        ) : null}
      </div>
    </>
  );
}
