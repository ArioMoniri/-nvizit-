/**
 * Safari proof harness (CI only, throwaway branch): a small HTTP proxy in front of `next start` that answers
 * the booth's API calls from the same recorded fixtures as the Playwright specs, by REUSING FixtureApi.
 *
 * Real Safari (safaridriver) has no `page.route`, so FixtureApi.install() is given a shim "page" whose
 * `route(pattern, handler)` records the handlers; a matching request is served through a fake Route object
 * (request().url/method/headers/postData/postDataJSON/postDataBuffer, fulfill, continue, fallback, abort).
 * Everything else is forwarded to `next start`. HTML documents get a capture script (console, errors, media)
 * with the page's own CSP nonce, so errors from the very first script are recorded.
 *
 * Control (used by walk.mjs, not by the page):
 *   POST /__fx/reset   body: Scenario JSON   -> a fresh FixtureApi with that scenario
 *   GET  /__fx/calls                          -> the API calls recorded so far
 *
 * Run: tsx tests/safari/fixtureServer.ts   (env: FX_PORT=3200, UPSTREAM=http://127.0.0.1:3107)
 */
import http from "node:http";
import { FixtureApi, type Scenario } from "../e2e/fixtureApi";

const PORT = Number(process.env.FX_PORT ?? 3200);
const UPSTREAM = new URL(process.env.UPSTREAM ?? "http://127.0.0.1:3107");

/** One appointment, as the keypad specs use (tests/e2e/visitOnce.spec.ts, walkthrough.spec.ts). */
const LOOKUP = {
  lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  appointments: [{ choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null }],
};

type Handler = (route: FakeRoute) => unknown;
interface Fulfill {
  status?: number;
  contentType?: string;
  body?: string | Buffer;
  headers?: Record<string, string>;
}

let handlers: { pattern: string; handler: Handler }[] = [];
let api: FixtureApi;
const unmatched: string[] = [];

/** The shim page FixtureApi.install() is given: it only records route handlers. */
const shimPage = {
  async route(pattern: string, handler: Handler) {
    handlers.push({ pattern, handler });
  },
  async addInitScript() {
    // FixtureApi does not call it; recorded as a no-op in case a future version does.
  },
};

async function reset(scenario: Scenario): Promise<void> {
  handlers = [];
  api = new FixtureApi(scenario);
  await api.install(shimPage as never);
}

/** Playwright glob "**\/bff/**" / "**\/api/v1/**": the path contains that segment. */
function matches(pattern: string, path: string): boolean {
  const core = pattern.replace(/^\*\*/, "").replace(/\*\*$/, "");
  return path.includes(core);
}

class FakeRoute {
  done = false;
  constructor(
    private readonly req: http.IncomingMessage,
    private readonly res: http.ServerResponse,
    private readonly body: Buffer,
  ) {}
  request() {
    const req = this.req;
    const body = this.body;
    return {
      url: () => `http://localhost:${PORT}${req.url ?? "/"}`,
      method: () => req.method ?? "GET",
      headers: () => Object.fromEntries(Object.entries(req.headers).map(([k, v]) => [k.toLowerCase(), Array.isArray(v) ? v.join(", ") : String(v ?? "")])),
      postData: () => (body.length ? body.toString("utf8") : null),
      postDataBuffer: () => (body.length ? body : null),
      postDataJSON: () => (body.length ? JSON.parse(body.toString("utf8")) : null),
    };
  }
  async fulfill(f: Fulfill) {
    this.done = true;
    const headers: Record<string, string> = { "cache-control": "no-store", ...(f.headers ?? {}) };
    if (f.contentType) headers["content-type"] = f.contentType;
    const payload = f.body === undefined ? Buffer.alloc(0) : Buffer.isBuffer(f.body) ? f.body : Buffer.from(f.body);
    headers["content-length"] = String(payload.length);
    this.res.writeHead(f.status ?? 200, headers);
    this.res.end(payload);
  }
  async continue() {
    this.done = true;
    forward(this.req, this.res, this.body);
  }
  async fallback() {
    return this.continue();
  }
  async abort() {
    this.done = true;
    this.res.destroy();
  }
}

