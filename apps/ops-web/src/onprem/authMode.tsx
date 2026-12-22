"use client";
/**
 * How this build signs in. The pod's API answers `GET /admin/v1/auth/info` only where the admin panel
 * signs in against local accounts (the on-prem profile); everywhere else the path does not exist and
 * the console keeps its identity-server flow (`/bff/session`, `/bff/auth/login`). The question is asked
 * once per page and needs no session.
 */
import { useEffect, useState, type ReactNode } from "react";
import { adminApi, type AuthInfo } from "@/lib/adminApi";

export type AuthMode = { mode: "local"; info: AuthInfo } | { mode: "bff" };

/** The server's clock minus this browser's, in whole seconds; null without a usable `server_time`. The
 * answer was made somewhere between sending and receiving: its middle is taken as "now". */
export function clockSkewSeconds(serverTime: unknown, sentAt: number, receivedAt: number): number | null {
  if (typeof serverTime !== "string") return null;
  const server = Date.parse(serverTime);
  if (!Number.isFinite(server)) return null;
  return Math.round((server - (sentAt + receivedAt) / 2) / 1000);
}

/** A difference above this many seconds is shown: one-time codes allow about 30 s either way. */
export const CLOCK_SKEW_WARN_S = 60;

function parseInfo(body: unknown, sentAt: number, receivedAt: number): AuthInfo | null {
  if (typeof body !== "object" || body === null) return null;
  const { scheme, warnings, server_time } = body as { scheme?: unknown; warnings?: unknown; server_time?: unknown };
  if (scheme !== "https" && scheme !== "http") return null;
  const list = Array.isArray(warnings) ? warnings.filter((w): w is AuthInfo["warnings"][number] => typeof w?.code === "string") : [];
  return { scheme, warnings: list, clock_skew_s: clockSkewSeconds(server_time, sentAt, receivedAt) };
}

let pending: Promise<AuthMode> | null = null;

/** Anything but a well-formed answer means the identity-server flow, which then reports its own errors. */
export function detectAuthMode(): Promise<AuthMode> {
  const sentAt = Date.now();
  pending ??= adminApi
    .authInfo()
    .then((body): AuthMode => {
      const info = parseInfo(body, sentAt, Date.now());
      return info ? { mode: "local", info } : { mode: "bff" };
    })
    .catch((): AuthMode => ({ mode: "bff" }));
  return pending;
}

export function resetAuthMode(): void {
  pending = null;
}

export function useAuthMode(): AuthMode | null {
  const [mode, setMode] = useState<AuthMode | null>(null);
  useEffect(() => {
    let live = true;
    void detectAuthMode().then((m) => live && setMode(m));
    return () => {
      live = false;
    };
  }, []);
  return mode;
}

/** Renders one of two trees once the sign-in mode is known; nothing before that. */
export function AuthModeSwitch({ local, bff }: { local: (info: AuthInfo) => ReactNode; bff: ReactNode }) {
  const mode = useAuthMode();
  if (!mode) return <main className="ops-login ambient" id="icerik-ana" aria-busy="true" />;
  return <>{mode.mode === "local" ? local(mode.info) : bff}</>;
}
