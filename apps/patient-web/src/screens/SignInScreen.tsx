"use client";
import { Button } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { LanguageSelect, ScreenHead, Shell } from "@/components/Shell";

/** P1 Giriş — calm welcome; staff signs in through the BFF (Keycloak `staff` realm). */
export default function SignInScreen({ notice }: { notice: string | null }) {
  return (
    <Shell right={<LanguageSelect />}>
      <section className="pw-welcome" aria-labelledby="welcome-title">
        <div className="pw-welcome__wash" aria-hidden="true" />
        <ScreenHead meta={tr.signin.meta} title={tr.signin.title} body={tr.signin.body} id="welcome-title" />
        {notice ? (
          <p className="pw-notice" role="status">
            {notice}
          </p>
        ) : null}
        <Button variant="primary" size="booth" onClick={() => window.location.assign("/bff/auth/login")}>
          {tr.signin.button}
        </Button>
      </section>
    </Shell>
  );
}
