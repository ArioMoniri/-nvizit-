"use client";
import { Card, InlineError, PageHeader, Skeleton, StatusBadge } from "@onvizit/ui";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { adminApi, isAdminApiError, type SettingItem, type SettingLimits, type SettingValue, type SettingsDoc } from "@/lib/adminApi";
import { errorText, translateOr, useI18n, type MessageKey } from "@/onprem/i18n";
import { SETTINGS_WRITERS } from "@/onprem/nav";
import { useAdminSession } from "@/onprem/session";
import { ProbeCard, SecretsCard } from "./Connections";
import {
  boundsText,
  effectLabel,
  groupAnchor,
  groupByPage,
  inputKind,
  isLive,
  nullable,
  optionLabel,
  pageTail,
  parseDraft,
  processLabel,
  sameValue,
  settingHelp,
  settingLabel,
  toDraft,
  type InputKind,
} from "@/onprem/settingsModel";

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
  const version = useRef(0);
  const [attempt, setAttempt] = useState(0);
  const [notice, setNotice] = useState<Notice | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    adminApi.settings
      .read(ctrl.signal)
      .then((doc) => {
        version.current = doc.version;
        setLoad({ status: "ready", doc });
      })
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
        // The version of the last write, not of the render: "Bunu kullan" saves several keys in a row.
        const saved = await adminApi.settings.write(item.key, value, version.current);
        version.current = saved.version;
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

  /** Saves the settings a connection test found, one after the other; false at the first that fails. */
  const keepFound = useCallback(
    async (values: Record<string, SettingValue>): Promise<boolean> => {
      if (load.status !== "ready") return false;
      for (const [key, value] of Object.entries(values)) {
        const item = load.doc.items.find((i) => i.key === key);
        if (!item || !(await save(item, settingLabel(lang, key), value))) return false;
      }
      return true;
    },
    [load, save, lang],
  );

  const shown = load.status === "ready" ? load.doc.version : 0;
  return (
    <>
      <PageHeader className="ops-header" module="ops" meta={t("settings.meta", { version: shown })} title={t("settings.title")} />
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
            <SecretsCard canWrite={canWrite} />
            <ProbeCard canWrite={canWrite} onUse={keepFound} />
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
  const { t, lang } = useI18n();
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
  // Save is offered once the value would change: a draft that reads as the stored value is not a change.
  const parsedNow = parseDraft(kind, draft, limits, canBeNull);
  const dirty = parsedNow.ok ? !sameValue(parsedNow.value, value) : draft !== toDraft(kind, value);
  const atDefault = (() => {
    const p = parseDraft(kind, draft, limits, canBeNull);
    return p.ok ? sameValue(p.value, item.default) : draft === toDraft(kind, item.default);
  })();
  const label = settingLabel(lang, item.key);
  const help = settingHelp(lang, item.key);
  const describedBy = `${ids}-h ${ids}-b ${ids}-m`;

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
  const showValue = (v: SettingValue): string => {
    if (kind === "boolean") return v === true ? t("settings.on") : t("settings.off");
    if (kind === "enum" && v !== null && (typeof v === "string" || typeof v === "number")) return optionLabel(lang, item.key, v);
    return toDraft(kind, v).replace(/\n/g, " · ");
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
            {optionLabel(lang, item.key, o)}
          </option>
        ))}
      </select>
    );
  } else if (kind === "integer" || kind === "number") {
    input = (
      <input {...common} type="number" inputMode={kind === "integer" ? "numeric" : "decimal"} min={limits?.minimum} max={limits?.maximum} step={kind === "integer" ? 1 : "any"} value={draft} onChange={(e) => onText(e.target.value)} />
    );
  } else if (kind === "list") {
    const lines = draft === "" ? [""] : draft.split("\n");
    const setLine = (i: number, v: string) => onText(lines.map((l, j) => (j === i ? v.replace(/[\r\n]+/g, " ") : l)).join("\n"));
    const remove = (i: number) => onText(lines.filter((_, j) => j !== i).join("\n"));
    const full = limits?.maxItems !== undefined && lines.length >= limits.maxItems;
    input = (
      <div className="onp-lines" id={`${ids}-i`} role="group" aria-labelledby={`${ids}-l`} aria-describedby={describedBy}>
        <ol className="onp-lines__list">
          {lines.map((line, i) => (
            <li key={i} className="onp-lines__row">
              {/* One line of text, wrapped so a long sentence is read whole; Enter does not break it. */}
              <textarea
                name={`${item.key}.${i}`}
                rows={Math.max(1, Math.ceil(line.length / 80))}
                spellCheck={false}
                maxLength={limits?.items?.maxLength}
                disabled={!editable || saving}
                aria-invalid={problem ? true : undefined}
                aria-label={t("settings.lines.line", { label, n: i + 1 })}
                value={line}
                onKeyDown={(e) => {
                  if (e.key === "Enter") e.preventDefault();
                }}
                onChange={(e) => setLine(i, e.target.value)}
              />
              {editable ? (
                <button type="button" className="ov-btn ov-btn--secondary ov-btn--md" disabled={saving || lines.length <= 1} onClick={() => remove(i)} aria-label={`${t("settings.lines.remove", { n: i + 1 })}: ${label}`}>
                  {t("settings.lines.remove", { n: i + 1 })}
                </button>
              ) : null}
            </li>
          ))}
        </ol>
        {editable ? (
          <button type="button" className="ov-btn ov-btn--secondary ov-btn--md onp-lines__add" disabled={saving || full} onClick={() => onText(`${draft}\n`)} aria-label={`${t("settings.lines.add")}: ${label}`}>
            {t("settings.lines.add")}
          </button>
        ) : null}
      </div>
    );
  } else if (kind === "object") {
    input = <textarea {...common} rows={5} spellCheck={false} value={draft} onChange={(e) => onText(e.target.value)} />;
  } else {
    input = <input {...common} type="text" spellCheck={false} autoComplete="off" maxLength={limits?.maxLength} value={draft} onChange={(e) => onText(e.target.value)} />;
  }

  const defaultText = kind === "list" && Array.isArray(item.default) ? t("settings.defaultLines", { n: item.default.length }) : showValue(item.default) || t("settings.empty");
  return (
    <form className="onp-field ops-form" onSubmit={(e) => void submit(e)} noValidate data-key={item.key}>
      <div className="onp-field__head">
        <div className="onp-field__name">
          {kind === "list" ? (
            <span className="onp-field__label" id={`${ids}-l`}>
              {label}
            </span>
          ) : (
            <label className="onp-field__label" id={`${ids}-l`} htmlFor={`${ids}-i`}>
              {label}
            </label>
          )}
          <code className="onp-key" title={t("settings.key", { key: item.key })}>
            {item.key}
          </code>
        </div>
        <span className="onp-field__badges">
          <StatusBadge status={isLive(item.takes_effect) ? "ok" : "waiting"} label={`${t("settings.applies")}: ${isLive(item.takes_effect) ? t("settings.applies.live") : t("settings.applies.restart")}`} />
          <span className={changed ? "onp-chip onp-chip--on" : "onp-chip"}>{changed ? t("settings.changed") : t("settings.atDefault")}</span>
        </span>
      </div>
      <p className="onp-help" id={`${ids}-h`}>
        {help}
      </p>
      {input}
      <p className="onp-hint" id={`${ids}-b`}>
        {t("settings.bounds", { bounds: boundsText(t, lang, item, limits) })}
        {kind === "object" ? ` ${t("settings.object.hint")}` : ""}
      </p>
      <p className="onp-hint" id={`${ids}-m`}>
        {kind === "list" ? defaultText : t("settings.default", { value: defaultText })} · {t("settings.appliedBy", { process: processLabel(lang, item.applied_by) })}
        {isLive(item.takes_effect) ? "" : ` · ${effectLabel(lang, item.takes_effect)}`}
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
          <button type="submit" className="ov-btn ov-btn--primary ov-btn--md ops-primary" disabled={!dirty || saving} aria-label={`${t("settings.save")}: ${label}`}>
            {saving ? t("settings.saving") : t("settings.save")}
          </button>
          <button type="button" className="ov-btn ov-btn--secondary ov-btn--md" disabled={saving || atDefault} aria-label={`${t("settings.reset")}: ${label}`} onClick={() => onText(toDraft(kind, item.default))}>
            {t("settings.reset")}
          </button>
        </div>
      ) : null}
    </form>
  );
}
