"use client";
import { createContext, createElement, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { apiUrl, credentialsMode } from "@onvizit/ui/runtime";
import type { Envelope } from "./types";

/** `source` names the upstream that failed (prometheus, glitchtip, keycloak_admin, ...); `reason` is its short failure code. */
export type OpsError = { code: string; message: string; retryable: boolean; source?: string; reason?: string };
export type OpsState<T> =
  | { status: "loading"; data?: undefined; error?: undefined }
  | { status: "ready"; data: Envelope<T>; error?: undefined }
  | { status: "error"; data?: undefined; error: OpsError };

/** Bumping the refresh token reloads every dataset on the screen (the page's "Yenile" button). */
export const RefreshContext = createContext<{ token: number; bump: () => void }>({ token: 0, bump: () => undefined });

export function RefreshProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState(0);
  const bump = useCallback(() => setToken((n) => n + 1), []);
  const value = useMemo(() => ({ token, bump }), [token, bump]);
  return createElement(RefreshContext.Provider, { value }, children);
}

const POLL_MS = 60_000;

export function opsUrl(path: string, query: Record<string, string | undefined> = {}): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== "") q.set(k, v);
  const s = q.toString();
  return apiUrl(`/bff/ops/${path}${s ? `?${s}` : ""}`);
}

/** Cookies are sent by default on the page's own origin; a static build pointed at another origin must ask. */
export function opsCredentials(): Pick<RequestInit, "credentials"> {
  return credentialsMode() === "include" ? { credentials: "include" } : {};
}

export async function readError(r: Response): Promise<OpsError> {
  try {
    const body = (await r.json()) as { error?: { code?: string; message_tr?: string; retryable?: boolean; source?: unknown; reason?: unknown } };
    const id = (v: unknown) => (typeof v === "string" && /^[a-z0-9_.-]{1,64}$/.test(v) ? v : undefined);
    return {
      code: body.error?.code ?? `http_${r.status}`,
      message: body.error?.message_tr ?? "Veri alınamadı.",
      retryable: body.error?.retryable ?? r.status >= 500,
      source: id(body.error?.source),
      reason: id(body.error?.reason),
    };
  } catch {
    return { code: `http_${r.status}`, message: "Veri alınamadı.", retryable: r.status >= 500 };
  }
}

export function goToLogin() {
  const back = window.location.pathname + window.location.search;
  window.location.href = new URL(`/giris?neden=sure&geri=${encodeURIComponent(back)}`, window.location.origin).href;
}

/** Fetches one /ops/v1 dataset through the BFF; polls while the tab is visible. */
export function useOps<T>(path: string | null, query: Record<string, string | undefined> = {}) {
  const refreshToken = useContext(RefreshContext).token;
  const url = path ? opsUrl(path, query) : null;
  const [state, setState] = useState<OpsState<T>>({ status: "loading" });
  const [nonce, setNonce] = useState(0);
  const hasData = useRef(false);

  const reload = useCallback(() => setNonce((n) => n + 1), []);

  useEffect(() => {
    if (!url) return;
    const ctrl = new AbortController();
    if (!hasData.current) setState({ status: "loading" });
    fetch(url, { signal: ctrl.signal, headers: { Accept: "application/json" }, cache: "no-store", ...opsCredentials() })
      .then(async (r) => {
        if (r.status === 401) {
          goToLogin();
          return;
        }
        if (!r.ok) {
          hasData.current = false;
          setState({ status: "error", error: await readError(r) });
          return;
        }
        hasData.current = true;
        setState({ status: "ready", data: (await r.json()) as Envelope<T> });
      })
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        hasData.current = false;
        setState({ status: "error", error: { code: "network", message: "Bağlantı kurulamadı.", retryable: true, source: "ops-web", reason: "unreachable" } });
      });
    return () => ctrl.abort();
  }, [url, nonce, refreshToken]);

  useEffect(() => {
    if (!url) return;
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") setNonce((n) => n + 1);
    }, POLL_MS);
    return () => window.clearInterval(id);
  }, [url]);

  return { ...state, reload } as OpsState<T> & { reload: () => void };
}

/** POST/PUT through the BFF. Returns the parsed body or throws an OpsError. */
export async function sendOps<T>(method: "POST" | "PUT", path: string, body?: unknown): Promise<T> {
  const r = await fetch(opsUrl(path), {
    method,
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(body ?? {}),
    ...opsCredentials(),
  });
  if (r.status === 401) {
    goToLogin();
    throw { code: "unauthorized", message: "Oturum sona erdi.", retryable: false } satisfies OpsError;
  }
  if (!r.ok) throw await readError(r);
  return (await r.json()) as T;
}
