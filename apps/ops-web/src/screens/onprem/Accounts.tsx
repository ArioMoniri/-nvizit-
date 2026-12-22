"use client";
import { Card, InlineError, PageHeader, Skeleton, StatusBadge, type Status } from "@onvizit/ui";
import { fmtDateTime } from "@onvizit/ui/format";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { adminApi, isAdminApiError, type Account, type AccountChange, type AccountList, type AccountStatus, type PendingAccountAction } from "@/lib/adminApi";
import { errorText, translateOr, useI18n, type MessageKey } from "@/onprem/i18n";
import { ACCOUNT_MANAGERS } from "@/onprem/nav";
import { useAdminSession } from "@/onprem/session";
import { DataTable, DetailList } from "@/components/data";

type Load = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: AccountList };
type Message = { ok: boolean; text: string };
type Issued = { username: string; password: string; until: string | null };
type Confirm = { kind: "reset" | "close"; account: Account };

const BADGE: Record<AccountStatus, Status> = { active: "ok", first_login: "waiting", first_login_expired: "action", locked: "action", closed: "neutral" };

/**
 * Admin accounts (`/admin/v1/accounts`). A platform operator adds, resets, closes and reopens accounts,
 * changes roles and ends sessions; an auditor reads the list. A one-time password is shown once, to
 * the admin who applied the change.
 */
