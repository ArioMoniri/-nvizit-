import "server-only";
import { NextResponse } from "next/server";
import { env } from "./env";
import { boothAccessToken } from "./oidc";

const PASS_RESPONSE_HEADERS = ["content-type", "cache-control", "etag", "last-modified", "content-length"];

export function bffError(status: number, code: string, message_tr: string, retryable: boolean): NextResponse {
  return NextResponse.json({ error: { code, message_tr, retryable } }, { status, headers: { "Cache-Control": "no-store" } });
}

/** Forward a request to services/api (`path` is relative to API_BASE_URL, i.e. after /api/v1) with the booth device credential. Never logs bodies. */
export async function forward(
  req: Request,
  path: string,
  extraHeaders: Record<string, string> = {},
): Promise<Response> {
  let token: string;
  try {
    token = await boothAccessToken();
  } catch {
    return bffError(503, "auth_unavailable", "Sistem şu anda yanıt vermiyor. Lütfen biraz sonra tekrar deneyin.", true);
  }
  const headers: Record<string, string> = { Authorization: `Bearer ${token}`, Accept: req.headers.get("accept") ?? "application/json", ...extraHeaders };
  const ct = req.headers.get("content-type");
  if (ct) headers["Content-Type"] = ct;
  const rid = req.headers.get("x-request-id");
  if (rid) headers["X-Request-Id"] = rid;
  const hasBody = req.method !== "GET" && req.method !== "HEAD";
  let upstream: Response;
  try {
    upstream = await fetch(`${env.apiBaseUrl()}${path}`, {
      method: req.method,
      headers,
      body: hasBody ? await req.arrayBuffer() : undefined,
      cache: "no-store",
      signal: AbortSignal.timeout(30_000),
    });
  } catch {
    return bffError(502, "upstream_unreachable", "Bağlantı kurulamadı. Lütfen tekrar deneyin.", true);
  }
  const out = new Headers();
  for (const h of PASS_RESPONSE_HEADERS) {
    const v = upstream.headers.get(h);
    if (v) out.set(h, v);
  }
  if (!out.has("cache-control")) out.set("Cache-Control", "no-store");
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

/** Fire-and-forget: ask services/inference to warm the on-demand GPU. Never blocks or fails the flow. */
export async function warmGpu(): Promise<void> {
  const base = env.inferenceBaseUrl();
  if (!base) return;
  try {
    await fetch(`${base}/internal/gpu/warm`, {
      method: "POST",
      headers: { Authorization: `Bearer ${env.internalToken()}` },
      signal: AbortSignal.timeout(2_000),
    });
  } catch {
    // Warm-up is best effort; a cold model is handled by server-side fallbacks.
  }
}
