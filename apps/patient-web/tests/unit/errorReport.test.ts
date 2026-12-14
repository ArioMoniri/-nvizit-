import { afterEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));
import { buildEvent, parseDsn, reportRequestError } from "@/server/errorReport";

const PATIENT = "Ayşe Yılmaz göğüs ağrısı";

function boom(): Error {
  const e = new TypeError(`cannot read ${PATIENT}`);
  e.stack = [
    `TypeError: cannot read ${PATIENT}`,
    "    at forward (/app/apps/patient-web/.next/server/chunks/ssr/bff_ts.js:12:34)",
    "    at async handle (webpack-internal:///(rsc)/./src/app/api/booth/[...path]/route.ts:9:10)",
    "    at node:internal/process/task_queues:95:5",
  ].join("\n");
  return e;
}

const ctx = { routerKind: "App Router", routePath: "/api/booth/[...path]", routeType: "route", revalidateReason: undefined } as const;
const req = { path: "/bff/ops/actions/0193b0d2-aaaa-7bbb-8ccc-1234567890ab/approve?x=Ay%C5%9Fe", method: "POST", headers: { cookie: "__Host-onvizit_bff=secret", authorization: "Bearer abc" } };

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("GlitchTip error reports (server side)", () => {
  it("parses a Sentry DSN into the envelope endpoint and public key", () => {
    expect(parseDsn("http://pub123@glitchtip-web:8000/4")).toEqual({ endpoint: "http://glitchtip-web:8000/api/4/envelope/", key: "pub123" });
    expect(parseDsn("")).toBeNull();
    expect(parseDsn("not a url")).toBeNull();
    expect(parseDsn("http://glitchtip-web:8000/4")).toBeNull();
  });

  it("builds an event with the exception type, code frames, route template, release and nothing else", () => {
    const ev = buildEvent(boom(), req, ctx, { service: "patient-web", release: "6934160", environment: "production" });
    const text = JSON.stringify(ev);
    expect(text).not.toMatch(/Ayşe|göğüs|secret|Bearer|0193b0d2|Ay%C5/);
    expect(ev.exception.values[0]!.type).toBe("TypeError");
    expect(ev.exception.values[0]).not.toHaveProperty("value");
    expect(ev.exception.values[0]!.stacktrace.frames.at(-1)).toEqual({ function: "forward", filename: ".next/server/chunks/ssr/bff_ts.js", lineno: 12, colno: 34, in_app: true });
    expect(ev.transaction).toBe("/api/booth/[...path]");
    expect(ev.request).toEqual({ method: "POST" });
    expect(ev.tags).toEqual({ service: "patient-web", route_type: "route" });
    expect(ev).toMatchObject({ level: "error", platform: "node", release: "6934160", environment: "production", server_name: "patient-web" });
    expect(ev).not.toHaveProperty("user");
    expect(ev).not.toHaveProperty("extra");
    expect(ev).not.toHaveProperty("breadcrumbs");
    expect(ev.event_id).toMatch(/^[0-9a-f]{32}$/);
  });

  it("sends an envelope to GlitchTip only when SENTRY_DSN is set", async () => {
    const fetchMock = vi.fn(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("SENTRY_DSN", "");
    await reportRequestError(boom(), req, ctx, "patient-web");
    expect(fetchMock).not.toHaveBeenCalled();

    vi.stubEnv("SENTRY_DSN", "http://pub123@glitchtip-web:8000/4");
    vi.stubEnv("ONVIZIT_GIT_SHA", "6934160");
    await reportRequestError(boom(), req, ctx, "patient-web");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://glitchtip-web:8000/api/4/envelope/");
    expect((init.headers as Record<string, string>)["X-Sentry-Auth"]).toContain("sentry_key=pub123");
    const lines = String(init.body).trim().split("\n");
    expect(lines).toHaveLength(3);
    expect(JSON.parse(lines[1]!)).toEqual({ type: "event" });
    expect(JSON.parse(lines[2]!).release).toBe("6934160");
    expect(String(init.body)).not.toMatch(/Ayşe|secret/);
  });

  it("never throws when GlitchTip is down", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new Error("down"))));
    vi.stubEnv("SENTRY_DSN", "http://pub123@glitchtip-web:8000/4");
    await expect(reportRequestError("not an error", req, ctx, "patient-web")).resolves.toBeUndefined();
  });
});
