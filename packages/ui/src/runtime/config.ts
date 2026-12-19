/**
 * Runtime configuration for the static builds (no Node server on the pod).
 *
 * The app fetches `/runtime-config.json` once at start, so one build runs behind any address and port:
 *
 *   { "api_base": "", "api_port": null }
 *
 * - `api_base`: where `/api/v1/*` and `/bff/*` live. "" is the page's own origin (the gateway serves
 *   both, the normal pod layout); "/prefix" is a path on the same origin; "http(s)://host[:port][/prefix]"
 *   is another origin.
 * - `api_port`: used when `api_base` is empty: same scheme and host as the page, this port. The installer
 *   can write a port it picked without knowing the address the browser will use.
 *
 * A missing, unreadable or invalid file means same-origin. In server mode nothing is loaded and every
 * helper below is the identity, so the standalone build behaves as before.
 */
export const RUNTIME_CONFIG_PATH = "/runtime-config.json";

export interface RuntimeConfig {
  /** "" or a prefix without a trailing slash. */
  apiBase: string;
  /** The base is another origin: requests need `credentials: "include"` and the API needs CORS. */
  crossOrigin: boolean;
}

export interface PageLocation {
  protocol: string;
  hostname: string;
  origin: string;
}

const SAME_ORIGIN: RuntimeConfig = { apiBase: "", crossOrigin: false };

const trim = (s: string) => s.replace(/\/+$/, "");

function parseBase(raw: unknown, here: PageLocation): RuntimeConfig | null {
  if (typeof raw !== "string") return null;
  if (raw === "") return SAME_ORIGIN;
  if (/[?#\s\\]/.test(raw)) return null;
  if (raw.startsWith("/")) return raw.startsWith("//") ? null : { apiBase: trim(raw), crossOrigin: false };
  if (!/^https?:\/\//i.test(raw)) return null;
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  if (url.username || url.password) return null;
  return { apiBase: trim(url.origin + url.pathname), crossOrigin: url.origin !== here.origin };
}

/** Never throws: anything it does not understand is same-origin. */
export function parseRuntimeConfig(raw: unknown, here: PageLocation): RuntimeConfig {
  if (typeof raw !== "object" || raw === null) return SAME_ORIGIN;
  const { api_base: base = "", api_port: port = null } = raw as { api_base?: unknown; api_port?: unknown };
  const parsed = parseBase(base, here);
  if (!parsed) return SAME_ORIGIN;
  if (parsed.apiBase !== "" || port === null) return parsed;
  if (typeof port !== "number" || !Number.isInteger(port) || port < 1 || port > 65535) return SAME_ORIGIN;
  const apiBase = `${here.protocol}//${here.hostname}:${port}`;
  return { apiBase, crossOrigin: apiBase !== here.origin };
}

let current: RuntimeConfig = SAME_ORIGIN;
let pending: Promise<RuntimeConfig> | null = null;

/** Loads the file once per page; later calls return the same result. */
export function loadRuntimeConfig(fetcher: typeof fetch = (...a) => fetch(...a), here: PageLocation = window.location): Promise<RuntimeConfig> {
  pending ??= (async () => {
    try {
      const res = await fetcher(RUNTIME_CONFIG_PATH, { cache: "no-store", credentials: "same-origin", headers: { Accept: "application/json" } });
      current = res.ok ? parseRuntimeConfig(await res.json(), here) : SAME_ORIGIN;
    } catch {
      current = SAME_ORIGIN;
    }
    return current;
  })();
  return pending;
}

export function resetRuntimeConfig(): void {
  current = SAME_ORIGIN;
  pending = null;
}

/** A rooted path ("/api/v1/…", "/bff/…") under the configured base; anything else is returned as is. */
export function apiUrl(path: string): string {
  return path.startsWith("/") && !path.startsWith("//") ? current.apiBase + path : path;
}

export function credentialsMode(): "same-origin" | "include" {
  return current.crossOrigin ? "include" : "same-origin";
}

/** WebSocket address of a rooted API path; `origin` is the page's origin. */
export function wsUrl(path: string, origin: string): string {
  const url = apiUrl(path);
  return (/^https?:\/\//i.test(url) ? url : origin + url).replace(/^http/i, "ws");
}
