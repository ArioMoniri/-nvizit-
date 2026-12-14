import "server-only";

/**
 * Server-side error reports to GlitchTip (Sentry-compatible envelope API), without an SDK.
 * Twin of apps/patient-web/src/server/errorReport.ts; keep the two identical apart from comments.
 *
 * On only when SENTRY_DSN is set (compose: GLITCHTIP_DSN; never committed). The event is built from
 * scratch with allow-listed fields: exception type, code frames (function, file, line), the route
 * template, method, release, environment and service. Never the error message, URL, query string,
 * headers, cookies, body, user or any free text, so no PHI can leave the process.
 */

type Ctx = Readonly<{ routePath: string; routeType: string }>;
type Req = Readonly<{ method: string }>;
type Frame = { function?: string; filename: string; lineno?: number; colno?: number; in_app: boolean };
export type ReportEvent = {
  event_id: string;
  timestamp: number;
  platform: "node";
  level: "error";
  server_name: string;
  release?: string;
  environment?: string;
  transaction: string;
  request: { method: string };
  tags: Record<string, string>;
  exception: { values: Array<{ type: string; stacktrace: { frames: Frame[] } }> };
};

const UUID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi;
const SAFE = /^[A-Za-z0-9_.:/<>()[\]@$ \-…]{1,200}$/;
const METHODS = new Set(["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]);
const mask = (s: string) => s.replace(UUID, "…").replace(/\d{5,}/g, "…");
const safe = (s: string | undefined, fallback: string) => {
  const v = s ? mask(s).slice(0, 200) : "";
  return v && SAFE.test(v) ? v : fallback;
};

export function parseDsn(dsn: string | undefined): { endpoint: string; key: string } | null {
  if (!dsn?.trim()) return null;
  try {
    const u = new URL(dsn.trim());
    const project = u.pathname.replace(/^\/+|\/+$/g, "");
    if (!u.username || !/^\d+$/.test(project.split("/").pop() ?? "")) return null;
    const prefix = project.split("/").slice(0, -1).join("/");
    return { endpoint: `${u.protocol}//${u.host}/${prefix ? `${prefix}/` : ""}api/${project.split("/").pop()}/envelope/`, key: u.username };
  } catch {
    return null;
  }
}

function filename(raw: string): { filename: string; in_app: boolean } {
  let f = raw.replace(/^webpack-internal:\/\/\/(\([^)]*\)\/)?\.?\/?/, "").replace(/^file:\/\//, "");
  if (f.startsWith("node:")) return { filename: safe(f, "node"), in_app: false };
  const m = f.match(/(?:^|\/)((?:\.next|src|node_modules)\/.*)$/);
  f = m ? m[1]! : (f.split("/").pop() ?? f);
  return { filename: safe(f, "unknown"), in_app: !f.startsWith("node_modules/") };
}

function frames(stack: string | undefined): Frame[] {
  const out: Frame[] = [];
  for (const line of (stack ?? "").split("\n").slice(1, 60)) {
    const m = line.trim().match(/^at (?:(?:async )?(.+?) \()?(.+?):(\d+):(\d+)\)?$/);
    if (!m) continue;
    const loc = filename(m[2]!);
    const fn = m[1] ? safe(m[1], "") : "";
    out.push({ ...(fn ? { function: fn } : {}), filename: loc.filename, lineno: Number(m[3]), colno: Number(m[4]), in_app: loc.in_app });
  }
  return out.reverse(); // Sentry order: outermost call first, the throwing frame last
}

const hex32 = () => crypto.randomUUID().replace(/-/g, "");

export function buildEvent(err: unknown, req: Req, ctx: Ctx, opts: { service: string; release?: string; environment?: string }): ReportEvent {
  const e = err instanceof Error ? err : null;
  const type = safe(e?.name || (e ? e.constructor?.name : undefined), "Error");
  return {
    event_id: hex32(),
    timestamp: Date.now() / 1000,
    platform: "node",
    level: "error",
    server_name: opts.service,
    ...(opts.release ? { release: opts.release } : {}),
    ...(opts.environment ? { environment: opts.environment } : {}),
    transaction: safe(ctx.routePath, "unknown"),
    request: { method: METHODS.has(req.method.toUpperCase()) ? req.method.toUpperCase() : "OTHER" },
    tags: { service: opts.service, route_type: safe(ctx.routeType, "unknown") },
    exception: { values: [{ type, stacktrace: { frames: frames(e?.stack) } }] },
  };
}

const tag = (v: string | undefined) => (v && /^[A-Za-z0-9_.\-]{1,64}$/.test(v.trim()) ? v.trim() : undefined);

/** Next.js onRequestError hook body: reports and never throws. */
export async function reportRequestError(err: unknown, req: Req, ctx: Ctx, service: string): Promise<void> {
  const dsn = parseDsn(process.env.SENTRY_DSN);
  if (!dsn) return;
  try {
    const event = buildEvent(err, req, ctx, { service, release: tag(process.env.ONVIZIT_GIT_SHA), environment: tag(process.env.ONVIZIT_ENV) });
    const header = { event_id: event.event_id, sent_at: new Date().toISOString() };
    const body = `${JSON.stringify(header)}\n${JSON.stringify({ type: "event" })}\n${JSON.stringify(event)}\n`;
    await fetch(dsn.endpoint, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-sentry-envelope",
        "X-Sentry-Auth": `Sentry sentry_version=7, sentry_client=onvizit-web/1.0, sentry_key=${dsn.key}`,
      },
      body,
      signal: AbortSignal.timeout(2_000),
    });
  } catch {
    // Error tracking must never break a request; GlitchTip being down is visible in its own probe.
  }
}
