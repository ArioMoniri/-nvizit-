# Static export of the two frontends (RB-08)

The pod has no Node runtime. `apps/patient-web` (booth) and `apps/ops-web` (admin console) therefore
build in two modes from the same source:

| | Server mode (cloud default) | Static mode (pod) |
|---|---|---|
| Build | `pnpm -r build` | `scripts/bundle/build_static.sh [DEST]` |
| Switch | none | `ONVIZIT_STATIC_EXPORT=1` |
| Output | `.next/standalone` (needs Node 22) | `apps/<app>/out/` (plain files) |
| `/api/v1/*`, `/bff/*` | Next.js route handlers (BFF) | the gateway (RB-09), same paths and JSON |
| Session check (console) | server layout reads the cookie | browser asks `GET /bff/session` |
| CSP | per-request nonce (`src/proxy.ts`) | hashes from `out/csp.json` |
| API address | this origin | `/runtime-config.json`, this origin by default |

`scripts/bundle/build_static.sh` builds both apps, writes `csp.json`, runs
`scripts/bundle/static_export.test.mjs` and, with `DEST`, copies the result to `DEST/web/patient` and
`DEST/web/admin`. A server build in `.next` is moved aside during the export and put back.

## What the static build leaves out

Static mode sets `pageExtensions: ["tsx"]`. Pages and layouts are `.tsx`; every server file is `.ts`
(`route.ts`, `proxy.ts`, `instrumentation.ts`), so none of them is compiled. The gateway has to answer
these paths itself:

- Booth: `/api/v1/**` (proxy to the api, including the `…/stt` WebSocket and `/api/v1/clips/*`),
  `GET /bff/context`, `POST /bff/reset`, `/bff/auth/login`, `/bff/auth/callback`. Where `POST /bff/reset`
  answers 404 or 405 the booth ends the session with `POST /api/v1/booth/reset` instead (RB-66).
- Console: `ANY /bff/ops/**` (proxy to metrics `/ops/v1/**`), `/bff/auth/login`, `/bff/auth/callback`,
  `POST /bff/auth/logout`, and **new** `GET /bff/session`.
- Both: `healthz`, `readyz`, `metrics`, `version`, the security headers of `next.config.ts` and the CSP.

`GET /bff/session` (console, static mode only): `200 {"name": string, "roles": string[]}` for a valid
session, `401` otherwise. It carries no token. The console renders nothing before the answer and goes to
`/giris/?neden=sure&geri=<path>` on 401. It is a convenience for the shell only: every dataset is still
authorised per request by `/bff/ops/**`.

On the pod the admin gateway proxies `/admin/v1/**` only, and the console is the admin panel. The export
decides in the browser: `GET /admin/v1/auth/info` answered with `{scheme, warnings}` means local accounts,
so `/giris/` is the sign-in form (password, then one-time code) and the shell shows the panel's pages
(`/ayarlar/`, `/hesaplar/`, `/kayitlar/`, `/hesabim/`) through the one client `apps/ops-web/src/lib/adminApi.ts`. Any
other answer keeps the `/bff/session` flow above. A new panel page is one entry in
`apps/ops-web/src/onprem/nav.ts` (address, label, roles) and uses `adminApi` for its calls.

`scripts/ci/no_new_route_handlers.sh` fails CI on a new `route.ts` (the existing ones are listed in
`scripts/ci/route_handlers.allow`, which may only shrink) and on a server file named `.tsx` or a page
named `.ts`.

## Serving the files

- Directory addresses: `trailingSlash` is on, so `/kapasite/` is `kapasite/index.html`. Redirect
  `/kapasite` to `/kapasite/` and keep the query string. Unknown paths get `404.html` with status 404.
- Every HTML response is `Cache-Control: no-store` (RB-66: Back or the back/forward cache never shows an
  earlier patient); hashed `_next/static/` files are immutable, the other files `no-cache`.
- The booth has no service worker. Its exported page is the boot splash (one flat colour, the first screen's
  page; its style inlined in `<head>` and allowed by its hash in `style-src`); the booth draws a view only
  once `GET /api/v1/booth/presentation` says which, so the first paint after an update is never an older screen.
- `robots.txt` is a file in both exports (`Disallow: /`); also send `X-Robots-Tag: noindex, nofollow`.
- Content-Security-Policy for HTML responses, built from `csp.json`
  (`{"script-src": ["'sha256-…'"], "style-src": []}`):

  ```
  default-src 'self'; script-src 'self' <script-src hashes>; style-src 'self' <style-src hashes>;
  style-src-attr 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self';
  connect-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self';
  frame-ancestors 'none'
  ```

  No `'unsafe-inline'`, no `'unsafe-eval'`, no nonce. The hashes change with every build, so `csp.json`
  travels with the files. `apps/*/tests/static/static.spec.ts` loads every page under this policy in
  Chromium and fails on any violation.

## Runtime configuration

Each app fetches `/runtime-config.json` once, before its first API call
(`packages/ui/src/runtime/config.ts`). The file is plain JSON next to `index.html`; the installer or the
admin panel may rewrite it without a rebuild:

```json
{ "api_base": "", "api_port": null }
```

| Field | Meaning |
|---|---|
| `api_base` | Where `/api/v1/*` and `/bff/*` live. `""`: the page's own origin (normal pod layout: the gateway serves files and API on one port). `"/prefix"`: a path on the same origin. `"http://host:port"`: another origin, for example `http://127.0.0.1:18080` in a local trial. |
| `api_port` | Used when `api_base` is empty: same scheme and host as the page, this port. The installer can write the port it picked without knowing the address the browser will use. |

A missing, unreadable or invalid file means same origin. With another origin the apps send cookies with
`credentials: "include"`, so that origin must answer CORS with credentials and the page's CSP needs it in
`connect-src`; the booth's speech WebSocket follows the same base. Same origin needs neither and is the
recommended layout.

The exported files contain no host name, address or port
(`scripts/bundle/static_export.test.mjs`: "contains no absolute host").

## Tests

| What | Command |
|---|---|
| Config parsing, gate | `pnpm -C packages/ui test` |
| API client, links, session shell with a config | `pnpm -C apps/patient-web test`, `pnpm -C apps/ops-web test` |
| Hash list | `uv run pytest -o addopts="" scripts/tests/test_csp_hashes.py` |
| Export contents (pages, no server route, config, no host, hashes) | `scripts/bundle/build_static.sh` |
| Export in a browser, as files on a free port | `pnpm -r --if-present e2e:static` (after the build) |
