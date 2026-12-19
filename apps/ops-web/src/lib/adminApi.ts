"use client";
import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { apiUrl } from "@onvizit/ui/runtime";
import type { Envelope } from "./types";
import { goToLogin, opsCredentials, readError, RefreshContext, type OpsError, type OpsState } from "./useOps";

/**
 * The on-prem admin API (`/admin/v1/**`, services/api behind the admin gateway): local sign-in, one
 * cookie, and a CSRF header on every change. The cloud console has no such API; a page that uses it
 * shows that it belongs to the on-prem installation when the answer is 404.
 */
export const adminUrl = (path: string) => apiUrl(`/admin/v1/${path}`);

export type AdminError = OpsError & { detail?: string };

async function adminError(r: Response): Promise<AdminError> {
  let detail: string | undefined;
  try {
    const body = (await r.clone().json()) as { error?: { reason?: unknown } };
    if (typeof body.error?.reason === "string") detail = body.error.reason.slice(0, 500);
  } catch {
    detail = undefined;
  }
  return { ...(await readError(r)), detail };
}

let csrf: string | null = null;

async function csrfToken(fresh = false): Promise<string> {
  if (csrf && !fresh) return csrf;
  const r = await fetch(adminUrl("auth/session"), { headers: { Accept: "application/json" }, cache: "no-store", ...opsCredentials() });
  if (!r.ok) throw await adminError(r);
  csrf = String(((await r.json()) as { csrf_token?: unknown }).csrf_token ?? "");
  return csrf;
}

/** For tests: forget the session's CSRF token. */
export function resetAdminSession(): void {
  csrf = null;
}

/** Reads one admin resource; `source` and the read time make it fit the cards the console already has. */
export function useAdmin<T>(path: string) {
  const refreshToken = useContext(RefreshContext).token;
  const [state, setState] = useState<OpsState<T>>({ status: "loading" });
  const [nonce, setNonce] = useState(0);
  const hasData = useRef(false);
  const reload = useCallback(() => setNonce((n) => n + 1), []);

  useEffect(() => {
    const ctrl = new AbortController();
    if (!hasData.current) setState({ status: "loading" });
    fetch(adminUrl(path), { signal: ctrl.signal, headers: { Accept: "application/json" }, cache: "no-store", ...opsCredentials() })
      .then(async (r) => {
        if (r.status === 401) return goToLogin();
        if (!r.ok) {
          hasData.current = false;
          return setState({ status: "error", error: await adminError(r) });
        }
        hasData.current = true;
        const envelope: Envelope<T> = { source: "api", updated_at: new Date().toISOString(), data: (await r.json()) as T };
        setState({ status: "ready", data: envelope });
      })
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        hasData.current = false;
        setState({ status: "error", error: { code: "network", message: "Bağlantı kurulamadı.", retryable: true, source: "api", reason: "unreachable" } });
      });
    return () => ctrl.abort();
  }, [path, nonce, refreshToken]);

  return { ...state, reload } as OpsState<T> & { reload: () => void };
}

type Send = { method: "POST" | "PUT" | "DELETE"; path: string; body?: unknown; form?: FormData; headers?: Record<string, string> };

/** A change through the admin API. A form is sent as it is (a file upload); anything else as JSON. */
export async function adminSend<T>({ method, path, body, form, headers = {} }: Send): Promise<T> {
  const once = async (token: string) =>
    fetch(adminUrl(path), {
      method,
      headers: { Accept: "application/json", "X-CSRF": token, ...(form ? {} : { "Content-Type": "application/json" }), ...headers },
      body: form ?? JSON.stringify(body ?? {}),
      ...opsCredentials(),
    });
  let r = await once(await csrfToken());
  if (r.status === 403 && (await adminError(r)).code === "csrf_failed") r = await once(await csrfToken(true));
  if (r.status === 401) {
    goToLogin();
    throw { code: "unauthorized", message: "Oturum sona erdi.", retryable: false } satisfies AdminError;
  }
  if (!r.ok) throw await adminError(r);
  return (r.status === 204 ? undefined : await r.json()) as T;
}
