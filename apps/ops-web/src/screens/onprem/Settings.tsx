"use client";
import { Card, InlineError, PageHeader, Skeleton, StatusBadge } from "@onvizit/ui";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { adminApi, isAdminApiError, type SettingItem, type SettingLimits, type SettingValue, type SettingsDoc } from "@/lib/adminApi";
import { errorText, translateOr, useI18n, type MessageKey } from "@/onprem/i18n";
import { SETTINGS_WRITERS } from "@/onprem/nav";
import { useAdminSession } from "@/onprem/session";
import { groupAnchor, groupByPage, inputKind, isLive, nullable, pageTail, parseDraft, sameValue, toDraft, type InputKind } from "@/onprem/settingsModel";

type Load = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; doc: SettingsDoc };
type Notice = { key: string; ok: boolean; text: string };

/**
 * Runtime settings of the pod (`GET /admin/v1/settings`, `PUT /admin/v1/settings/{key}`). The page is
 * built from the registry the API returns: groups are the registry's admin page names, each field takes
 * its input, limits and "applies" note from its entry.
 */
export function SettingsScreen() {
  const { t, lang } = useI18n();
  const session = useAdminSession();
  const canWrite = session.can(...SETTINGS_WRITERS);
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [notice, setNotice] = useState<Notice | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    adminApi.settings
      .read(ctrl.signal)
      .then((doc) => setLoad({ status: "ready", doc }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        if (isAdminApiError(e) && e.status === 401) return; // on the way to the sign-in page
        setLoad({ status: "error", text: errorText(t, lang, e) });
      });
    return () => ctrl.abort();
    // The texts follow the language; the data does not need to be read again for it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt]);

  const reload = useCallback(() => setAttempt((n) => n + 1), []);

  /** Saves one key. On a conflict the current values are loaded and the caller keeps its draft. */
  const save = useCallback(
    async (item: SettingItem, label: string, value: SettingValue): Promise<boolean> => {
      if (load.status !== "ready") return false;
      try {
        const saved = await adminApi.settings.write(item.key, value, load.doc.version);
        setLoad((prev) => {
          if (prev.status !== "ready") return prev;
          const values = { ...prev.doc.values, [saved.key]: saved.value };
          const atDefault = sameValue(saved.value, item.default);
          const changed = atDefault ? prev.doc.changed : [...new Set([...prev.doc.changed, saved.key])];
          return { status: "ready", doc: { ...prev.doc, values, changed, version: saved.version } };
        });
        setNotice({ key: item.key, ok: true, text: t("settings.saved", { label }) });
        return true;
      } catch (e) {
        if (isAdminApiError(e) && e.status === 401) return false;
        setNotice({ key: item.key, ok: false, text: errorText(t, lang, e) });
        if (isAdminApiError(e) && e.code === "version_conflict") reload();
        return false;
      }
    },
    [load, t, lang, reload],
  );

  const version = load.status === "ready" ? load.doc.version : 0;
  return (
    <>
      <PageHeader className="ops-header" module="ops" meta={t("settings.meta", { version })} title={t("settings.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("settings.lead")}</p>
        <p className="onp-audit" role="note">
          {t("settings.audit")}
        </p>
        {canWrite ? null : (
          <p className="onp-notice" role="note">
            {t("settings.readOnly")}
          </p>
        )}
        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("settings.loadError")} reason={load.text} onRetry={reload} retryLabel={t("app.retry")} /> : null}
        {load.status === "ready" ? (
          <>
            <nav className="onp-groups" aria-label={t("settings.groups")}>
              <ul>
                {groupByPage(load.doc).map((g) => (
                  <li key={g.page}>
                    <a href={`#${groupAnchor(g.page)}`}>{translateOr(lang, `page.${g.page}`, pageTail(g.page))}</a>
                  </li>
                ))}
              </ul>
            </nav>
            {groupByPage(load.doc).map((g) => (
              <Card as="section" key={g.page} className="ops-card glass-thick onp-group" id={groupAnchor(g.page)} aria-labelledby={`${groupAnchor(g.page)}-h`}>
                <h2 className="onp-group__title" id={`${groupAnchor(g.page)}-h`}>
                  {translateOr(lang, `page.${g.page}`, pageTail(g.page))}
                </h2>
                <div className="onp-fields">
                  {g.items.map((item) => (
                    <SettingRow
                      key={item.key}
                      item={item}
                      limits={load.doc.limits?.[item.key]}
                      value={load.doc.values[item.key] ?? item.default}
                      changed={load.doc.changed.includes(item.key)}
                      canWrite={canWrite}
                      notice={notice?.key === item.key ? notice : null}
                      save={save}
                    />
                  ))}
                </div>
              </Card>
            ))}
          </>
        ) : null}
      </div>
    </>
  );
}

type RowProps = {
  item: SettingItem;
  limits: SettingLimits | undefined;
  value: SettingValue;
  changed: boolean;
  canWrite: boolean;
  notice: Notice | null;
  save: (item: SettingItem, label: string, value: SettingValue) => Promise<boolean>;
};

