import { beforeEach, describe, expect, it } from "vitest";
import { GET } from "@/app/metrics/route";
import { bffRoute, recordRequest, recordUpstream, renderMetrics, resetMetrics } from "@/server/metrics";

beforeEach(() => resetMetrics());

describe("ops-web /metrics", () => {
  it("answers without a session in the Prometheus text format (the ScrapeTargetDown fix)", async () => {
    const r = GET();
    expect(r.status).toBe(200);
    expect(r.headers.get("content-type")).toMatch(/^text\/plain; version=0\.0\.4/);
    expect(r.headers.get("cache-control")).toBe("no-store");
    const body = await r.text();
    expect(body).toContain("# TYPE onvizit_http_requests_total counter");
    expect(body).toContain("# TYPE onvizit_http_request_duration_seconds histogram");
    expect(body).toMatch(/onvizit_build_info\{version="[^"]+",git_sha="[^"]*"\} 1/);
  });

  it("counts BFF requests by route template, method and status class with the catalogue buckets", () => {
    recordRequest("/bff/ops/overview", "GET", 200, 0.3);
    recordRequest("/bff/ops/overview", "GET", 502, 1.5);
    const text = renderMetrics();
    expect(text).toContain('onvizit_http_requests_total{route="/bff/ops/overview",method="GET",status="200",status_class="2xx"} 1');
    expect(text).toContain('onvizit_http_requests_total{route="/bff/ops/overview",method="GET",status="502",status_class="5xx"} 1');
    expect(text).toContain('onvizit_http_request_duration_seconds_bucket{route="/bff/ops/overview",method="GET",status_class="2xx",le="0.5"} 1');
    expect(text).toContain('onvizit_http_request_duration_seconds_bucket{route="/bff/ops/overview",method="GET",status_class="5xx",le="2"} 1');
    expect(text).toContain('onvizit_http_request_duration_seconds_bucket{route="/bff/ops/overview",method="GET",status_class="5xx",le="1"} 0');
    expect(text).toContain('onvizit_http_request_duration_seconds_count{route="/bff/ops/overview",method="GET",status_class="5xx"} 1');
  });

  it("keeps labels low-cardinality: ids, run ids and unknown paths never become label values", () => {
    expect(bffRoute(["packs", "triage@13", "diff"])).toBe("/bff/ops/packs");
    expect(bffRoute(["actions", "0193b0d2-aaaa-7bbb-8ccc-1234567890ab", "approve"])).toBe("/bff/ops/actions");
    expect(bffRoute(["Ayşe Yılmaz"])).toBe("/bff/ops/other");
    expect(bffRoute(["medlog"])).toBe("/bff/ops/medlog");
    recordUpstream("metrics", "/bff/ops/medlog", 200);
    const text = renderMetrics();
    expect(text).toContain('onvizit_bff_upstream_requests_total{service="metrics",route="/bff/ops/medlog",status_class="2xx"} 1');
    expect(text).not.toMatch(/Ayşe|triage@13|0193b0d2/);
  });
});
