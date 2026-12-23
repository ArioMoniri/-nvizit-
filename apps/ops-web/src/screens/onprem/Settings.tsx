"use client";
/**
 * Ayarlar (on-site spec 7983156093 C2): the runtime settings of the pod (`GET /admin/v1/settings`,
 * `PUT /admin/v1/settings/{key}`) and the write-only keys (`/admin/v1/secrets`).
 *
 * - A left sub-navigation in three groups (Hastane hizmetleri · Kiosk · Sistem, onprem/settingsModel
 *   SETTINGS_SECTIONS); one section at a time (`#bolum-…`), a search over every section, and "Yalnızca
 *   varsayılandan farklı olanlar".
 * - Each setting is a two-column row: its label and one help line on the left, the input and its limit on the
 *   right; the key, the default, what applies it and when sit in a "Teknik ayrıntı" disclosure. Two chips:
 *   "yeniden başlatma ister" and "varsayılandan farklı".
 * - One sticky save bar for the whole page ("2 değişiklik kaydedilmedi · 1 yeniden başlatma ister · Vazgeç /
 *   Kaydet", Ctrl/⌘+S), and a guard when leaving the page with changes not saved. Changing section keeps them.
 * - Keys are never shown: a "paste new" field says when the key last changed; it is saved with the bar.
 *
 * Nothing names a key here: inputs, limits and groups come from the registry, so a setting added on the
 * server appears without a change to this app.
 */
import { InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { fmtDateTime } from "@onvizit/ui/format";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { adminApi, adminRequest, isAdminApiError, type SettingItem, type SettingLimits, type SettingValue, type SettingsDoc } from "@/lib/adminApi";
import { errorText, useI18n, type MessageKey } from "@/onprem/i18n";
import { SETTINGS_WRITERS } from "@/onprem/nav";
import { useAdminSession } from "@/onprem/session";
import {
  boundsText,
  effectLabel,
  helpLine,
  inputKind,
  isLive,
  nullable,
  optionLabel,
  parseDraft,
  processLabel,
  sameValue,
  sectionAnchor,
  sectionFromAddress,
  sectionItems,
  sectionOfPage,
  sectionOfSecret,
  settingHelp,
  settingLabel,
  SETTINGS_SECTIONS,
  toDraft,
  type InputKind,
  type SettingsSection,
} from "@/onprem/settingsModel";
import { ProbeCard, SECRET_TR } from "./Connections";

type Load = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; doc: SettingsDoc };
type SecretItem = { name: string; paired: boolean; set: boolean; updated_at: string | null };
type BarNote = { ok: boolean; text: string } | null;

export function SettingsScreen() {
  const { t, lang } = useI18n();
  const session = useAdminSession();
  const canWrite = session.can(...SETTINGS_WRITERS);
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [secrets, setSecrets] = useState<SecretItem[] | null>(null);
  const [attempt, setAttempt] = useState(0);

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
    adminRequest<{ items: SecretItem[] }>("GET", "/secrets", { signal: ctrl.signal })
      .then((d) => setSecrets(d.items))
      .catch(() => setSecrets([]));
    return () => ctrl.abort();
    // The texts follow the language; the data does not need to be read again for it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt]);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);

  return (
    <>
      <PageHeader className="ops-header" module="ops" title={t("settings.title")} subtitle={t("settings2.lead")} />
      <div className="onp-page onp-page--wide">
        {canWrite ? null : (
          <p className="onp-notice" role="note">
            {t("settings2.readOnlyNote")}
          </p>
        )}
        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("settings.loadError")} reason={load.text} onRetry={reload} retryLabel={t("app.retry")} /> : null}
        {load.status === "ready" ? (
          <SettingsBody
            doc={load.doc}
            secrets={secrets ?? []}
            canWrite={canWrite}
            onSaved={(doc) => setLoad({ status: "ready", doc })}
            onSecretsSaved={(items) => setSecrets(items)}
            reload={reload}
          />
        ) : null}
      </div>
    </>
  );
}

type BodyProps = {
  doc: SettingsDoc;
  secrets: ReadonlyArray<SecretItem>;
  canWrite: boolean;
  onSaved: (doc: SettingsDoc) => void;
  onSecretsSaved: (items: SecretItem[]) => void;
  reload: () => void;
};

