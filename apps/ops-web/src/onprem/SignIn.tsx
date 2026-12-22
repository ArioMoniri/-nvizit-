"use client";
/**
 * Sign-in of the on-prem admin panel: username and password, then the one-time code, sent to the API in
 * one request. The first sign-in with a one-time password continues with a new password and the
 * authenticator setup. The page never learns whether a username exists: the code step is always shown
 * and every refusal has the same text.
 */
import { Card } from "@onvizit/ui";
import { useSearchParams } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { adminApi, type AuthInfo, type Enrolment } from "@/lib/adminApi";
import { safeReturnTo } from "@/server/returnTo";
import { errorText, LanguageSwitch, useI18n, type MessageKey } from "./i18n";
import { QrCode } from "./QrCode";
import { ClockSkewNote, Warnings } from "./session";

type Step = "checking" | "credentials" | "code" | "enrol";
const MIN_PASSWORD = 14;
const CODE = /^\d{6}$/;

/** Where to go after sign-in: the remembered page, never the sign-in page itself or another site. */
export function returnTarget(raw: string | null): string {
  const back = safeReturnTo(raw);
  return back.startsWith("/giris") || back.startsWith("/admin/") ? "/" : back;
}

type Props = { info: AuthInfo; navigate?: (href: string) => void };

