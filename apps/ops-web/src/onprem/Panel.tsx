"use client";
/**
 * The two places where the static build has to know how it signs in: the console shell and the sign-in
 * page. With local accounts (the pod) the on-prem panel is shown; otherwise the console's
 * identity-server flow, unchanged.
 */
import { RuntimeConfigGate } from "@onvizit/ui/runtime";
import type { ReactNode } from "react";
import { LoginScreen } from "@/components/LoginCard";
import { SessionShell } from "@/components/SessionShell";
import { AuthModeSwitch } from "./authMode";
import { I18nProvider } from "./i18n";
import { PanelShell } from "./session";
import { SignIn } from "./SignIn";

export function ConsoleOrPanel({ children }: { children: ReactNode }) {
  return (
    <RuntimeConfigGate>
      <AuthModeSwitch
        bff={<SessionShell>{children}</SessionShell>}
        local={(info) => (
          <I18nProvider>
            <PanelShell clockSkewS={info.clock_skew_s ?? null}>{children}</PanelShell>
          </I18nProvider>
        )}
      />
    </RuntimeConfigGate>
  );
}

export function LoginOrSignIn() {
  return (
    <RuntimeConfigGate>
      <AuthModeSwitch
        bff={<LoginScreen />}
        local={(info) => (
          <I18nProvider>
            <SignIn info={info} />
          </I18nProvider>
        )}
      />
    </RuntimeConfigGate>
  );
}