export function AccountsScreen() {
  const { t, lang } = useI18n();
  const session = useAdminSession();
  const canManage = session.can(...ACCOUNT_MANAGERS);
  const me = session.info.sub;
  const ids = useId();
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [message, setMessage] = useState<Message | null>(null);
  const [issued, setIssued] = useState<Issued | null>(null);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [editing, setEditing] = useState<Account | null>(null);
  const [busy, setBusy] = useState(false);
  const [username, setUsername] = useState("");
  const [roles, setRoles] = useState<string[]>(["platform_operator"]);
  const [editRoles, setEditRoles] = useState<string[]>([]);
  const issuedRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    adminApi.accounts
      .list(ctrl.signal)
      .then((data) => setLoad({ status: "ready", data }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        if (isAdminApiError(e) && e.status === 401) return;
        setLoad({ status: "error", text: errorText(t, lang, e) });
      });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt]);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);

  useEffect(() => {
    if (issued) issuedRef.current?.focus();
  }, [issued]);
  useEffect(() => {
    if (confirm || editing) dialogRef.current?.focus();
  }, [confirm, editing]);

  const roleName = (r: string) => translateOr(lang, `role.${r}`, r);
  const when = (iso: string | null) => (iso ? fmtDateTime(iso) : t("accounts.never"));

  /** Runs one change and reports it: applied, waiting for a second account, or refused. */
  const run = async (call: () => Promise<AccountChange>, name: string, done?: MessageKey) => {
    setBusy(true);
    setMessage(null);
    try {
      const result = await call();
      if (result.status === "pending_approval") setMessage({ ok: true, text: t("accounts.done.pending") });
      else if (result.status === "applied") {
        if (result.one_time_password) setIssued({ username: result.account.username, password: result.one_time_password, until: result.one_time_password_expires_at ?? null });
        else if (done) setMessage({ ok: true, text: t(done, { username: name }) });
      }
      setConfirm(null);
      setEditing(null);
      reload();
      return true;
    } catch (e) {
      if (!(isAdminApiError(e) && e.status === 401)) setMessage({ ok: false, text: errorText(t, lang, e) });
      return false;
    } finally {
      setBusy(false);
    }
  };

  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (roles.length === 0) return setMessage({ ok: false, text: t("accounts.add.need.role") });
    const name = username.trim().toLowerCase();
    if (await run(() => adminApi.accounts.create(name, roles), name)) setUsername("");
  };

  const endSessions = async (a: Account) => {
    setBusy(true);
    setMessage(null);
    try {
      const { revoked } = await adminApi.accounts.endSessions(a.id);
      setMessage({ ok: true, text: t("accounts.done.sessions", { username: a.username, count: revoked }) });
      reload();
    } catch (e) {
      if (!(isAdminApiError(e) && e.status === 401)) setMessage({ ok: false, text: errorText(t, lang, e) });
    } finally {
      setBusy(false);
    }
  };

  const toggle = (list: string[], role: string) => (list.includes(role) ? list.filter((r) => r !== role) : [...list, role]);
  const data = load.status === "ready" ? load.data : null;
  const nameOf = (a: PendingAccountAction) => a.payload.username ?? data?.accounts.find((x) => x.id === a.account_id)?.username ?? a.account_id ?? "";

  return (
    <>
      <PageHeader className="ops-header" module="ops" meta={t("accounts.meta", { count: data?.accounts.length ?? 0 })} title={t("accounts.title")} />
      <div className="onp-page">
        <p className="ops-lead">{t("accounts.lead")}</p>
        {canManage ? null : (
          <p className="onp-notice" role="note">
            {t("accounts.readOnly")}
          </p>
        )}
        {data?.two_person_approval ? (
          <p className="onp-notice" role="note">
            {t("accounts.twoPerson")}
          </p>
        ) : null}
        <div role={message && !message.ok ? "alert" : "status"} className={message ? (message.ok ? "onp-ok" : "onp-alert") : undefined}>
          {message?.text}
        </div>

        {issued ? (
          <Card as="section" variant="focal" className="ops-card glass-thick onp-issued" aria-labelledby={`${ids}-otp`}>
            <div tabIndex={-1} ref={issuedRef} className="onp-issued__body">
              <h2 className="onp-group__title" id={`${ids}-otp`}>
                {t("accounts.otp.title", { username: issued.username })}
              </h2>
              <p>{t("accounts.otp.text", { until: issued.until ? fmtDateTime(issued.until) : "" })}</p>
              <p>
                <span className="ops-visually-hidden">{t("accounts.otp.label")}: </span>
                <code className="onp-secret" data-testid="one-time-password">
                  {issued.password}
                </code>
              </p>
              <button type="button" className="ops-btn ops-btn--primary ops-btn--md" onClick={() => setIssued(null)}>
                {t("accounts.otp.dismiss")}
              </button>
            </div>
          </Card>
        ) : null}

        {confirm ? (
          <Card as="section" variant="focal" className="ops-card glass-thick" aria-labelledby={`${ids}-cf`}>
            <div tabIndex={-1} ref={dialogRef} className="onp-issued__body">
              <h2 className="onp-group__title" id={`${ids}-cf`}>
                {t("accounts.action.for", { action: t(confirm.kind === "reset" ? "accounts.action.reset" : "accounts.action.close"), username: confirm.account.username })}
              </h2>
              <p>{t(confirm.kind === "reset" ? "accounts.confirm.reset" : "accounts.confirm.close", { username: confirm.account.username })}</p>
              <div className="ops-actions">
                <button
                  type="button"
                  className={confirm.kind === "close" ? "ops-btn ops-btn--danger ops-btn--md" : "ops-btn ops-btn--primary ops-btn--md"}
                  disabled={busy}
                  onClick={() =>
                    void (confirm.kind === "reset"
                      ? run(() => adminApi.accounts.reset(confirm.account.id), confirm.account.username)
                      : run(() => adminApi.accounts.close(confirm.account.id), confirm.account.username, "accounts.done.closed"))
                  }
                >
                  {t("accounts.confirm.yes")}
                </button>
                <button type="button" className="ops-btn ops-btn--secondary ops-btn--md" disabled={busy} onClick={() => setConfirm(null)}>
                  {t("accounts.cancel")}
                </button>
              </div>
            </div>
          </Card>
        ) : null}

        {editing ? (
          <Card as="section" variant="focal" className="ops-card glass-thick" aria-labelledby={`${ids}-er`}>
            <div tabIndex={-1} ref={dialogRef} className="onp-issued__body">
              <h2 className="onp-group__title" id={`${ids}-er`}>
                {t("accounts.roles.title", { username: editing.username })}
              </h2>
              <form
                className="ops-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (editRoles.length === 0) return setMessage({ ok: false, text: t("accounts.add.need.role") });
                  void run(() => adminApi.accounts.setRoles(editing.id, editRoles), editing.username, "accounts.done.roles");
                }}
              >
                <fieldset className="onp-roles">
                  <legend>{t("accounts.add.roles")}</legend>
                  {(data?.roles ?? []).map((r) => (
                    <label key={r} className="ops-check">
                      <input type="checkbox" checked={editRoles.includes(r)} onChange={() => setEditRoles((list) => toggle(list, r))} />
                      {roleName(r)}
                    </label>
                  ))}
                </fieldset>
                <div className="ops-actions">
                  <button type="submit" className="ops-btn ops-btn--primary ops-btn--md" disabled={busy}>
                    {t("accounts.roles.save")}
                  </button>
                  <button type="button" className="ops-btn ops-btn--secondary ops-btn--md" disabled={busy} onClick={() => setEditing(null)}>
                    {t("accounts.cancel")}
                  </button>
                </div>
              </form>
            </div>
          </Card>
        ) : null}

        {load.status === "loading" ? <Skeleton variant="card" label={t("app.loading")} /> : null}
        {load.status === "error" ? <InlineError title={t("accounts.loadError")} reason={load.text} onRetry={reload} retryLabel={t("app.retry")} /> : null}

        {data && data.pending.length > 0 ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-pd`}>
            <h2 className="onp-group__title" id={`${ids}-pd`}>
              {t("accounts.pending.title")}
            </h2>
            <ul className="onp-pending">
              {data.pending.map((a) => {
                const mine = a.requested_by === me;
                const title = t(`accounts.kind.${a.kind}` as MessageKey, { target: nameOf(a) });
                return (
                  <li key={a.action_id}>
                    <div>
                      <p className="onp-pending__title">
                        {title}
                        {a.payload.roles ? ` (${a.payload.roles.map(roleName).join(", ")})` : ""}
                      </p>
                      <p className="onp-hint">
                        {t("accounts.pending.expires", { until: fmtDateTime(a.expires_at) })}
                        {mine ? ` · ${t("accounts.pending.yours")}` : ""}
                      </p>
                    </div>
                    {canManage ? (
                      <div className="ops-actions">
                        {mine ? null : (
                          <button type="button" className="ops-btn ops-btn--primary ops-btn--md" disabled={busy} aria-label={`${t("accounts.pending.approve")}: ${title}`} onClick={() => void run(() => adminApi.accounts.approve(a.action_id), nameOf(a))}>
                            {t("accounts.pending.approve")}
                          </button>
                        )}
                        <button type="button" className="ops-btn ops-btn--secondary ops-btn--md" disabled={busy} aria-label={`${t(mine ? "accounts.pending.withdraw" : "accounts.pending.reject")}: ${title}`} onClick={() => void run(() => adminApi.accounts.reject(a.action_id), nameOf(a))}>
                          {t(mine ? "accounts.pending.withdraw" : "accounts.pending.reject")}
                        </button>
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          </Card>
        ) : null}

        {data ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-tb`}>
            <h2 className="onp-group__title" id={`${ids}-tb`}>
              {t("accounts.table")}
            </h2>
            <DataTable
              id="hesaplar"
              title={t("accounts.table")}
              rows={data.accounts}
              rowKey={(a) => a.id}
              noun="accounts"
              openLabel={(a) => a.username}
              drawer={{
                title: (a) => a.username,
                description: (a) => t(`accounts.status.${a.status}` as MessageKey),
                body: (a) => (
                  <DetailList
                    items={[
                      [t("accounts.col.username"), <code key="u">{a.username}</code>],
                      [t("accounts.col.roles"), a.roles.map(roleName).join(", ")],
                      [t("accounts.col.status"), t(`accounts.status.${a.status}` as MessageKey)],
                      [t("accounts.detail.code"), a.code_enrolled ? t("accounts.detail.code.yes") : t("accounts.detail.code.no")],
                      [t("accounts.col.lastLogin"), when(a.last_login_at)],
                      [t("accounts.detail.created"), fmtDateTime(a.created_at)],
                      [t("accounts.col.sessions"), String(a.open_sessions)],
                      [t("accounts.detail.otpUntil"), a.one_time_password_expires_at ? fmtDateTime(a.one_time_password_expires_at) : ""],
                      [t("accounts.detail.lockedUntil"), a.locked_until ? fmtDateTime(a.locked_until) : ""],
                    ]}
                  />
                ),
              }}
              bulk={
                canManage
                  ? [
                      {
                        id: "sessions",
                        label: t("accounts.action.endSessions"),
                        confirm: true,
                        enabled: (rows) => rows.some((a) => a.open_sessions > 0 && a.id !== me),
                        run: async (rows) => {
                          const targets = rows.filter((a) => a.open_sessions > 0 && a.id !== me);
                          let ok = 0;
                          for (const a of targets) {
                            try {
                              await adminApi.accounts.endSessions(a.id);
                              ok += 1;
                            } catch {
                              // counted below
                            }
                          }
                          reload();
                          return { ok, failed: targets.length - ok };
                        },
                      },
                    ]
                  : undefined
              }
              columns={[
                {
                  id: "username",
                  header: t("accounts.col.username"),
                  value: (a) => a.username,
                  cell: (a) => (
                    <>
                      <code>{a.username}</code>
                      {a.id === me ? <span className="onp-chip">{t("accounts.you")}</span> : null}
                    </>
                  ),
                },
                { id: "roles", header: t("accounts.col.roles"), value: (a) => a.roles.map(roleName).join(", "), filter: "text" },
                {
                  id: "status",
                  header: t("accounts.col.status"),
                  value: (a) => t(`accounts.status.${a.status}` as MessageKey),
                  filter: "select",
                  cell: (a) => <StatusBadge status={BADGE[a.status] ?? "neutral"} label={t(`accounts.status.${a.status}` as MessageKey)} />,
                },
                { id: "login", header: t("accounts.col.lastLogin"), value: (a) => when(a.last_login_at), sortValue: (a) => a.last_login_at ?? "", nowrap: true },
                { id: "sessions", header: t("accounts.col.sessions"), value: (a) => a.open_sessions, align: "end" },
                ...(canManage
                  ? [
                      {
                        id: "actions",
                        header: t("accounts.col.actions"),
                        sortable: false,
                        csv: false,
                        cell: (a: Account) => {
                          const self = a.id === me;
                          const act = (key: MessageKey) => t("accounts.action.for", { action: t(key), username: a.username });
                          return (
                            <div className="onp-rowactions">
                              <button type="button" className="ops-btn ops-btn--tertiary ops-btn--sm" disabled={busy} aria-label={act("accounts.action.reset")} onClick={() => setConfirm({ kind: "reset", account: a })}>
                                {t("accounts.action.reset")}
                              </button>
                              {self ? null : (
                                <button
                                  type="button"
                                  className="ops-btn ops-btn--tertiary ops-btn--sm"
                                  disabled={busy}
                                  aria-label={act("accounts.action.roles")}
                                  onClick={() => {
                                    setEditRoles(a.roles);
                                    setEditing(a);
                                  }}
                                >
                                  {t("accounts.action.roles")}
                                </button>
                              )}
                              {a.status === "closed" || a.status === "locked" ? (
                                <button type="button" className="ops-btn ops-btn--tertiary ops-btn--sm" disabled={busy} aria-label={act("accounts.action.reopen")} onClick={() => void run(() => adminApi.accounts.reopen(a.id), a.username, "accounts.done.reopened")}>
                                  {t("accounts.action.reopen")}
                                </button>
                              ) : null}
                              {self || a.status === "closed" ? null : (
                                <button type="button" className="ops-btn ops-btn--tertiary ops-btn--sm" disabled={busy} aria-label={act("accounts.action.close")} onClick={() => setConfirm({ kind: "close", account: a })}>
                                  {t("accounts.action.close")}
                                </button>
                              )}
                              {a.open_sessions > 0 ? (
                                <button type="button" className="ops-btn ops-btn--tertiary ops-btn--sm" disabled={busy} aria-label={act("accounts.action.endSessions")} onClick={() => void endSessions(a)}>
                                  {t("accounts.action.endSessions")}
                                </button>
                              ) : null}
                            </div>
                          );
                        },
                      },
                    ]
                  : []),
              ]}
            />
            <p className="onp-hint">{t("accounts.recover")}</p>
          </Card>
        ) : null}

        {data && canManage ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-ad`}>
            <h2 className="onp-group__title" id={`${ids}-ad`}>
              {t("accounts.add.title")}
            </h2>
            <form className="ops-form onp-add" onSubmit={(e) => void add(e)}>
              <label htmlFor={`${ids}-un`}>
                {t("accounts.add.username")}
                <input id={`${ids}-un`} name="username" type="text" autoComplete="off" autoCapitalize="none" spellCheck={false} required minLength={3} maxLength={64} pattern="[a-z0-9][a-z0-9._\-]{2,63}" aria-describedby={`${ids}-unh`} value={username} onChange={(e) => setUsername(e.target.value)} />
              </label>
              <p className="onp-hint" id={`${ids}-unh`}>
                {t("accounts.add.username.hint")}
              </p>
              <fieldset className="onp-roles">
                <legend>{t("accounts.add.roles")}</legend>
                {data.roles.map((r) => (
                  <label key={r} className="ops-check">
                    <input type="checkbox" checked={roles.includes(r)} onChange={() => setRoles((list) => toggle(list, r))} />
                    {roleName(r)}
                  </label>
                ))}
              </fieldset>
              <div className="ops-actions">
                <button type="submit" className="ops-btn ops-btn--primary ops-btn--md" disabled={busy}>
                  {t("accounts.add.submit")}
                </button>
              </div>
            </form>
          </Card>
        ) : null}
      </div>
    </>
  );
}
