import "server-only";

/**
 * Prometheus metrics for the ops-web BFF, rendered as text at /metrics (scraped as job ops-web).
 * Names, labels and buckets follow /metrics_catalog.yaml. Label values come from fixed sets only:
 * the dataset name of a known BFF route, the HTTP method and status. No ids, paths, query strings,
 * user or patient data ever become a label.
 */

const HTTP_BUCKETS = [0.025, 0.05, 0.1, 0.25, 0.5, 0.8, 1, 2, 5, 10];
const DATASETS = new Set([
  "overview", "events", "monitors", "slo", "load", "funnel", "fatigue", "safety", "medlog", "packs",
  "voice", "models", "gpu", "access", "actions", "health", "alerts", "errors", "timeseries",
]);
const METHODS = new Set(["GET", "POST", "PUT"]);

type Hist = { buckets: number[]; sum: number; count: number };
type Registry = {
  requests: Map<string, number>;
  durations: Map<string, Hist>;
  upstream: Map<string, number>;
  inFlight: number;
};

const KEY = Symbol.for("onvizit.ops-web.metrics");
const holder = globalThis as unknown as Record<symbol, Registry | undefined>;

function registry(): Registry {
  holder[KEY] ??= { requests: new Map(), durations: new Map(), upstream: new Map(), inFlight: 0 };
  return holder[KEY]!;
}

export function resetMetrics() {
  holder[KEY] = undefined;
}

const statusClass = (status: number) => `${Math.min(5, Math.max(1, Math.floor(status / 100)))}xx`;
const labels = (pairs: Array<[string, string]>) => pairs.map(([k, v]) => `${k}="${v.replace(/["\\\n]/g, "_")}"`).join(",");
const methodOf = (m: string) => (METHODS.has(m.toUpperCase()) ? m.toUpperCase() : "OTHER");

/** Route template for a BFF path: "/bff/ops/<dataset>" for known datasets, else "/bff/ops/other". */
export function bffRoute(segments: string[]): string {
  const first = segments[0] ?? "";
  return DATASETS.has(first) ? `/bff/ops/${first}` : "/bff/ops/other";
}

export function recordRequest(route: string, method: string, status: number, seconds: number) {
  const reg = registry();
  const m = methodOf(method);
  const cls = statusClass(status);
  const rk = labels([["route", route], ["method", m], ["status", String(status)], ["status_class", cls]]);
  reg.requests.set(rk, (reg.requests.get(rk) ?? 0) + 1);
  const hk = labels([["route", route], ["method", m], ["status_class", cls]]);
  const h = reg.durations.get(hk) ?? { buckets: HTTP_BUCKETS.map(() => 0), sum: 0, count: 0 };
  HTTP_BUCKETS.forEach((le, i) => {
    if (seconds <= le) h.buckets[i]! += 1;
  });
  h.sum += seconds;
  h.count += 1;
  reg.durations.set(hk, h);
}

export function recordUpstream(service: string, route: string, status: number) {
  const reg = registry();
  const k = labels([["service", service], ["route", route], ["status_class", statusClass(status)]]);
  reg.upstream.set(k, (reg.upstream.get(k) ?? 0) + 1);
}

export function inFlight(delta: 1 | -1) {
  const reg = registry();
  reg.inFlight = Math.max(0, reg.inFlight + delta);
}

/** Runs a BFF handler and records its status and duration. */
export async function measured(route: string, method: string, run: () => Promise<Response>): Promise<Response> {
  const start = performance.now();
  inFlight(1);
  let status = 500;
  try {
    const res = await run();
    status = res.status;
    return res;
  } finally {
    inFlight(-1);
    recordRequest(route, method, status, (performance.now() - start) / 1000);
  }
}

const num = (n: number) => (Number.isInteger(n) ? String(n) : String(Number(n.toFixed(6))));

export function renderMetrics(): string {
  const reg = registry();
  const out: string[] = [];
  out.push("# HELP onvizit_http_requests_total HTTP requests served, by route template.");
  out.push("# TYPE onvizit_http_requests_total counter");
  for (const [k, v] of reg.requests) out.push(`onvizit_http_requests_total{${k}} ${v}`);
  out.push("# HELP onvizit_http_request_duration_seconds Server-side HTTP request latency, by route template.");
  out.push("# TYPE onvizit_http_request_duration_seconds histogram");
  for (const [k, h] of reg.durations) {
    HTTP_BUCKETS.forEach((le, i) => out.push(`onvizit_http_request_duration_seconds_bucket{${k},le="${le}"} ${h.buckets[i]}`));
    out.push(`onvizit_http_request_duration_seconds_bucket{${k},le="+Inf"} ${h.count}`);
    out.push(`onvizit_http_request_duration_seconds_sum{${k}} ${num(h.sum)}`);
    out.push(`onvizit_http_request_duration_seconds_count{${k}} ${h.count}`);
  }
  out.push("# HELP onvizit_http_requests_in_flight Requests currently being served.");
  out.push("# TYPE onvizit_http_requests_in_flight gauge");
  out.push(`onvizit_http_requests_in_flight ${reg.inFlight}`);
  out.push("# HELP onvizit_bff_upstream_requests_total Server-side calls from a Next.js BFF to an internal service.");
  out.push("# TYPE onvizit_bff_upstream_requests_total counter");
  for (const [k, v] of reg.upstream) out.push(`onvizit_bff_upstream_requests_total{${k}} ${v}`);
  const sha = (process.env.ONVIZIT_GIT_SHA ?? "").trim().slice(0, 40).replace(/[^0-9a-f]/gi, "");
  const version = (process.env.npm_package_version ?? "0.1.0").replace(/[^0-9A-Za-z.\-+]/g, "");
  out.push("# HELP onvizit_build_info Constant 1 with the running build's version and git sha.");
  out.push("# TYPE onvizit_build_info gauge");
  out.push(`onvizit_build_info{${labels([["version", version || "0.1.0"], ["git_sha", sha]])}} 1`);
  return `${out.join("\n")}\n`;
}