export function SignIn({ info, navigate = (href) => window.location.assign(href) }: Props) {
  const { t, lang } = useI18n();
  const sp = useSearchParams();
  const back = returnTarget(sp.get("geri"));
  const reason = sp.get("neden");
  const probe = sp.get("saat");
  const [probeState, setProbeState] = useState<"sent" | "failed" | null>(null);
  const [step, setStep] = useState<Step>("checking");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [enrolment, setEnrolment] = useState<Enrolment | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ids = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const alert = useRef<HTMLDivElement>(null);

  const beginEnrolment = async (fresh = false) => {
    setEnrolment(await adminApi.firstLoginBegin(fresh));
    setCode("");
    setStep("enrol");
  };

  // A reload in the middle of the first sign-in, or a visit with a live session, continues where it was.
  useEffect(() => {
    let live = true;
    adminApi
      .currentSession()
      .then(async (session) => {
        if (!live) return;
        if (session?.status === "ok") return navigate(back);
        if (session?.status === "password_change_required") return beginEnrolment();
        setStep("credentials");
      })
      .catch(() => live && setStep("credentials"));
    return () => {
      live = false;
    };
    // Once per visit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Opened from root's `onvizitctl auth clock-offset --from-browser` link: report this browser's time once.
  // It changes nothing on the server; root decides at the terminal.
  useEffect(() => {
    if (!probe || !/^[A-Za-z0-9_-]{20,128}$/.test(probe)) return;
    let live = true;
    adminApi
      .clockProbe(probe, Date.now())
      .then(() => live && setProbeState("sent"))
      .catch(() => live && setProbeState("failed"));
    return () => {
      live = false;
    };
    // Once per visit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Each step starts at its heading, and a refusal is read out and focused.
  useEffect(() => {
    if (step !== "checking") heading.current?.focus();
  }, [step]);
  useEffect(() => {
    if (error) alert.current?.focus();
  }, [error]);

  const fail = (e: unknown, to?: Step) => {
    setError(errorText(t, lang, e));
    if (to) setStep(to);
  };
  const need = (key: MessageKey) => setError(t(key));

  const toCode = (e: FormEvent) => {
    e.preventDefault();
    if (!username.trim()) return need("signIn.need.username");
    if (!password) return need("signIn.need.password");
    setError(null);
    setCode("");
    setStep("code");
  };

  const signIn = async (withCode: boolean) => {
    if (withCode && !CODE.test(code)) return need("signIn.need.code");
    setBusy(true);
    setError(null);
    try {
      const opened = await adminApi.signIn(username.trim(), password, withCode ? code : undefined);
      setPassword("");
      if (opened.status === "ok") return navigate(back);
      await beginEnrolment();
    } catch (e) {
      // Start again from the first step: the password is not kept after a refusal.
      setPassword("");
      setCode("");
      fail(e, "credentials");
    } finally {
      setBusy(false);
    }
  };

  const enrol = async (e: FormEvent) => {
    e.preventDefault();
    if (newPassword.length < MIN_PASSWORD) return need("enrol.need.length");
    if (newPassword !== repeat) return need("enrol.need.match");
    if (!CODE.test(code)) return need("signIn.need.code");
    setBusy(true);
    setError(null);
    try {
      await adminApi.firstLoginComplete(newPassword, code);
      navigate(back);
    } catch (err) {
      setCode("");
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  const notice = !error && step === "credentials" && (reason === "sure" || reason === "cikis") ? t(`signIn.reason.${reason}` as MessageKey) : null;
  const title = step === "enrol" ? t("enrol.title") : step === "code" ? t("signIn.code.title") : t("signIn.title");

  return (
    <main className="ops-login ambient onp-signin" id="icerik-ana" aria-busy={step === "checking" || busy}>
      <Card variant="focal" padding="lg" className={step === "enrol" ? "ops-login__card glass-thick onp-signin__card--wide" : "ops-login__card glass-thick"}>
        <div className="onp-signin__top">
          <p className="ops-login__meta">
            {t("app.name")} · {t("app.panel")}
          </p>
          <LanguageSwitch />
        </div>
        <h1 className="ops-login__title" tabIndex={-1} ref={heading}>
          {title}
        </h1>
        <Warnings codes={info.warnings.map((w) => w.code)} />
        <ClockSkewNote skewS={info.clock_skew_s} />
        {probeState ? (
          <p className={probeState === "sent" ? "onp-ok" : "onp-alert"} role="status">
            {t(probeState === "sent" ? "signIn.clockProbe.sent" : "signIn.clockProbe.failed")}
          </p>
        ) : null}
        {/* One live region for the whole card: a refusal or a notice is announced as soon as it appears. */}
        <div className={error ? "onp-alert" : notice ? "onp-notice" : undefined} role={error ? "alert" : "status"} tabIndex={-1} ref={alert}>
          {error ?? notice}
        </div>

        {step === "credentials" ? (
          <form className="ops-form" onSubmit={toCode} noValidate>
            <p className="ops-login__text">{t("signIn.lead")}</p>
            <p className="onp-step">{t("signIn.step", { n: 1 })}</p>
            <label htmlFor={`${ids}-u`}>
              {t("signIn.username")}
              <input id={`${ids}-u`} name="username" type="text" autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={64} required value={username} onChange={(e) => setUsername(e.target.value)} />
            </label>
            <label htmlFor={`${ids}-p`}>
              {t("signIn.password")}
              <input id={`${ids}-p`} name="password" type="password" autoComplete="current-password" maxLength={256} required value={password} onChange={(e) => setPassword(e.target.value)} />
            </label>
            <button type="submit" className="ov-btn ov-btn--primary ov-btn--md ops-primary ops-login__btn">
              {t("signIn.continue")}
            </button>
          </form>
        ) : null}

        {step === "code" ? (
          <form
            className="ops-form"
            onSubmit={(e) => {
              e.preventDefault();
              void signIn(true);
            }}
            noValidate
          >
            <p className="ops-login__text">{t("signIn.code.lead")}</p>
            <p className="onp-step">{t("signIn.step", { n: 2 })}</p>
            <label htmlFor={`${ids}-c`}>
              {t("signIn.code")}
              <input
                id={`${ids}-c`}
                name="code"
                className="onp-code"
                type="text"
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9]{6}"
                maxLength={6}
                required
                aria-describedby={`${ids}-ch`}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
              />
            </label>
            <p className="onp-hint" id={`${ids}-ch`}>
              {t("signIn.code.hint")}
            </p>
            <div className="ops-actions">
              <button type="submit" className="ov-btn ov-btn--primary ov-btn--md ops-primary" disabled={busy}>
                {busy ? t("signIn.submitting") : t("signIn.submit")}
              </button>
              <button
                type="button"
                className="ov-btn ov-btn--secondary ov-btn--md"
                disabled={busy}
                onClick={() => {
                  setError(null);
                  setStep("credentials");
                }}
              >
                {t("signIn.back")}
              </button>
            </div>
            <button type="button" className="onp-link" disabled={busy} onClick={() => void signIn(false)}>
              {t("signIn.firstTime")}
            </button>
          </form>
        ) : null}

        {step === "enrol" && enrolment ? (
          <form className="ops-form" onSubmit={(e) => void enrol(e)} noValidate>
            <p className="ops-login__text">{t("enrol.lead")}</p>
            <div className="onp-enrol">
              <div className="onp-enrol__qr">
                <p className="onp-enrol__step">{t("enrol.step1")}</p>
                <QrCode value={enrolment.otpauth_uri} label={t("enrol.qrAlt")} />
                <p className="onp-hint">{t("enrol.manual")}</p>
                <p>
                  <span className="ops-visually-hidden">{t("enrol.secret")}: </span>
                  <code className="onp-secret">{enrolment.totp_secret.replace(/(.{4})/g, "$1 ").trim()}</code>
                </p>
                <button
                  type="button"
                  className="onp-link"
                  disabled={busy}
                  onClick={() => {
                    setError(null);
                    void beginEnrolment(true).catch((e: unknown) => fail(e));
                  }}
                >
                  {t("enrol.newCode")}
                </button>
                <p className="onp-hint">{t("enrol.newCode.hint")}</p>
              </div>
              <div className="onp-enrol__fields">
                <p className="onp-enrol__step">{t("enrol.step2")}</p>
                <label htmlFor={`${ids}-n`}>
                  {t("enrol.newPassword")}
                  <input id={`${ids}-n`} name="new-password" type="password" autoComplete="new-password" minLength={MIN_PASSWORD} maxLength={256} required aria-describedby={`${ids}-nh`} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
                </label>
                <p className="onp-hint" id={`${ids}-nh`}>
                  {t("enrol.newPassword.hint")}
                </p>
                <label htmlFor={`${ids}-r`}>
                  {t("enrol.repeat")}
                  <input id={`${ids}-r`} name="new-password-repeat" type="password" autoComplete="new-password" maxLength={256} required value={repeat} onChange={(e) => setRepeat(e.target.value)} />
                </label>
                <p className="onp-enrol__step">{t("enrol.step3")}</p>
                <label htmlFor={`${ids}-ec`}>
                  {t("signIn.code")}
                  <input
                    id={`${ids}-ec`}
                    name="code"
                    className="onp-code"
                    type="text"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    pattern="[0-9]{6}"
                    maxLength={6}
                    required
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                  />
                </label>
                <button type="submit" className="ov-btn ov-btn--primary ov-btn--md ops-primary ops-login__btn" disabled={busy}>
                  {t("enrol.submit")}
                </button>
              </div>
            </div>
          </form>
        ) : null}
      </Card>
    </main>
  );
}