function SettingsBody({ doc, secrets, canWrite, onSaved, onSecretsSaved, reload }: BodyProps) {
  const { t, lang } = useI18n();
  const ids = useId();
  const [section, setSection] = useState<SettingsSection>(() =>
    typeof window === "undefined" ? SETTINGS_SECTIONS[0]!.sections[0]! : sectionFromAddress(window.location.hash, window.location.search, doc.items),
  );
  const [query, setQuery] = useState("");
  const [onlyChanged, setOnlyChanged] = useState(false);
  /** The text of every field the administrator changed, by key; a key not here shows its stored value. */
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  /** New keys pasted (a string) or keys to delete (null), by name. */
  const [secretDrafts, setSecretDrafts] = useState<Record<string, string | null>>({});
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [note, setNote] = useState<BarNote>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);

  // The sub-navigation's links change the fragment; the page follows it without a reload (drafts stay).
  useEffect(() => {
    const read = () => {
      moved.current = true;
      setQuery("");
      setSection(sectionFromAddress(window.location.hash, "", doc.items));
    };
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, [doc.items]);
  useEffect(() => {
    if (!moved.current) return;
    moved.current = false;
    heading.current?.focus();
  }, [section]);

  const itemsByKey = useMemo(() => new Map(doc.items.map((i) => [i.key, i])), [doc.items]);
  const stored = (item: SettingItem) => doc.values[item.key] ?? item.default;
  /** The keys whose draft would change the stored value (a draft that reads as the stored value is no change). */
  const dirty = useMemo(() => {
    const out: string[] = [];
    for (const [key, text] of Object.entries(drafts)) {
      const item = itemsByKey.get(key);
      if (!item) continue;
      const kind = inputKind(item, doc.limits?.[key]);
      const parsed = parseDraft(kind, text, doc.limits?.[key], nullable(item, doc.limits?.[key]));
      const same = parsed.ok ? sameValue(parsed.value, stored(item)) : text === toDraft(kind, stored(item));
      if (!same) out.push(key);
    }
    return out;
    // `stored` reads `doc`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [drafts, itemsByKey, doc]);
  const secretChanges = Object.entries(secretDrafts).filter(([, v]) => v === null || (typeof v === "string" && v.length > 0));
  const restartCount = dirty.filter((k) => !isLive(itemsByKey.get(k)!.takes_effect)).length;
  const changeCount = dirty.length + secretChanges.length;

  // The leave guard: closing the tab or opening another page with changes not saved asks first.
  useEffect(() => {
    if (!changeCount) return;
    const onLeave = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = t("settings2.leave");
      return t("settings2.leave");
    };
    window.addEventListener("beforeunload", onLeave);
    return () => window.removeEventListener("beforeunload", onLeave);
  }, [changeCount, t]);

  const setDraft = (key: string, text: string) => {
    setDrafts((d) => ({ ...d, [key]: text }));
    setProblems((p) => {
      if (!(key in p)) return p;
      const rest = { ...p };
      delete rest[key];
      return rest;
    });
    setNote(null);
  };

  const discard = () => {
    setDrafts({});
    setSecretDrafts({});
    setProblems({});
    setNote(null);
  };

  const save = useCallback(async () => {
    if (!canWrite || saving || !changeCount) return;
    // Every field is checked first: nothing is saved while one of them is wrong.
    const found: Record<string, string> = {};
    const values: Array<[SettingItem, SettingValue]> = [];
    for (const key of dirty) {
      const item = itemsByKey.get(key)!;
      const limits = doc.limits?.[key];
      const parsed = parseDraft(inputKind(item, limits), drafts[key]!, limits, nullable(item, limits));
      if (!parsed.ok) found[key] = t(parsed.problem.key as MessageKey, parsed.problem.vars);
      else values.push([item, parsed.value]);
    }
    if (Object.keys(found).length) {
      setProblems(found);
      setNote({ ok: false, text: t("settings2.bar.invalid", { n: Object.keys(found).length }) });
      return;
    }
    setSaving(true);
    setNote(null);
    let version = doc.version;
    const next = { ...doc, values: { ...doc.values }, changed: [...doc.changed] };
    const failed: Record<string, string> = {};
    let saved = 0;
    let restart = 0;
    let conflict = false;
    for (const [item, value] of values) {
      try {
        // The version of the last write: several keys are saved in a row.
        const done = await adminApi.settings.write(item.key, value, version);
        version = done.version;
        next.values[done.key] = done.value;
        next.changed = sameValue(done.value, item.default) ? next.changed.filter((k) => k !== done.key) : [...new Set([...next.changed, done.key])];
        next.version = done.version;
        saved += 1;
        if (!isLive(item.takes_effect)) restart += 1;
      } catch (e) {
        if (isAdminApiError(e) && e.status === 401) return;
        failed[item.key] = errorText(t, lang, e);
        if (isAdminApiError(e) && e.code === "version_conflict") {
          conflict = true;
          break;
        }
      }
    }
    const secretFails: Record<string, string> = {};
    for (const [name, value] of secretChanges) {
      try {
        if (value === null) await adminRequest("DELETE", `/secrets/${name}`);
        else await adminRequest("PUT", `/secrets/${name}`, { body: { value } });
        saved += 1;
      } catch (e) {
        secretFails[name] = errorText(t, lang, e);
      }
    }
    onSaved(next);
    setDrafts((d) => Object.fromEntries(Object.entries(d).filter(([k]) => k in failed)));
    // A pasted key is never kept in the page once it was sent, whatever the answer.
    setSecretDrafts({});
    setProblems({ ...failed, ...Object.fromEntries(Object.entries(secretFails).map(([k, v]) => [`secret:${k}`, v])) });
    setSaving(false);
    const nFailed = Object.keys(failed).length + Object.keys(secretFails).length;
    if (nFailed) setNote({ ok: false, text: t("settings2.bar.failed", { n: nFailed }) });
    else setNote({ ok: true, text: restart ? t("settings2.bar.savedRestart", { n: saved, r: restart }) : t("settings2.bar.saved", { n: saved }) });
    if (secretChanges.length) {
      adminRequest<{ items: SecretItem[] }>("GET", "/secrets")
        .then((d) => onSecretsSaved(d.items))
        .catch(() => undefined);
    }
    // A conflict means someone else saved meanwhile: read the values again; the drafts that failed stay.
    if (conflict) reload();
  }, [canWrite, saving, changeCount, dirty, itemsByKey, doc, drafts, secretChanges, t, lang, onSaved, onSecretsSaved, reload]);

  // Ctrl/⌘+S saves, wherever the focus is on this page.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void save();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [save]);

  const shown = sectionItems(doc, section, query, onlyChanged, lang);
  const searching = query.trim().length > 0;
  const sectionSecrets = searching ? [] : secrets.filter((s) => sectionOfSecret(s.name)?.id === section.id);
  const changedIn = (s: SettingsSection) => doc.items.filter((i) => sectionOfPage(i.page).id === s.id && doc.changed.includes(i.key)).length;
  const draftsIn = (s: SettingsSection) => dirty.filter((k) => sectionOfPage(itemsByKey.get(k)!.page).id === s.id).length;

  return (
    <div className="onp-settings2">
      <nav className="onp-subnav2" aria-label={t("settings2.nav")}>
        {SETTINGS_SECTIONS.map((g) => (
          <div key={g.id} className="onp-subnav2__group">
            <p className="onp-subnav2__heading" id={`${ids}-${g.id}`}>
              {t(g.title)}
            </p>
            <ul aria-labelledby={`${ids}-${g.id}`}>
              {g.sections.map((s) => {
                const on = s.id === section.id && !searching;
                const changed = changedIn(s);
                const pending = draftsIn(s);
                return (
                  <li key={s.id}>
                    <a href={`#${sectionAnchor(s.id)}`} className="onp-subnav2__link" aria-current={on ? "true" : undefined}>
                      <span>{t(s.title)}</span>
                      {pending ? <span className="onp-subnav2__dot" aria-label={t("settings2.bar.changes", { n: pending })} /> : null}
                      {changed ? <span className="onp-subnav2__n">{t("settings2.changedCount", { n: changed })}</span> : null}
                    </a>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
      <div className="onp-settings2__main">
        {/* On a phone the sub-navigation is one choice list (the same sections, the same address). */}
        <label className="onp-subnav2__pick">
          <span className="onp-subnav2__pick-label">{t("settings2.nav")}</span>
          <select
            className="ov-input"
            value={section.id}
            onChange={(e) => {
              window.location.hash = `#${sectionAnchor(e.currentTarget.value)}`;
            }}
          >
            {SETTINGS_SECTIONS.map((g) => (
              <optgroup key={g.id} label={t(g.title)}>
                {g.sections.map((x) => (
                  <option key={x.id} value={x.id}>
                    {t(x.title)}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>
        <div className="onp-settings2__tools" role="search">
          <label className="ops-search onp-settings2__search">
            <span className="ov-sr-only">{t("settings2.search")}</span>
            <input type="search" placeholder={t("settings2.search")} value={query} autoComplete="off" spellCheck={false} onChange={(e) => setQuery(e.currentTarget.value)} />
          </label>
          <label className="ops-check">
            <input type="checkbox" checked={onlyChanged} onChange={(e) => setOnlyChanged(e.currentTarget.checked)} />
            {t("settings2.onlyChanged")}
          </label>
        </div>
        <section className="ops-card onp-settings2__section" id={searching ? undefined : sectionAnchor(section.id)} aria-labelledby={`${ids}-h`}>
          <div className="ops-cardhead">
            <h2 className="ops-cardhead__title" id={`${ids}-h`} tabIndex={-1} ref={heading}>
              {searching ? t("settings2.search.results", { n: shown.length }) : t(section.title)}
            </h2>
          </div>
          {shown.length === 0 ? <p className="ops-muted onp-settings2__empty">{t("settings2.search.none")}</p> : null}
          <div className="onp-rows">
            {shown.map((item) => (
              <SettingRow
                key={item.key}
                item={item}
                limits={doc.limits?.[item.key]}
                value={stored(item)}
                changed={doc.changed.includes(item.key)}
                draft={drafts[item.key]}
                problem={problems[item.key] ?? null}
                canWrite={canWrite}
                showSection={searching}
                onDraft={(text) => setDraft(item.key, text)}
              />
            ))}
          </div>
          {sectionSecrets.length ? (
            <div className="onp-secrets2" aria-labelledby={`${ids}-sec`}>
              <h3 className="onp-secrets2__title" id={`${ids}-sec`}>
                {t("settings2.secrets")}
              </h3>
              <p className="ops-muted onp-secrets2__note">{t("settings2.secrets.note")}</p>
              {sectionSecrets.map((s) => (
                <SecretRow
                  key={s.name}
                  item={s}
                  canWrite={canWrite}
                  draft={secretDrafts[s.name]}
                  problem={problems[`secret:${s.name}`] ?? null}
                  onDraft={(v) => {
                    setSecretDrafts((d) => {
                      const next = { ...d };
                      if (v === undefined) delete next[s.name];
                      else next[s.name] = v;
                      return next;
                    });
                    setNote(null);
                  }}
                />
              ))}
            </div>
          ) : null}
          {section.id === "sorular-medya" && !searching ? <p className="ops-muted onp-secrets2__note">{t("settings2.cloudOff")}</p> : null}
        </section>
        {section.probe && !searching && canWrite ? (
          <ProbeCard
            canWrite={canWrite}
            targets={[section.probe]}
            title={t("settings2.probe")}
            onUse={async (values) => {
              for (const [key, value] of Object.entries(values)) {
                const item = itemsByKey.get(key);
                if (item) setDraft(key, toDraft(inputKind(item, doc.limits?.[key]), value));
              }
              return true;
            }}
          />
        ) : null}
      </div>
      {canWrite && (changeCount || note) ? (
        <div className={note && !changeCount ? "onp-savebar is-done" : "onp-savebar"} role="region" aria-label={t("settings2.bar.save")}>
          <p className="onp-savebar__text" role="status" aria-live="polite">
            {changeCount ? (
              <>
                {t("settings2.bar.changes", { n: changeCount })}
                {restartCount ? ` · ${t("settings2.bar.restart", { n: restartCount })}` : ""}
                {note && !note.ok ? <span className="onp-savebar__bad"> · {note.text}</span> : null}
              </>
            ) : (
              note?.text
            )}
          </p>
          {changeCount ? (
            <div className="onp-savebar__actions">
              <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" onClick={discard} disabled={saving}>
                {t("settings2.bar.discard")}
              </button>
              <button type="button" className="ops-btn ops-btn--primary ops-btn--sm" onClick={() => void save()} disabled={saving} aria-busy={saving} aria-keyshortcuts="Control+S Meta+S">
                {saving ? t("settings2.bar.saving") : t("settings2.bar.save")}
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

type RowProps = {
  item: SettingItem;
  limits: SettingLimits | undefined;
  value: SettingValue;
  changed: boolean;
  draft: string | undefined;
  problem: string | null;
  canWrite: boolean;
  showSection: boolean;
  onDraft: (text: string) => void;
};

/** One setting: label and one help line | input and limit; chips; "Teknik ayrıntı". */
function SettingRow({ item, limits, value, changed, draft, problem, canWrite, showSection, onDraft }: RowProps) {
  const { t, lang } = useI18n();
  const ids = useId();
  const kind: InputKind = inputKind(item, limits);
  const text = draft ?? toDraft(kind, value);
  const editable = canWrite && item.editable;
  const label = settingLabel(lang, item.key);
  const { line, rest } = helpLine(settingHelp(lang, item.key));
  const live = isLive(item.takes_effect);
  const parsed = parseDraft(kind, text, limits, nullable(item, limits));
  const atDefault = parsed.ok ? sameValue(parsed.value, item.default) : text === toDraft(kind, item.default);
  const edited = draft !== undefined && (parsed.ok ? !sameValue(parsed.value, value) : draft !== toDraft(kind, value));
  const showValue = (v: SettingValue): string => {
    if (kind === "boolean") return v === true ? t("settings.on") : t("settings.off");
    if (kind === "enum" && v !== null && (typeof v === "string" || typeof v === "number")) return optionLabel(lang, item.key, v);
    return toDraft(kind, v).replace(/\n/g, " · ") || t("settings.empty");
  };
  const describedBy = `${ids}-h ${ids}-b${problem ? ` ${ids}-p` : ""}`;
  const common = { id: `${ids}-i`, name: item.key, disabled: !editable, "aria-describedby": describedBy, "aria-invalid": problem ? true : undefined };
  let input;
  if (kind === "boolean") {
    input = (
      <select {...common} className="ov-input" value={text} onChange={(e) => onDraft(e.target.value)}>
        <option value="true">{t("settings.on")}</option>
        <option value="false">{t("settings.off")}</option>
      </select>
    );
  } else if (kind === "enum") {
    input = (
      <select {...common} className="ov-input" value={text} onChange={(e) => onDraft(e.target.value)}>
        {(limits?.enum ?? []).map((o) => (
          <option key={String(o)} value={String(o)}>
            {optionLabel(lang, item.key, o)}
          </option>
        ))}
      </select>
    );
  } else if (kind === "integer" || kind === "number") {
    input = (
      <input {...common} className="ov-input" type="text" inputMode={kind === "integer" ? "numeric" : "decimal"} autoComplete="off" value={text} onChange={(e) => onDraft(e.target.value)} />
    );
  } else if (kind === "list") {
    // One line of text a row, wrapped so a long sentence is read whole; Enter does not break it.
    const lines = text === "" ? [""] : text.split("\n");
    const setLine = (i: number, v: string) => onDraft(lines.map((l, j) => (j === i ? v.replace(/[\r\n]+/g, " ") : l)).join("\n"));
    const remove = (i: number) => onDraft(lines.filter((_, j) => j !== i).join("\n"));
    const full = limits?.maxItems !== undefined && lines.length >= limits.maxItems;
    input = (
      <div className="onp-lines" id={`${ids}-i`} role="group" aria-labelledby={`${ids}-l`} aria-describedby={describedBy}>
        <ol className="onp-lines__list">
          {lines.map((one, i) => (
            <li key={i} className="onp-lines__row">
              <textarea
                className="ov-input"
                name={`${item.key}.${i}`}
                rows={Math.max(1, Math.ceil(one.length / 72))}
                spellCheck={false}
                maxLength={limits?.items?.maxLength}
                disabled={!editable}
                aria-invalid={problem ? true : undefined}
                aria-label={t("settings.lines.line", { label, n: i + 1 })}
                value={one}
                onKeyDown={(e) => {
                  if (e.key === "Enter") e.preventDefault();
                }}
                onChange={(e) => setLine(i, e.target.value)}
              />
              {editable ? (
                <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" disabled={lines.length <= 1} onClick={() => remove(i)} aria-label={`${t("settings.lines.remove", { n: i + 1 })}: ${label}`}>
                  {t("settings.lines.remove", { n: i + 1 })}
                </button>
              ) : null}
            </li>
          ))}
        </ol>
        {editable ? (
          <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm onp-lines__add" disabled={full} onClick={() => onDraft(`${text}\n`)} aria-label={`${t("settings.lines.add")}: ${label}`}>
            {t("settings.lines.add")}
          </button>
        ) : null}
      </div>
    );
  } else if (kind === "object") {
    input = (
      <textarea
        {...common}
        className="ov-input"
        rows={Math.min(8, Math.max(2, text.split("\n").length))}
        spellCheck={false}
        value={text}
        onChange={(e) => onDraft(e.target.value)}
      />
    );
  } else {
    input = <input {...common} className="ov-input" type="text" spellCheck={false} autoComplete="off" maxLength={limits?.maxLength} value={text} onChange={(e) => onDraft(e.target.value)} />;
  }
  const hint = kind === "object" ? t("settings.object.hint") : "";
  return (
    <div className={edited ? "onp-row2 is-edited" : "onp-row2"} data-key={item.key}>
      <div className="onp-row2__name">
        {kind === "list" ? (
          <span className="onp-row2__label" id={`${ids}-l`}>
            {label}
          </span>
        ) : (
          <label className="onp-row2__label" id={`${ids}-l`} htmlFor={`${ids}-i`}>
            {label}
          </label>
        )}
        {showSection ? <span className="onp-row2__where">{t(sectionOfPage(item.page).title)}</span> : null}
        <p className="onp-row2__help" id={`${ids}-h`}>
          {line}
        </p>
        <span className="onp-row2__chips">
          {live ? null : <span className="onp-chip2">{t("settings2.chip.restart")}</span>}
          {changed ? <span className="onp-chip2 onp-chip2--on">{t("settings2.chip.changed")}</span> : null}
          {item.editable ? null : <span className="onp-chip2">{t("settings2.chip.readOnly")}</span>}
        </span>
      </div>
      <div className="onp-row2__value">
        {input}
        <p className="onp-row2__limit" id={`${ids}-b`}>
          {boundsText(t, lang, item, limits)}
          {hint ? ` · ${hint}` : ""}
        </p>
        {problem ? (
          <p className="onp-alert onp-row2__problem" id={`${ids}-p`} role="alert">
            {problem}
          </p>
        ) : null}
        <div className="onp-row2__foot">
          <details className="onp-tech">
            <summary>{t("settings2.tech")}</summary>
            <dl className="onp-tech__list">
              <dt>{t("settings2.tech.key")}</dt>
              <dd>
                <code>{item.key}</code>
              </dd>
              <dt>{t("settings2.tech.default")}</dt>
              <dd>{kind === "list" && Array.isArray(item.default) ? t("settings.defaultLines", { n: item.default.length }) : showValue(item.default)}</dd>
              <dt>{t("settings2.tech.applies")}</dt>
              <dd>{processLabel(lang, item.applied_by)}</dd>
              <dt>{t("settings2.tech.effect")}</dt>
              <dd>{live ? t("settings2.tech.live") : effectLabel(lang, item.takes_effect)}</dd>
            </dl>
            {rest ? <p className="onp-tech__more">{rest}</p> : null}
          </details>
          {editable && !atDefault ? (
            <button type="button" className="ops-linkbtn" onClick={() => onDraft(toDraft(kind, item.default))} aria-label={`${t("settings2.reset")}: ${label}`}>
              {t("settings2.reset")}
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

/** A write-only key: whether it is set and when it last changed; a field to paste a new one (never shown back). */
function SecretRow({ item, canWrite, draft, problem, onDraft }: { item: SecretItem; canWrite: boolean; draft: string | null | undefined; problem: string | null; onDraft: (v: string | null | undefined) => void }) {
  const { t } = useI18n();
  const ids = useId();
  const label = SECRET_TR[item.name] ?? item.name;
  return (
    <div className="onp-row2" data-secret={item.name}>
      <div className="onp-row2__name">
        <label className="onp-row2__label" htmlFor={`${ids}-i`}>
          {label}
        </label>
        <p className="onp-row2__help" id={`${ids}-h`}>
          {item.set ? t("settings2.secret.set", { at: item.updated_at ? fmtDateTime(item.updated_at) : "—" }) : t("settings2.secret.unset")}
        </p>
      </div>
      <div className="onp-row2__value">
        <input
          id={`${ids}-i`}
          className="ov-input"
          type="password"
          autoComplete="off"
          spellCheck={false}
          disabled={!canWrite || draft === null}
          placeholder={draft === null ? t("settings2.secret.removeMark") : item.paired ? "anahtar-kimliği:anahtar-gizlisi" : t("settings2.secret.paste")}
          aria-describedby={`${ids}-h${problem ? ` ${ids}-p` : ""}`}
          value={typeof draft === "string" ? draft : ""}
          onChange={(e) => onDraft(e.currentTarget.value || undefined)}
        />
        {problem ? (
          <p className="onp-alert onp-row2__problem" id={`${ids}-p`} role="alert">
            {problem}
          </p>
        ) : null}
        {canWrite && item.set ? (
          <div className="onp-row2__foot">
            <button type="button" className="ops-linkbtn" aria-pressed={draft === null} onClick={() => onDraft(draft === null ? undefined : null)}>
              {draft === null ? t("settings2.bar.discard") : t("settings2.secret.remove")}
            </button>
          </div>
        ) : null}
      </div>
    </div>
  );
}
