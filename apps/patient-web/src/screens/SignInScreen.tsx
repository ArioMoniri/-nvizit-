"use client";
import { VoiceOrb } from "@onvizit/ui";
import { apiUrl } from "@onvizit/ui/runtime";
import { tr } from "@/i18n/tr";
import { Shell } from "@/components/Shell";

const HIGHLIGHT = "kısa bir ön görüşme";

/** P1 Giriş — calm attract screen for the idle booth; staff signs in through the BFF (Keycloak `staff` realm). */
export default function SignInScreen({ notice }: { notice: string | null }) {
  const [before, after] = tr.signin.body.split(HIGHLIGHT);
  const steps = [tr.welcome.step1, tr.welcome.step2, tr.welcome.step3];
  return (
    <Shell wash="ambient">
      <section className="pw-welcome" aria-labelledby="welcome-title">
        <div className="pw-welcome__orb" aria-hidden="true">
          <VoiceOrb size={280} state="idle" showLabel={false} />
        </div>
        <div className="pw-head">
          <p className="pw-meta pw-dotlabel">{tr.signin.meta}</p>
          <h1 className="pw-title pw-title--hero" id="welcome-title">
            {tr.signin.title}
          </h1>
          <p className="pw-lead">
            {after !== undefined ? (
              <>
                {before}
                <span className="pw-hl">{HIGHLIGHT}</span>
                {after}
              </>
            ) : (
              tr.signin.body
            )}
          </p>
        </div>
        <div className="pw-steps">
          <p className="pw-meta">{tr.welcome.steps}</p>
          <ol className="pw-steps__list">
            {steps.map((s, i) => (
              <li key={s} className="pw-step glass" data-section={["story", "questions", "summary"][i]}>
                <span className="pw-step__n" aria-hidden="true">
                  {i + 1}
                </span>
                {s}
              </li>
            ))}
          </ol>
        </div>
        {notice ? (
          <p className="pw-notice" role="status">
            {notice}
          </p>
        ) : null}
        {/* A plain link: the BFF answers with a redirect to the staff identity provider. */}
        <a className="ov-btn ov-btn--primary ov-btn--booth" href={apiUrl("/bff/auth/login")}>
          <span className="ov-btn__label">{tr.signin.button}</span>
        </a>
      </section>
    </Shell>
  );
}
