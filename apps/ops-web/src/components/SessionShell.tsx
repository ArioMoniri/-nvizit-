"use client";
import { EmptyState } from "@onvizit/ui";
import { apiUrl, credentialsMode } from "@onvizit/ui/runtime";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { roleLabel } from "@/lib/labels";
import { Shell } from "./Shell";

type Who = { name: string; roles: string[] };
type State = { status: "loading" } | { status: "ready"; who: Who } | { status: "error" } | { status: "signed-out" };

function parseWho(body: unknown): Who | null {
  if (typeof body !== "object" || body === null) return null;
  const { name, roles } = body as { name?: unknown; roles?: unknown };
  if (typeof name !== "string" || !name || !Array.isArray(roles)) return null;
  return { name, roles: roles.filter((r): r is string => typeof r === "string") };
}

/**
 * Static build: the console layout cannot read the session cookie on a server, so it asks the gateway
 * (`GET /bff/session` → `{ name, roles }`, 401 without a session). Nothing of the console is rendered
 * before the answer; the data behind every screen is still authorised per request by `/bff/ops/*`.
 */
export function SessionShell({ children, navigate = (href) => window.location.assign(href) }: { children: ReactNode; navigate?: (href: string) => void }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => {
    setState({ status: "loading" });
    setAttempt((n) => n + 1);
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    fetch(apiUrl("/bff/session"), { signal: ctrl.signal, cache: "no-store", credentials: credentialsMode(), headers: { Accept: "application/json" } })
      .then(async (r) => {
        if (r.status === 401) {
          setState({ status: "signed-out" });
          const back = window.location.pathname + window.location.search;
          navigate(`/giris/?neden=sure&geri=${encodeURIComponent(back)}`);
          return;
        }
        const who = r.ok ? parseWho(await r.json()) : null;
        setState(who ? { status: "ready", who } : { status: "error" });
      })
      .catch((e: unknown) => {
        if ((e as { name?: string }).name !== "AbortError") setState({ status: "error" });
      });
    return () => ctrl.abort();
    // `navigate` is a stable default in the app; tests pass their own once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt]);

  if (state.status === "ready") {
    return (
      <Shell name={state.who.name} roles={state.who.roles.map(roleLabel).join(", ")}>
        {children}
      </Shell>
    );
  }
  if (state.status === "error") {
    return (
      <main className="ops-login ambient" id="icerik-ana">
        <div role="alert">
          <EmptyState compact icon="alert" title="Oturum bilgisi alınamadı" description="Sunucuya ulaşılamadı. Lütfen yeniden deneyin." />
        </div>
        <button type="button" className="ov-btn ov-btn--primary ov-btn--md ops-primary" onClick={retry}>
          Yeniden dene
        </button>
      </main>
    );
  }
  return <main className="ops-login ambient" id="icerik-ana" aria-busy="true" />;
}
