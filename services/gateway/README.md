# Gateway (RB-09)

One small Python process per panel. It replaces the reverse proxy, the tunnel and the two Node servers
on the pod: no Docker, no Node, no new system package.

```sh
ONVIZIT_CONFIG_FILE=/opt/onvizit/etc/onvizit.toml onvizit-gateway --panel booth
ONVIZIT_CONFIG_FILE=/opt/onvizit/etc/onvizit.toml onvizit-gateway --panel admin
```

| | Patient booth | Admin panel |
| --- | --- | --- |
| Port (preferred) | `access.booth_port` (8443) | `access.admin_port` (8444) |
| Kiosk tunnel end (plain HTTP, `127.0.0.1` only) | `access.booth_loopback_port` (8080; 0: off) | none |
| Files | `web/patient` (export of `apps/patient-web`) | `web/admin` (export of `apps/ops-web`) |
| Handed to the API | `/api/v1/**`, and any WebSocket under it | `/admin/v1/**` |
| Microphone permission | this origin | none |

What it does:

- **Static files** (`static.py`): the rules of `docs/static-export.md`. `/kapasite/` is
  `kapasite/index.html`, `/kapasite` redirects and keeps the query, anything unknown is `404.html` with
  status 404. No dot files, no `csp.json`, nothing outside the folder. `_next/static/**` is cached for
  good; everything else is revalidated on each use, so a new release is seen without restarting a kiosk.
  Extra folders (mascot videos) are added under `[gateway.<panel>.mounts]`.
- **Headers** (`headers.py`): the set the edge sends today, on every response, and the hash-based
  Content-Security-Policy for pages from the export's `csp.json`.
- **Proxy** (`proxy.py`): method, path, query, body and cookies go to the API on loopback as they came;
  status, headers (every `Set-Cookie`) and body come back as they are. No login, no per-endpoint code:
  the API decides who may do what. `X-Forwarded-For/-Proto/-Host` are set by the gateway and any sent
  by the browser are dropped. A path with `.`, `..` or an empty part is refused before any request.
- **Speech socket** (`ws.py`): text and binary frames both ways, close codes passed on. The handshake
  is refused when the API refuses it, and when the page that opened it is not this gateway's own.
- **Address list** (optional): `allowed_cidrs` per panel. The peer address of the connection is
  checked; forwarding headers are never believed. Loopback is always allowed (local health checks).
- **Own endpoints**: `GET /healthz`, `GET /readyz` (asks the API's `/readyz`), `GET /version`.

## The kiosk tunnel: plain HTTP on loopback

The booth process also listens on `127.0.0.1:8080` (`access.booth_loopback_port`, `--loopback-http-port`,
`ONVIZIT_GATEWAY_LOOPBACK_HTTP_PORT`; 0 turns it off). The kiosks reach it through an SSH local forward and
open `http://localhost:8080`, which every browser treats as a secure context: the microphone works and no
certificate is trusted anywhere (`docs/handoff/kiosk-access.md`, `scripts/kiosk/`).

- It only ever binds a loopback address (`gateway.booth.loopback_http_bind`, `127.0.0.1` or `::1`;
  anything else is refused at start) and serves loopback peers only. The admin panel has none.
- Its requests reach the API marked `X-Onvizit-Listener: loopback-http` (a browser's copy is dropped on
  every listener): the API then sets the booth cookie without `Secure` and without the `__Host-` name.
  No `Strict-Transport-Security` is sent on it.
- Every kiosk arrives from the pod's own address there, so pages give each kiosk browser a random
  `onvizit_kiosk` cookie that the API counts its per-kiosk lookup limits by.
- A taken port leaves the booth's own port up and prints one line naming the setting.

## HTTPS or plain HTTP

Browsers open the microphone only on a secure page, so `access.scheme` is `https` unless changed.

- `https`: the pair at `[tls] cert` / `key`. If both files are there (the hospital's certificate) they
  are used as they are and never replaced. If neither is there, a self-signed pair is created on first
  start (ECDSA P-256, names: `access.public_host`, `127.0.0.1`, `localhost`; key mode 0600) and reused
  from then on, so the kiosk browser has to trust it once only. A different address later means a new
  certificate: remove both files and restart.
- `http`: at start the booth gateway prints the kiosk browser command with
  `--unsafely-treat-insecure-origin-as-secure=<booth link>`. Without HTTPS and without that flag the
  booth works by typing only; the page already says so when the microphone cannot be opened.

`Strict-Transport-Security` is off unless `gateway.hsts_max_age` is set, and is never sent over HTTP.
Browsers ignore it for an address, and for a host name it would force HTTPS on every other port of that
host and lock the kiosk out if the scheme is later switched to HTTP in the admin panel.

## Start-up failures

| Exit code | Meaning |
| --- | --- |
| 2 | A setting or the certificate cannot be used; the line names the key or the file. |
| 3 | The port is taken; the line names the port and the setting. |

## Logs

One line per request: panel, kind (`static`, `proxy`, `ws`, `health`, `refused`), method, status and
milliseconds. Never a path, a query string, a header, a body or an address. The server's own access log
is off and the HTTP client libraries are kept above INFO for the same reason.

## Settings

Bootstrap file sections `[access]`, `[gateway]`, `[gateway.booth]`, `[gateway.admin]`, `[tls]`
(`infra/onprem/onvizit.example.toml`). Each has an `ONVIZIT_GATEWAY_*` variable that wins: `PANEL`,
`PORT`, `SCHEME`, `BIND`, `PUBLIC_HOST`, `WEB_ROOT`, `API_URL`, `TLS_CERT`, `TLS_KEY`, `ALLOWED_CIDRS`,
`UPSTREAM_TIMEOUT_S`, `HSTS_MAX_AGE`, `LOOPBACK_HTTP_PORT`, `LOOPBACK_HTTP_BIND`. `api_url` must be a loopback address. Nothing is re-read while
running: a change of port or scheme in the admin panel rewrites the file and restarts the gateways.

## Not here

- `/bff/*`: the exports still call a few `/bff/*` paths of the Node servers (`/bff/context`,
  `/bff/session`, sign-in). The gateway has no such code; those calls move to `/api/v1/**` and
  `/admin/v1/**` with the onboarding, login and admin issues.
- Sign-in, device tokens, rate limits: the API.

## Tests

`cd services/gateway && uv run pytest`: route-table contract against a stand-in API, header snapshots
per panel and scheme, socket relay over real loopback sockets, log canaries, port and certificate
behaviour, both schemes end to end.
