import "server-only";
import { env } from "./env";
import { bffRoute, recordUpstream } from "./metrics";
import { refresh } from "./oidc";
import { readSession, writeSession, type OpsSession } from "./session";

const PATH_OK = /^[a-z0-9][a-z0-9\-/@._]{0,200}$/i;
/** Query parameters forwarded upstream. Fixed names only: the browser can never send a raw Prometheus query. */
export const QUERY_KEYS: ReadonlySet<string> = new Set(["range", "lane", "run_id", "limit", "topic", "panel"]);

/** A research batch download is a long, streamed answer: the archive is passed on as it arrives. */
const STREAMED: ReadonlyMap<string, number> = new Map([["research/batch", 15 * 60_000]]);
const TIMEOUT_MS = 15_000;

const errorBody = (code: string, message_tr: string, retryable: boolean, source = "ops-web", reason?: string) =>
  JSON.stringify({ error: { code, message_tr, retryable, source, ...(reason ? { reason } : {}) } });

const json = (status: number, body: string) =>
  new Response(body, { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });

async function activeSession(): Promise<OpsSession | null> {
  const s = await readSession();
  if (!s) return null;
  if (s.access_exp - Date.now() > 30_000) return s;
  const next = await refresh(s);
  if (!next) return null;
  await writeSession(next);
  return next;
}

/** Same-origin check for state-changing calls (SameSite=Strict already blocks cross-site cookies). */
function originOk(request: Request): boolean {
  const origin = request.headers.get("origin");
  return origin === env.publicOrigin();
}

export async function forward(request: Request, segments: string[]): Promise<Response> {
  const path = segments.join("/");
  if (!PATH_OK.test(path) || path.includes("..")) return json(404, errorBody("not_found", "Kayıt bulunamadı.", false));
  if (request.method !== "GET" && !originOk(request)) {
    return json(403, errorBody("bad_origin", "İstek bu konsoldan gelmedi.", false));
  }
  const session = await activeSession();
  if (!session) return json(401, errorBody("unauthorized", "Oturumunuz sona erdi. Lütfen yeniden giriş yapın.", false));

  const incoming = new URL(request.url);
  const target = new URL(`${env.metricsUrl()}/ops/v1/${path}`);
  for (const [k, v] of incoming.searchParams) if (QUERY_KEYS.has(k)) target.searchParams.set(k, v);

  const init: RequestInit = {
    method: request.method,
    headers: { Authorization: `Bearer ${session.access_token}`, Accept: STREAMED.has(path) ? "application/zip, application/json" : "application/json, text/csv" },
    cache: "no-store",
    // the signal also bounds reading the body, so a streamed archive needs more than a dataset does
    signal: AbortSignal.timeout(STREAMED.get(path) ?? TIMEOUT_MS),
  };
  if (request.method === "POST" || request.method === "PUT") {
    const body = await request.text();
    if (body.length > 16_384) return json(413, errorBody("payload_too_large", "İstek çok büyük.", false));
    init.body = body || "{}";
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  let upstream: Response;
  try {
    upstream = await fetch(target, init);
  } catch {
    recordUpstream("metrics", bffRoute(segments), 502);
    return json(502, errorBody("metrics_unreachable", "İzleme servisine ulaşılamadı.", true, "metrics", "unreachable"));
  }
  recordUpstream("metrics", bffRoute(segments), upstream.status);
  const headers = new Headers({ "Cache-Control": "no-store" });
  for (const h of ["content-type", "content-disposition"]) {
    const v = upstream.headers.get(h);
    if (v) headers.set(h, v);
  }
  return new Response(upstream.body, { status: upstream.status, headers });
}
