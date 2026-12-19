"use client";
import { Card, PageHeader } from "@onvizit/ui";
import { fmtTime } from "@onvizit/ui/format";
import { useId, useState, type FormEvent } from "react";
import { adminApi, isAdminApiError, type Enrolment } from "@/lib/adminApi";
import { errorText, translateOr, useI18n, type MessageKey } from "@/onprem/i18n";
import { QrCode } from "@/onprem/QrCode";
import { useAdminSession } from "@/onprem/session";

type Message = { ok: boolean; text: string };
const MIN_PASSWORD = 14;
const CODE = /^\d{6}$/;

function CodeInput({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  return <input id={id} className="onp-code" type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={value} onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, 6))} />;
}

function Result({ message }: { message: Message | null }) {
  return (
    <div role={message && !message.ok ? "alert" : "status"} className={message ? (message.ok ? "onp-ok" : "onp-alert") : undefined}>
      {message?.text}
    </div>
  );
}

/** The signed-in account: this session, own password, own authenticator app. */
export function MyAccountScreen() {
  const { t, lang } = useI18n();
  const { info } = useAdminSession();
  const ids = useId();
  const say = (e: unknown): Message | null => (isAdminApiError(e) && e.status === 401 ? null : { ok: false, text: errorText(t, lang, e) });
  const need = (key: MessageKey): Message => ({ ok: false, text: t(key) });

  const [sessionMsg, setSessionMsg] = useState<Message | null>(null);
  const [pw, setPw] = useState({ current: "", code: "", next: "", repeat: "" });
  const [pwMsg, setPwMsg] = useState<Message | null>(null);
  const [move, setMove] = useState({ current: "", code: "", fresh: "" });
  const [enrolment, setEnrolment] = useState<Enrolment | null>(null);
  const [moveMsg, setMoveMsg] = useState<Message | null>(null);
  const [busy, setBusy] = useState(false);

  const guarded = async (work: () => Promise<void>, report: (m: Message | null) => void) => {
    setBusy(true);
    report(null);
    try {
      await work();
    } catch (e) {
      report(say(e));
    } finally {
      setBusy(false);
    }
  };

  const endOthers = () =>
    guarded(async () => {
      const { revoked } = await adminApi.accounts.endSessions(info.sub);
      setSessionMsg({ ok: true, text: t("me.session.ended", { count: revoked }) });
    }, setSessionMsg);

  const changePassword = (e: FormEvent) => {
    e.preventDefault();
    if (pw.next.length < MIN_PASSWORD) return setPwMsg(need("enrol.need.length"));
    if (pw.next !== pw.repeat) return setPwMsg(need("enrol.need.match"));
    if (!CODE.test(pw.code)) return setPwMsg(need("signIn.need.code"));
    void guarded(async () => {
      await adminApi.changePassword(pw.current, pw.code, pw.next);
      setPw({ current: "", code: "", next: "", repeat: "" });
      setPwMsg({ ok: true, text: t("me.password.done") });
    }, setPwMsg);
  };

  const beginMove = (e: FormEvent) => {
    e.preventDefault();
    if (!CODE.test(move.code)) return setMoveMsg(need("signIn.need.code"));
    void guarded(async () => {
      setEnrolment(await adminApi.codeChangeBegin(move.current, move.code));
      setMove({ current: "", code: "", fresh: "" });
    }, setMoveMsg);
  };

  const completeMove = (e: FormEvent) => {
    e.preventDefault();
    if (!CODE.test(move.fresh)) return setMoveMsg(need("signIn.need.code"));
    void guarded(async () => {
      await adminApi.codeChangeComplete(move.fresh);
      setEnrolment(null);
      setMove({ current: "", code: "", fresh: "" });
      setMoveMsg({ ok: true, text: t("me.code.done") });
    }, setMoveMsg);
  };

  const roles = info.roles.map((r) => translateOr(lang, `role.${r}`, r)).join(", ");
  return (
    <>
      <PageHeader className="ops-header" module="ops" meta={t("me.meta", { username: info.username, roles })} title={t("me.title")} />
      <div className="onp-page">
        <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-s`}>
          <h2 className="onp-group__title" id={`${ids}-s`}>
            {t("me.session.title")}
          </h2>
          <p>
            {t("me.session.idle", { minutes: Math.round(info.idle_timeout_s / 60) })} {t("me.session.until", { until: fmtTime(info.expires_at) })}
          </p>
          <Result message={sessionMsg} />
          <div className="ops-actions">
            <button type="button" className="ov-btn ov-btn--secondary ov-btn--md" disabled={busy} onClick={() => void endOthers()}>
              {t("me.session.endOthers")}
            </button>
          </div>
        </Card>

        <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-p`}>
          <h2 className="onp-group__title" id={`${ids}-p`}>
            {t("me.password.title")}
          </h2>
          <form className="ops-form onp-narrow" onSubmit={changePassword} noValidate>
            <label htmlFor={`${ids}-pc`}>
              {t("me.current")}
              <input id={`${ids}-pc`} type="password" autoComplete="current-password" maxLength={256} required value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} />
            </label>
            <label htmlFor={`${ids}-pn`}>
              {t("enrol.newPassword")}
              <input id={`${ids}-pn`} type="password" autoComplete="new-password" minLength={MIN_PASSWORD} maxLength={256} required aria-describedby={`${ids}-pnh`} value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} />
            </label>
            <p className="onp-hint" id={`${ids}-pnh`}>
              {t("enrol.newPassword.hint")}
            </p>
            <label htmlFor={`${ids}-pr`}>
              {t("enrol.repeat")}
              <input id={`${ids}-pr`} type="password" autoComplete="new-password" maxLength={256} required value={pw.repeat} onChange={(e) => setPw({ ...pw, repeat: e.target.value })} />
            </label>
            <label htmlFor={`${ids}-pk`}>
              {t("me.code")}
              <CodeInput id={`${ids}-pk`} value={pw.code} onChange={(code) => setPw({ ...pw, code })} />
            </label>
            <Result message={pwMsg} />
            <div className="ops-actions">
              <button type="submit" className="ov-btn ov-btn--primary ov-btn--md ops-primary" disabled={busy}>
                {t("me.password.submit")}
              </button>
            </div>
          </form>
        </Card>

        <Card as="section" className="ops-card glass-thick" aria-labelledby={`${ids}-c`}>
          <h2 className="onp-group__title" id={`${ids}-c`}>
            {t("me.code.title")}
          </h2>
          <p className="onp-hint">{t("me.code.lead")}</p>
          {enrolment ? (
            <form className="ops-form onp-narrow" onSubmit={completeMove} noValidate>
              <QrCode value={enrolment.otpauth_uri} label={t("enrol.qrAlt")} />
              <p className="onp-hint">{t("enrol.manual")}</p>
              <p>
                <span className="ops-visually-hidden">{t("enrol.secret")}: </span>
                <code className="onp-secret">{enrolment.totp_secret.replace(/(.{4})/g, "$1 ").trim()}</code>
              </p>
              <label htmlFor={`${ids}-cf`}>
                {t("me.code.new")}
                <CodeInput id={`${ids}-cf`} value={move.fresh} onChange={(fresh) => setMove({ ...move, fresh })} />
              </label>
              <Result message={moveMsg} />
              <div className="ops-actions">
                <button type="submit" className="ov-btn ov-btn--primary ov-btn--md ops-primary" disabled={busy}>
                  {t("me.code.complete")}
                </button>
              </div>
            </form>
          ) : (
            <form className="ops-form onp-narrow" onSubmit={beginMove} noValidate>
              <label htmlFor={`${ids}-cc`}>
                {t("me.current")}
                <input id={`${ids}-cc`} type="password" autoComplete="current-password" maxLength={256} required value={move.current} onChange={(e) => setMove({ ...move, current: e.target.value })} />
              </label>
              <label htmlFor={`${ids}-ck`}>
                {t("me.code")}
                <CodeInput id={`${ids}-ck`} value={move.code} onChange={(code) => setMove({ ...move, code })} />
              </label>
              <Result message={moveMsg} />
              <div className="ops-actions">
                <button type="submit" className="ov-btn ov-btn--secondary ov-btn--md" disabled={busy}>
                  {t("me.code.begin")}
                </button>
              </div>
            </form>
          )}
        </Card>
      </div>
    </>
  );
}
