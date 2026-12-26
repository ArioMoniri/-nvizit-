"use client";
/**
 * Sign-in of the on-prem admin panel: username and password, then the one-time code, sent to the API in
 * one request. The first sign-in with a one-time password continues with a new password and the
 * authenticator setup. The page never learns whether a username exists: the code step is always shown
 * and every refusal has the same text.
 */
import { useSearchParams } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { BrandMark, OrbHalo } from "@onvizit/ui/brand";
import { NavIcon } from "@/components/NavIcon";
import { Button, Card, CodeInput, Field, Input } from "@/components/ui";
import { adminApi, type AuthInfo, type Enrolment } from "@/lib/adminApi";
import { safeReturnTo } from "@/server/returnTo";
import { errorText, LanguageSwitch, useI18n, type MessageKey } from "./i18n";
import { QrCode } from "./QrCode";
import { nextEmptyField, useTypeAnywhere } from "./typeAnywhere";
import { ClockSkewNote, Warnings } from "./session";

type Step = "checking" | "credentials" | "code" | "enrol";
/** The field a "please fill this in" message is about: it is marked invalid and points at the message. */
type Need = "username" | "password" | "code" | "newPassword" | "repeat";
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
  const [invalid, setInvalid] = useState<Need | null>(null);
  const [busy, setBusy] = useState(false);
  const ids = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const alert = useRef<HTMLDivElement>(null);
  const card = useRef<HTMLElement>(null);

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

  // On-site spec D1: the sign-in starts in its first empty field (kullanıcı adı, then şifre; the code step in
  // the code); the first-sign-in step starts at its heading. A refusal is read out and focused.
  useEffect(() => {
    if (step === "checking") return;
    const field = step === "enrol" ? null : card.current ? nextEmptyField(card.current, "0") : null;
    (field ?? heading.current)?.focus();
  }, [step]);
  // Keys typed while no field has the focus go to the next empty field, the first one kept.
  useTypeAnywhere(card, step !== "checking");
  useEffect(() => {
    if (error) alert.current?.focus();
  }, [error]);

  const fail = (e: unknown, to?: Step) => {
    setInvalid(null);
    setError(errorText(t, lang, e));
    if (to) setStep(to);
  };
  const need = (key: MessageKey, field: Need) => {
    setInvalid(field);
    setError(t(key));
  };
  const clear = () => {
    setInvalid(null);
    setError(null);
  };

  const toCode = (e: FormEvent) => {
    e.preventDefault();
    if (!username.trim()) return need("signIn.need.username", "username");
    if (!password) return need("signIn.need.password", "password");
    clear();
    setCode("");
    setStep("code");
  };

  const signIn = async (withCode: boolean) => {
    if (withCode && !CODE.test(code)) return need("signIn.need.code", "code");
    setBusy(true);
    clear();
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
    if (newPassword.length < MIN_PASSWORD) return need("enrol.need.length", "newPassword");
    if (newPassword !== repeat) return need("enrol.need.match", "repeat");
    if (!CODE.test(code)) return need("signIn.need.code", "code");
    setBusy(true);
    clear();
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
  const msgId = `${ids}-msg`;
  /** A field's state: invalid, and described by the message, when the message is about it. */
  const mark = (field: Need, hint?: string) => ({
    "aria-invalid": invalid === field ? true : undefined,
    "aria-describedby": [hint, invalid === field ? msgId : null].filter(Boolean).join(" ") || undefined,
  });
  const edit = (field: Need) => {
    if (invalid === field) clear();
  };
  /* One live region for the card, inside the form beside the fields: a refusal or a notice is announced
   * as soon as it appears, and takes focus. Only one form is shown at a time. */
  const message = (
    <div
      id={msgId}
      className={error ? "ops-msg ops-msg--danger" : notice ? "ops-msg ops-msg--info" : "ops-msg"}
      role={error ? "alert" : "status"}
      tabIndex={-1}
      ref={alert}
    >
      {error ?? notice}
    </div>
  );
  const stepNo = step === "code" ? 2 : 1;

  return (
    <main ref={card} className="ops-login onp-signin" id="icerik-ana" aria-busy={step === "checking" || busy}>
      <Card variant="focal" padding="lg" className={step === "enrol" ? "ops-login__card onp-signin__card onp-signin__card--wide" : "ops-login__card onp-signin__card"}>
        <OrbHalo className="ops-login__halo" />
        <div className="onp-signin__top">
          {/* Owner decision 156: the Ö-orb logo (its orb turns), and the halo around this card. */}
          <p className="onp-signin__brand">
            <BrandMark variant="wordmark" live size={20} />
            <span className="onp-signin__product">· {t("app.panel")}</span>
          </p>
          <LanguageSwitch />
        </div>

        <div className="onp-signin__head">
          {/* While the panel checks the session the row keeps its room (hidden), so the form arriving does not move the title. */}
          {step === "credentials" || step === "code" || step === "checking" ? (
            <div className="onp-signin__progress" style={step === "checking" ? { visibility: "hidden" } : undefined} aria-hidden={step === "checking" ? true : undefined}>
              {step === "code" ? (
                <Button
                  variant="tertiary"
                  size="sm"
                  className="onp-signin__back"
                  disabled={busy}
                  icon={<NavIcon id="geri" size={16} />}
                  onClick={() => {
                    clear();
                    setStep("credentials");
                  }}
                >
                  {t("signIn.back")}
                </Button>
              ) : null}
              <p className="onp-step">{t("signIn.step", { n: stepNo })}</p>
              <span className="onp-signin__bar" data-step={stepNo} aria-hidden="true">
                <span />
                <span />
              </span>
            </div>
          ) : null}
          <h1 className="ops-login__title" tabIndex={-1} ref={heading}>
            {title}
          </h1>
        </div>
        <Warnings codes={info.warnings.map((w) => w.code)} />
        <ClockSkewNote skewS={info.clock_skew_s} />
        {probeState ? (
          <p className={probeState === "sent" ? "ops-msg ops-msg--success" : "ops-msg ops-msg--danger"} role="status">
            {t(probeState === "sent" ? "signIn.clockProbe.sent" : "signIn.clockProbe.failed")}
          </p>
        ) : null}

        {step === "credentials" ? (
          <form className="onp-signin__form" onSubmit={toCode} noValidate>
            <p className="ops-login__text">{t("signIn.lead")}</p>
            {message}
            <Field id={`${ids}-u`} label={t("signIn.username")}>
              <Input
                id={`${ids}-u`}
                name="username"
                type="text"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                maxLength={64}
                required
                value={username}
                onChange={(e) => {
                  edit("username");
                  setUsername(e.target.value);
                }}
                {...mark("username")}
              />
            </Field>
            <Field id={`${ids}-p`} label={t("signIn.password")}>
              <Input
                id={`${ids}-p`}
                name="password"
                type="password"
                autoComplete="current-password"
                maxLength={256}
                required
                value={password}
                onChange={(e) => {
                  edit("password");
                  setPassword(e.target.value);
                }}
                {...mark("password")}
              />
            </Field>
            <Button type="submit" variant="primary" size="lg" fullWidth>
              {t("signIn.continue")}
            </Button>
          </form>
        ) : null}

        {step === "code" ? (
          <form
            className="onp-signin__form"
            onSubmit={(e) => {
              e.preventDefault();
              void signIn(true);
            }}
            noValidate
          >
            <p className="ops-login__text">{t("signIn.code.lead")}</p>
            {message}
            <Field id={`${ids}-c`} label={t("signIn.code")} hint={t("signIn.code.hint")}>
              <CodeInput
                id={`${ids}-c`}
                name="code"
                value={code}
                onChange={(v) => {
                  edit("code");
                  setCode(v);
                }}
                {...mark("code", `${ids}-c-hint`)}
              />
            </Field>
            <Button type="submit" variant="primary" size="lg" fullWidth loading={busy}>
              {busy ? t("signIn.submitting") : t("signIn.submit")}
            </Button>
            <div className="onp-signin__alt">
              <p className="onp-signin__alt-lead">{t("signIn.firstTime.lead")}</p>
              <Button variant="tertiary" size="sm" disabled={busy} onClick={() => void signIn(false)}>
                {t("signIn.firstTime")}
              </Button>
            </div>
          </form>
        ) : null}

        {step === "enrol" && enrolment ? (
          <form className="onp-signin__form" onSubmit={(e) => void enrol(e)} noValidate>
            <p className="ops-login__text">{t("enrol.lead")}</p>
            <div className="onp-enrol">
              <section className="onp-enrol__qr" aria-labelledby={`${ids}-s1`}>
                <h2 className="onp-enrol__step" id={`${ids}-s1`}>
                  {t("enrol.step1")}
                </h2>
                <div className="onp-enrol__code">
                  <QrCode value={enrolment.otpauth_uri} label={t("enrol.qrAlt")} size={176} />
                </div>
                <p className="onp-hint">{t("enrol.manual")}</p>
                <p className="onp-enrol__secret">
                  <span className="ops-visually-hidden">{t("enrol.secret")}: </span>
                  <code className="onp-secret">{enrolment.totp_secret.replace(/(.{4})/g, "$1 ").trim()}</code>
                </p>
                <div className="onp-enrol__renew">
                  <Button
                    variant="tertiary"
                    size="sm"
                    disabled={busy}
                    aria-describedby={`${ids}-nc`}
                    onClick={() => {
                      clear();
                      void beginEnrolment(true).catch((e: unknown) => fail(e));
                    }}
                  >
                    {t("enrol.newCode")}
                  </Button>
                  <p className="onp-hint" id={`${ids}-nc`}>
                    {t("enrol.newCode.hint")}
                  </p>
                </div>
              </section>
              <div className="onp-enrol__fields">
                <h2 className="onp-enrol__step">{t("enrol.step2")}</h2>
                <Field id={`${ids}-n`} label={t("enrol.newPassword")} hint={t("enrol.newPassword.hint")}>
                  <Input
                    id={`${ids}-n`}
                    name="new-password"
                    type="password"
                    autoComplete="new-password"
                    minLength={MIN_PASSWORD}
                    maxLength={256}
                    required
                    value={newPassword}
                    onChange={(e) => {
                      edit("newPassword");
                      setNewPassword(e.target.value);
                    }}
                    {...mark("newPassword", `${ids}-n-hint`)}
                  />
                </Field>
                <Field id={`${ids}-r`} label={t("enrol.repeat")}>
                  <Input
                    id={`${ids}-r`}
                    name="new-password-repeat"
                    type="password"
                    autoComplete="new-password"
                    maxLength={256}
                    required
                    value={repeat}
                    onChange={(e) => {
                      edit("repeat");
                      setRepeat(e.target.value);
                    }}
                    {...mark("repeat")}
                  />
                </Field>
                <h2 className="onp-enrol__step">{t("enrol.step3")}</h2>
                <Field id={`${ids}-ec`} label={t("signIn.code")}>
                  <CodeInput
                    id={`${ids}-ec`}
                    name="code"
                    value={code}
                    onChange={(v) => {
                      edit("code");
                      setCode(v);
                    }}
                    {...mark("code")}
                  />
                </Field>
                {message}
                <Button type="submit" variant="primary" size="lg" fullWidth loading={busy}>
                  {t("enrol.submit")}
                </Button>
              </div>
            </div>
          </form>
        ) : null}
      </Card>
    </main>
  );
}
