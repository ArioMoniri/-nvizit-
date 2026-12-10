import "server-only";
import { NextResponse } from "next/server";
import { API_BOOTH_COOKIE } from "./cookies";
import { env } from "./env";
import { boothAccessToken } from "./oidc";

const PASS_RESPONSE_HEADERS = ["content-type", "cache-control", "etag", "last-modified", "content-length"];
/** This BFF's caller name in services/inference's ONVIZIT_INTERNAL_TOKENS (the role is bound to the token). */
export const INFERENCE_CALLER = "booth_bff";

export function bffError(status: number, code: string, message_tr: string, retryable: boolean): NextResponse {
  return NextResponse.json({ error: { code, message_tr, retryable } }, { status, headers: { "Cache-Control": "no-store" } });
}

/**
 * What services/api did with its booth cookie in a response: `undefined` when it sent no
 * `Set-Cookie` for it, `{ token: null }` when it destroyed it, else the newly issued token.
 */
export type ApiBoothCookie = { token: string | null } | undefined;

export interface ApiResult {
  res: Response;
  boothCookie: ApiBoothCookie;
}

/** Reads services/api's `Set-Cookie` for `__Host-onvizit_booth` (the BFF relays it into its sealed cookie). */
export function apiBoothCookie(headers: Headers): ApiBoothCookie {
  let found: ApiBoothCookie;
  for (const line of headers.getSetCookie()) {
    const [pair = "", ...attrs] = line.split(";");
    const eq = pair.indexOf("=");
    if (eq < 0 || pair.slice(0, eq).trim() !== API_BOOTH_COOKIE) continue;
    const value = pair.slice(eq + 1).trim().replace(/^"(.*)"$/, "$1");
    const expired = attrs.some((a) => {
      const [k = "", v = ""] = a.split("=").map((x) => x.trim());
      if (k.toLowerCase() === "max-age") return Number(v) <= 0;
      if (k.toLowerCase() === "expires") return Date.parse(v) <= Date.now();
      return false;
    });
    found = { token: value && !expired ? value : null };
  }
  return found;
}

function passHeaders(upstream: Response): Headers {
  const out = new Headers();
  for (const h of PASS_RESPONSE_HEADERS) {
    const v = upstream.headers.get(h);
    if (v) out.set(h, v);
  }
  if (!out.has("cache-control")) out.set("Cache-Control", "no-store");
  return out;
}

export interface ApiCall {
  method: string;
  headers?: Record<string, string>;
  body?: ArrayBuffer;
  /** services/api booth token, sent as the `__Host-onvizit_booth` cookie the API checks on /sessions/{id}/*. */
  boothToken?: string;
  /** Upstream timeout; default 30 s. */
  timeoutMs?: number;
}

/** Call services/api (`path` is relative to API_BASE_URL, i.e. after /api/v1) with the booth device credential. Never logs bodies. */
export async function callApi(path: string, call: ApiCall): Promise<ApiResult> {
  let token: string;
  try {
    token = await boothAccessToken();
  } catch {
    return { res: bffError(503, "auth_unavailable", "Sistem şu anda yanıt vermiyor. Lütfen biraz sonra tekrar deneyin.", true), boothCookie: undefined };
  }
  const headers: Record<string, string> = { Authorization: `Bearer ${token}`, Accept: "application/json", ...call.headers };
  if (call.boothToken) headers.Cookie = `${API_BOOTH_COOKIE}=${call.boothToken}`;
  let upstream: Response;
  try {
    upstream = await fetch(`${env.apiBaseUrl()}${path}`, {
      method: call.method,
      headers,
      body: call.body,
      cache: "no-store",
      signal: AbortSignal.timeout(call.timeoutMs ?? 30_000),
    });
  } catch {
    return { res: bffError(502, "upstream_unreachable", "Bağlantı kurulamadı. Lütfen tekrar deneyin.", true), boothCookie: undefined };
  }
  return {
    res: new Response(upstream.body, { status: upstream.status, headers: passHeaders(upstream) }),
    boothCookie: apiBoothCookie(upstream.headers),
  };
}

function requestHeaders(req: Request): Record<string, string> {
  const headers: Record<string, string> = { Accept: req.headers.get("accept") ?? "application/json" };
  const ct = req.headers.get("content-type");
  if (ct) headers["Content-Type"] = ct;
  const rid = req.headers.get("x-request-id");
  if (rid) headers["X-Request-Id"] = rid;
  return headers;
}

/** Forward a browser request to services/api. */
export async function forward(
  req: Request,
  path: string,
  opts: { headers?: Record<string, string>; boothToken?: string } = {},
): Promise<ApiResult> {
  const hasBody = req.method !== "GET" && req.method !== "HEAD";
  return callApi(path, {
    method: req.method,
    headers: { ...requestHeaders(req), ...opts.headers },
    body: hasBody ? await req.arrayBuffer() : undefined,
    boothToken: opts.boothToken,
  });
}

/** Headers services/inference expects on its internal routes: this BFF's own caller token. */
function inferenceAuth(): Record<string, string> {
  return { Authorization: `Bearer ${env.internalToken()}`, "X-Onvizit-Actor-Role": INFERENCE_CALLER };
}

/**
 * Forward a browser request to services/inference, which serves the voice routes (`POST /tts`,
 * `GET /clips/{sha256}.mp3`). services/api has neither.
 */
export async function forwardInference(req: Request, path: string, opts: { internal: boolean }): Promise<Response> {
  const base = env.inferenceBaseUrl();
  if (!base || (opts.internal && !env.internalToken())) {
    return bffError(503, "voice_unavailable", "Sesli okuma şu anda kullanılamıyor.", true);
  }
  const headers = requestHeaders(req);
  const inm = req.headers.get("if-none-match");
  if (inm) headers["If-None-Match"] = inm;
  if (opts.internal) Object.assign(headers, inferenceAuth());
  const hasBody = req.method !== "GET" && req.method !== "HEAD";
  let upstream: Response;
  try {
    upstream = await fetch(`${base}${path}`, {
      method: req.method,
      headers,
      body: hasBody ? await req.arrayBuffer() : undefined,
      cache: "no-store",
      signal: AbortSignal.timeout(30_000),
    });
  } catch {
    return bffError(502, "upstream_unreachable", "Bağlantı kurulamadı. Lütfen tekrar deneyin.", true);
  }
  const body = upstream.status === 304 ? null : upstream.body;
  return new Response(body, { status: upstream.status, headers: passHeaders(upstream) });
}

/** Fire-and-forget: ask services/inference to warm the on-demand GPU. Never blocks or fails the flow. */
export async function warmGpu(): Promise<void> {
  const base = env.inferenceBaseUrl();
  if (!base || !env.internalToken()) return;
  try {
    await fetch(`${base}/internal/gpu/warm`, {
      method: "POST",
      headers: inferenceAuth(),
      signal: AbortSignal.timeout(2_000),
    });
  } catch {
    // Warm-up is best effort; a cold model is handled by server-side fallbacks.
  }
}
