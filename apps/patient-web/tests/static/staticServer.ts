import { existsSync, readFileSync, statSync } from "node:fs";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import type { AddressInfo, Socket } from "node:net";
import { extname, join, normalize } from "node:path";

/**
 * A plain file server for the static export, standing in for the pod's gateway in tests: no Next.js,
 * no Node rendering. It sends the hash-based Content-Security-Policy built from `csp.json`, answers
 * directory addresses with their `index.html`, and lets a test stub the gateway's JSON paths.
 * It listens on a free port, so every run proves the build does not care where it is served.
 */
const TYPES: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".txt": "text/plain; charset=utf-8",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
};

export type Stub = (req: IncomingMessage, url: URL) => { status: number; body: unknown; headers?: Record<string, string> } | null;
/** Takes a WebSocket upgrade (the speech socket), as the pod's gateway relays it. */
export type Upgrade = (req: IncomingMessage, socket: Socket, head: Buffer) => void;

export interface StaticServer {
  origin: string;
  port: number;
  /** Method, path and `Origin` header of every stubbed request, in order. */
  calls: Array<{ method: string; path: string; origin: string | null }>;
  close: () => Promise<void>;
}

export function contentSecurityPolicy(out: string, connectExtra: string[] = []): string {
  const csp = JSON.parse(readFileSync(join(out, "csp.json"), "utf8")) as Record<"script-src" | "style-src", string[]>;
  return [
    "default-src 'self'",
    ["script-src 'self'", ...csp["script-src"]].join(" "),
    ["style-src 'self'", ...csp["style-src"]].join(" "),
    "style-src-attr 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "media-src 'self' blob:",
    "font-src 'self'",
    ["connect-src 'self'", ...connectExtra].join(" "),
    "worker-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

export async function startStaticServer(opts: {
  out: string;
  stub?: Stub;
  runtimeConfig?: unknown;
  connectExtra?: () => string[];
  /** The host name of the returned origin: `localhost` is how a kiosk opens the booth through its SSH tunnel. */
  host?: "127.0.0.1" | "localhost";
  upgrade?: Upgrade;
  /** Extra headers on every page (the gateway's kiosk label cookie). */
  pageHeaders?: Record<string, string>;
}): Promise<StaticServer> {
  const calls: StaticServer["calls"] = [];
  const send = (res: ServerResponse, status: number, type: string, body: string | Buffer, extra: Record<string, string> = {}) => {
    res.writeHead(status, { "Content-Type": type, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", ...extra });
    res.end(body);
  };

  const server = createServer((req, res) => {
    const url = new URL(req.url ?? "/", "http://static.invalid");
    const origin = typeof req.headers.origin === "string" ? req.headers.origin : null;
    // Another origin may only call the stubbed gateway paths, with cookies (credentials: "include").
    const cors: Record<string, string> = origin ? { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true", Vary: "Origin" } : {};

    const stubbed = opts.stub?.(req, url) ?? null;
    if (stubbed) {
      calls.push({ method: req.method ?? "GET", path: url.pathname, origin });
      return send(res, stubbed.status, "application/json", JSON.stringify(stubbed.body), { ...cors, ...stubbed.headers });
    }
    if (url.pathname === "/runtime-config.json" && opts.runtimeConfig !== undefined) {
      return send(res, 200, "application/json", JSON.stringify(opts.runtimeConfig));
    }

    const rel = normalize(decodeURIComponent(url.pathname)).replace(/^(\.\.[/\\])+/, "");
    let file = join(opts.out, rel);
    if (!file.startsWith(opts.out)) return send(res, 403, "text/plain", "forbidden");
    if (existsSync(file) && statSync(file).isDirectory()) {
      if (!url.pathname.endsWith("/")) return send(res, 301, "text/plain", "", { Location: `${url.pathname}/${url.search}` });
      file = join(file, "index.html");
    }
    const type = TYPES[extname(file)] ?? "application/octet-stream";
    const html = type.startsWith("text/html");
    const headers = html ? { "Content-Security-Policy": contentSecurityPolicy(opts.out, opts.connectExtra?.() ?? []), ...opts.pageHeaders } : undefined;
    if (!existsSync(file)) return send(res, 404, TYPES[".html"]!, readFileSync(join(opts.out, "404.html")), { "Content-Security-Policy": contentSecurityPolicy(opts.out) });
    return send(res, 200, type, readFileSync(file), headers);
  });

  if (opts.upgrade) server.on("upgrade", opts.upgrade);
  else server.on("upgrade", (_req, socket: Socket) => socket.destroy());
  const sockets = new Set<Socket>();
  server.on("connection", (s: Socket) => {
    sockets.add(s);
    s.on("close", () => sockets.delete(s));
  });
  // Loopback only, like the gateway's tunnel listener: `localhost` resolves to it.
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address() as AddressInfo;
  return {
    origin: `http://${opts.host ?? "127.0.0.1"}:${port}`,
    port,
    calls,
    close: () =>
      new Promise<void>((resolve) => {
        for (const s of sockets) s.destroy();
        server.close(() => resolve());
      }),
  };
}

/** Collects Content-Security-Policy violations of a page (the browser reports each as an event). */
export const CSP_PROBE = `
  window.__cspViolations = [];
  document.addEventListener("securitypolicyviolation", (e) => window.__cspViolations.push(e.violatedDirective + " " + (e.blockedURI || "inline")));
`;