function SettingRow({ item, limits, value, changed, canWrite, notice, save }: RowProps) {
  const { t } = useI18n();
  const ids = useId();
  const kind: InputKind = inputKind(item, limits);
  const canBeNull = nullable(item, limits);
  const [draft, setDraft] = useState(() => toDraft(kind, value));
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const stored = useRef(value);

  // A value saved elsewhere replaces the field only when it was not being edited.
  useEffect(() => {
    if (sameValue(stored.current, value)) return;
    setDraft((current) => (current === toDraft(kind, stored.current) ? toDraft(kind, value) : current));
    stored.current = value;
  }, [value, kind]);

  const editable = canWrite && item.editable;
  const dirty = draft !== toDraft(kind, value);
  const label = item.key;
  const describedBy = `${ids}-b ${ids}-m`;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const parsed = parseDraft(kind, draft, limits, canBeNull);
    if (!parsed.ok) return setProblem(t(parsed.problem.key as MessageKey, parsed.problem.vars));
    setProblem(null);
    setSaving(true);
    const ok = await save(item, label, parsed.value);
    setSaving(false);
    if (ok) setDraft(toDraft(kind, parsed.value));
  };

  const common = { id: `${ids}-i`, name: item.key, disabled: !editable || saving, "aria-describedby": describedBy, "aria-invalid": problem ? true : undefined };
  const onText = (v: string) => {
    setDraft(v);
    setProblem(null);
  };
  let input;
  if (kind === "boolean") {
    input = (
      <select {...common} value={draft} onChange={(e) => onText(e.target.value)}>
        <option value="true">{t("settings.on")}</option>
        <option value="false">{t("settings.off")}</option>
      </select>
    );
  } else if (kind === "enum") {
    input = (
      <select {...common} value={draft} onChange={(e) => onText(e.target.value)}>
        {(limits?.enum ?? []).map((o) => (
          <option key={String(o)} value={String(o)}>
            {String(o)}
          </option>
        ))}
      </select>
    );
  } else if (kind === "integer" || kind === "number") {
    input = (
      <input {...common} type="number" inputMode={kind === "integer" ? "numeric" : "decimal"} min={limits?.minimum} max={limits?.maximum} step={kind === "integer" ? 1 : "any"} value={draft} onChange={(e) => onText(e.target.value)} />
    );
  } else if (kind === "list" || kind === "object") {
    input = <textarea {...common} rows={kind === "list" ? Math.max(3, draft.split("\n").length + 1) : 5} spellCheck={false} value={draft} onChange={(e) => onText(e.target.value)} />;
  } else {
    input = <input {...common} type="text" spellCheck={false} autoComplete="off" maxLength={limits?.maxLength} value={draft} onChange={(e) => onText(e.target.value)} />;
  }

  const defaultText = toDraft(kind, item.default).replace(/\n/g, " · ") || t("settings.empty");
  return (
    <form className="onp-field ops-form" onSubmit={(e) => void submit(e)} noValidate data-key={item.key}>
      <div className="onp-field__head">
        <label htmlFor={`${ids}-i`}>
          <code>{item.key}</code>
        </label>
        <span className="onp-field__badges">
          <StatusBadge status={isLive(item.takes_effect) ? "ok" : "waiting"} label={`${t("settings.applies")}: ${isLive(item.takes_effect) ? t("settings.applies.live") : t("settings.applies.restart")}`} />
          <span className={changed ? "onp-chip onp-chip--on" : "onp-chip"}>{changed ? t("settings.changed") : t("settings.atDefault")}</span>
        </span>
      </div>
      {input}
      <p className="onp-hint" id={`${ids}-b`}>
        {t("settings.bounds", { bounds: item.bounds.replace(/`/g, "") })}
        {kind === "list" ? ` ${t("settings.list.hint")}` : ""}
        {kind === "object" ? ` ${t("settings.object.hint")}` : ""}
        {canBeNull ? ` ${t("settings.null")}` : ""}
      </p>
      <p className="onp-hint" id={`${ids}-m`}>
        {t("settings.default", { value: defaultText })} · {t("settings.appliedBy", { process: item.applied_by })}
        {isLive(item.takes_effect) ? "" : ` · ${item.takes_effect}`}
        {item.editable ? "" : ` · ${t("settings.notEditable")}`}
      </p>
      {problem ? (
        <p className="onp-alert" role="alert">
          {problem}
        </p>
      ) : null}
      {notice ? (
        <p className={notice.ok ? "onp-ok" : "onp-alert"} role={notice.ok ? "status" : "alert"}>
          {notice.text}
        </p>
      ) : null}
      {editable ? (
        <div className="ops-actions">
          <button type="submit" className="ov-btn ov-btn--primary ov-btn--md ops-primary" disabled={!dirty || saving} aria-label={`${t("settings.save")}: ${item.key}`}>
            {saving ? t("settings.saving") : t("settings.save")}
          </button>
          <button
            type="button"
            className="ov-btn ov-btn--secondary ov-btn--md"
            disabled={saving || draft === toDraft(kind, item.default)}
            aria-label={`${t("settings.reset")}: ${item.key}`}
            onClick={() => onText(toDraft(kind, item.default))}
          >
            {t("settings.reset")}
          </button>
        </div>
      ) : null}
    </form>
  );
}