/** The capture script, run first in every document (nonce from the page's own CSP). */
const CAPTURE = `(()=>{if(window.__cap)return;const c=window.__cap={logs:[],errors:[],media:[],csp:[],t0:Date.now()};
const s=(a)=>{try{return a instanceof Error?(a.name+': '+a.message+(a.stack?'\\n'+a.stack.split('\\n').slice(0,4).join('\\n'):'')):typeof a==='object'?JSON.stringify(a).slice(0,600):String(a)}catch(e){return String(a)}};
const push=(arr,o)=>{o.t=Date.now()-c.t0;o.url=location.pathname;arr.push(o);if(arr.length>800)arr.shift();};
for(const lvl of ['log','info','warn','error','debug']){const o=console[lvl];console[lvl]=function(...a){push(c.logs,{level:lvl,msg:a.map(s).join(' ').slice(0,2000)});return o.apply(this,a)}}
addEventListener('error',(e)=>{if(e instanceof ErrorEvent){push(c.errors,{kind:'error',msg:String(e.message),src:e.filename+':'+e.lineno+':'+e.colno,stack:e.error&&e.error.stack?String(e.error.stack).slice(0,1500):null})}else{const t=e.target;if(t&&t!==window){push(c.errors,{kind:'resource',msg:(t.tagName||'?')+' failed: '+(t.currentSrc||t.src||t.href||''),code:t.error?t.error.code:null})}}},true);
addEventListener('unhandledrejection',(e)=>{push(c.errors,{kind:'unhandledrejection',msg:s(e.reason)})});
document.addEventListener('securitypolicyviolation',(e)=>{push(c.csp,{dir:e.violatedDirective,blocked:e.blockedURI,src:e.sourceFile+':'+e.lineNumber})});
for(const ev of ['play','playing','pause','ended','error','stalled','waiting','abort']){document.addEventListener(ev,(e)=>{const t=e.target;if(t&&t.tagName&&/^(AUDIO|VIDEO)$/.test(t.tagName))push(c.media,{ev,tag:t.tagName,src:String(t.currentSrc||t.src||'').slice(-120),err:t.error?t.error.code+' '+(t.error.message||''):null})},true)}
const P=HTMLMediaElement.prototype.play;HTMLMediaElement.prototype.play=function(){const el=this;let r;try{r=P.apply(this,arguments)}catch(e){push(c.media,{ev:'play-throw',tag:el.tagName,src:String(el.currentSrc||el.src||'').slice(-120),err:s(e)});throw e}if(r&&r.catch){r.catch((e)=>push(c.media,{ev:'play-rejected',tag:el.tagName,src:String(el.currentSrc||el.src||'').slice(-120),err:s(e)}))}return r};
const AC=window.AudioContext||window.webkitAudioContext;if(AC){const W=function(...a){const x=new AC(...a);push(c.media,{ev:'audiocontext-new',state:x.state});x.addEventListener&&x.addEventListener('statechange',()=>push(c.media,{ev:'audiocontext-state',state:x.state}));return x};W.prototype=AC.prototype;try{window.AudioContext=W}catch(e){}}
if(window.speechSynthesis){const sp=speechSynthesis.speak.bind(speechSynthesis);speechSynthesis.speak=function(u){push(c.media,{ev:'speechSynthesis.speak',text:String(u&&u.text||'').slice(0,80)});return sp(u)}}
})();`;

function forward(req: http.IncomingMessage, res: http.ServerResponse, body: Buffer): void {
  const headers = { ...req.headers, host: UPSTREAM.host, "accept-encoding": "identity" };
  const up = http.request({ hostname: UPSTREAM.hostname, port: UPSTREAM.port, path: req.url, method: req.method, headers }, (ur) => {
    const type = String(ur.headers["content-type"] ?? "");
    if (!type.includes("text/html")) {
      res.writeHead(ur.statusCode ?? 502, ur.headers);
      ur.pipe(res);
      return;
    }
    const chunks: Buffer[] = [];
    ur.on("data", (c: Buffer) => chunks.push(c));
    ur.on("end", () => {
      let html = Buffer.concat(chunks).toString("utf8");
      const csp = String(ur.headers["content-security-policy"] ?? "");
      const nonce = /'nonce-([^']+)'/.exec(csp)?.[1];
      const tag = `<script${nonce ? ` nonce="${nonce}"` : ""}>${CAPTURE}</script>`;
      html = html.includes("<head>") ? html.replace("<head>", `<head>${tag}`) : html.replace(/<head([^>]*)>/, `<head$1>${tag}`);
      const out = Buffer.from(html, "utf8");
      const h = { ...ur.headers };
      delete h["content-length"];
      delete h["transfer-encoding"];
      h["content-length"] = String(out.length);
      res.writeHead(ur.statusCode ?? 200, h);
      res.end(out);
    });
  });
  up.on("error", (e) => {
    if (!res.headersSent) res.writeHead(502, { "content-type": "text/plain" });
    res.end(`upstream error: ${e.message}`);
  });
  up.end(body);
}

const server = http.createServer((req, res) => {
  const chunks: Buffer[] = [];
  req.on("data", (c: Buffer) => chunks.push(c));
  req.on("end", async () => {
    const body = Buffer.concat(chunks);
    const path = new URL(req.url ?? "/", "http://x").pathname;
    try {
      if (path === "/__fx/reset" && req.method === "POST") {
        await reset(body.length ? (JSON.parse(body.toString("utf8")) as Scenario) : { presentation: {} });
        res.writeHead(200, { "content-type": "application/json" });
        return res.end(JSON.stringify({ ok: true }));
      }
      if (path === "/__fx/capture.js") {
        res.writeHead(200, { "content-type": "text/javascript" });
        return res.end(CAPTURE);
      }
      if (path === "/__fx/calls") {
        res.writeHead(200, { "content-type": "application/json" });
        return res.end(JSON.stringify({ calls: api.calls.map((c) => ({ method: c.method, path: c.path })), unmatched }));
      }
      if (path === "/api/v1/booth/lookup") {
        api.calls.push({ method: req.method ?? "POST", path, body: null });
        res.writeHead(200, { "content-type": "application/json", "cache-control": "no-store" });
        return res.end(JSON.stringify(LOOKUP));
      }
      const h = handlers.find((x) => matches(x.pattern, path));
      if (h) {
        const route = new FakeRoute(req, res, body);
        await h.handler(route);
        if (!route.done) {
          unmatched.push(`${req.method} ${path}`);
          await route.continue();
        }
        return;
      }
      forward(req, res, body);
    } catch (e) {
      console.error("[fx] handler error", req.method, path, e);
      if (!res.headersSent) res.writeHead(500, { "content-type": "text/plain" });
      res.end(`fixture server error: ${(e as Error).message}`);
    }
  });
});

await reset({ presentation: {} });
server.listen(PORT, () => console.log(`[fx] listening on ${PORT}, upstream ${UPSTREAM.href}`));
