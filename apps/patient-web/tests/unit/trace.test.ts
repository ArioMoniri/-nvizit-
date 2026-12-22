import { afterEach, describe, expect, it, vi } from "vitest";
import { loadRuntimeConfig, resetRuntimeConfig } from "@onvizit/ui/runtime";
import { createApi } from "@/lib/api";
import { newVisitTrace, setTraceScreen, traceHeaders, visitTraceId } from "@/lib/trace";
import state from "../fixtures/states/question_1.json";

const ok = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
const TRACEPARENT = /^00-([0-9a-f]{32})-([0-9a-f]{16})-01$/;

describe("step tracer headers (docs/contracts/onprem-v1.md section 17)", () => {
  afterEach(() => resetRuntimeConfig());

  it("sends one trace id per visit, a new span id per call and the screen in tracestate", async () => {
    newVisitTrace();
    setTraceScreen("question");
    const f = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => ok(state));
    const api = createApi(f as unknown as typeof fetch);
    await api.state("s1");
    await api.state("s1");
    const sent = f.mock.calls.map(([, init]) => init?.headers as Record<string, string>);
    const [a, b] = sent.map((h) => TRACEPARENT.exec(h.traceparent ?? ""));
    expect(a?.[1]).toBe(visitTraceId());
    expect(b?.[1]).toBe(visitTraceId());
    expect(a?.[2]).not.toBe(b?.[2]);
    expect(sent[0]?.tracestate).toBe("onvizit=s:booth.question");
  });

  it("a new visit is a new trace", () => {
    const before = visitTraceId();
    newVisitTrace();
    expect(visitTraceId()).not.toBe(before);
    expect(visitTraceId()).toMatch(/^[0-9a-f]{32}$/);
    expect(traceHeaders().tracestate).toBe("onvizit=s:booth.start");
  });

  it("never sends anything but a closed screen name", () => {
    setTraceScreen("Ayşe Yılmaz 12345678901");
    expect(traceHeaders().tracestate).toBe("onvizit=s:booth.other");
    setTraceScreen(null);
    expect(traceHeaders().tracestate).toBe("onvizit=s:booth.other");
    setTraceScreen("red_core");
    expect(traceHeaders().tracestate).toBe("onvizit=s:booth.red_core");
  });
  it("sends no trace header to an API on another origin (no CORS preflight can fail a call)", async () => {
    const here = { origin: "http://booth.test:8443", protocol: "http:", hostname: "booth.test", port: "8443" } as Location;
    const config = vi.fn(async () => ok({ api_port: 9443 }));
    await loadRuntimeConfig(config as unknown as typeof fetch, here);
    expect(traceHeaders()).toEqual({});
    const f = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => ok(state));
    await createApi(f as unknown as typeof fetch).state("s1");
    const [url, init] = f.mock.calls[0] ?? [];
    expect(url).toBe("http://booth.test:9443/api/v1/sessions/s1/state");
    expect(Object.keys((init?.headers ?? {}) as Record<string, string>)).toEqual(["Accept"]);
    resetRuntimeConfig();
    expect(traceHeaders().traceparent).toMatch(TRACEPARENT);
  });
});
