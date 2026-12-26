import { createHash, createHmac, randomBytes } from "node:crypto";
import { existsSync, readFileSync, statSync } from "node:fs";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { extname, join, normalize } from "node:path";
import { contentSecurityPolicy } from "./staticServer";

/**
 * The pod's admin gateway and API in one small server, for browser tests of the on-prem admin panel:
 * the static export under the gateway's hash-only Content-Security-Policy, and `/admin/v1` with the
 * API's rules (docs/RUNBOOK-onprem.md): one answer for every refused sign-in, a hold after five
 * failures, real time-based one-time codes, an HttpOnly session cookie, `Origin` and `X-CSRF` on every
 * state change, settings with `If-Match`. It keeps everything in memory and serves plain HTTP, which is
 * the scheme the contract allows on a trusted network (the cookie then has no `Secure` flag and no
 * `__Host-` prefix, and the API sends a standing warning).
 *
 * Accounts and passwords here are made up for the tests.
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
const COOKIE = "onvizit_admin";
const B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
const THROTTLE_AFTER = 5;
const HOLD_S = 15 * 60;
const MIN_PASSWORD = 14;
export const ROLES = ["platform_operator", "content_author", "content_reviewer", "clinical_approver", "auditor", "records_viewer"];

export function base32(bytes: Buffer): string {
  let bits = "";
  for (const b of bytes) bits += b.toString(2).padStart(8, "0");
  return (bits.match(/.{1,5}/g) ?? []).map((c) => B32[parseInt(c.padEnd(5, "0"), 2)]).join("");
}

function unbase32(text: string): Buffer {
  let bits = "";
  for (const ch of text.replace(/\s|=/g, "").toUpperCase()) bits += B32.indexOf(ch).toString(2).padStart(5, "0");
  return Buffer.from((bits.match(/.{8}/g) ?? []).map((b) => parseInt(b, 2)));
}

/** RFC 6238, HMAC-SHA-1, 30 s, six digits: what an authenticator app shows for this secret now. */
export function totp(secretB32: string, at = Date.now(), offset = 0): string {
  const step = Buffer.alloc(8);
  step.writeBigUInt64BE(BigInt(Math.floor(at / 30_000) + offset));
  const mac = createHmac("sha1", unbase32(secretB32)).update(step).digest();
  const pos = mac[mac.length - 1]! & 0x0f;
  return String((mac.readUInt32BE(pos) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

type Account = {
  id: string;
  username: string;
  roles: string[];
  password: string;
  oneTime: boolean;
  secret: string | null;
  pending: string | null;
  closed: boolean;
  lastLogin: string | null;
  createdAt: string;
};
type Session = { token: string; accountId: string; scope: "full" | "enrol"; createdAt: number; lastSeen: number };
type SettingsDoc = { version: number; values: Record<string, unknown>; changed: string[]; items: Array<{ key: string; default: unknown; editable: boolean }>; limits: Record<string, Record<string, unknown>> };

export interface PanelServer {
  origin: string;
  /** Method and path of every `/admin/v1` request, in order. Bodies are never kept. */
  calls: Array<{ method: string; path: string; csrf: boolean }>;
  addAccount: (username: string, roles: string[], opts?: { password?: string; enrolled?: boolean }) => { secret: string | null; oneTimePassword: string | null };
  secretOf: (username: string) => string | null;
  /** Ends every session, as the API does when the idle window has passed. */
  expireSessions: () => void;
  setTwoPerson: (on: boolean) => void;
  settings: () => SettingsDoc;
  /** A change made "in another session": the version moves without this browser knowing. */
  changeElsewhere: (key: string, value: unknown) => void;
  /** A canned answer to `GET /admin/v1<path>` for a signed-in caller (the telemetry pages); cleared by reset. */
  answer: (path: string, body: unknown) => void;
  reset: () => void;
  close: () => Promise<void>;
}

const sha = (text: string) => createHash("sha256").update(text).digest("hex");
const csrfFor = (token: string) => sha(`onvizit-csrf:${token}`);
const uuid = () => {
  const h = randomBytes(16).toString("hex");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-4${h.slice(13, 16)}-a${h.slice(17, 20)}-${h.slice(20)}`;
};
const error = (status: number, code: string, headers: Record<string, string> = {}) => ({ status, body: { error: { code, message_tr: code, retryable: status === 429 } }, headers });
type Answer = { status: number; body?: unknown; headers?: Record<string, string> };

type PrevisitFixture = { list: { items: Array<Record<string, unknown>>; departments: unknown[]; statuses: unknown[] }; details: Record<string, unknown>; identities: Record<string, unknown> };

export async function startPanelServer(opts: { out: string; settingsFixture: string; previsitFixture?: string; idleMinutes?: number }): Promise<PanelServer> {
  const previsit: PrevisitFixture | null = opts.previsitFixture ? (JSON.parse(readFileSync(opts.previsitFixture, "utf8")) as PrevisitFixture) : null;
  const calls: PanelServer["calls"] = [];
  let accounts: Account[] = [];
  let sessions: Session[] = [];
  let failures = new Map<string, number>();
  let twoPerson = false;
  let reveals = new Map<string, number>();
  let settings: SettingsDoc = JSON.parse(readFileSync(opts.settingsFixture, "utf8")) as SettingsDoc;
  const idleS = (opts.idleMinutes ?? 30) * 60;
  /** One reported line (RB-57): no patient data, a de-identified note only. */
  const firstLine = () => ({
    line_key: "f".repeat(32),
    count: 4,
    open: 3,
    first_at: "2026-12-20T08:00:00Z",
    last_at: "2026-12-21T09:41:07Z",
    categories: { no_sound: 3, pronunciation: 1 },
    department: "dahiliye",
    item_id: "chest_pain_present",
    label: "Göğüs ağrısı",
    wording_id: "7b8d42d9d4ab357e",
    clip_id: "a".repeat(64),
    live: false,
    language: "tr",
    speaker: "viva",
    screens: ["question"],
    app_versions: ["0.1.0"],
    kit_versions: ["abcdef0123456789"],
    notes: [{ at: "2026-12-21T09:41:07Z", category: "no_sound", note: "[AD] hiç ses gelmedi" }],
    trace_ids: [],
  });
  let lineReports = [firstLine()];
  const kioskErrors = [
    { id: 2, reference: "B-AB12", at: "2026-12-23T07:20:00Z", kiosk: "device:k2", kiosk_label: "Giriş kiosku 2", error_class: "network", endpoint: "/api/v1/booth/sessions", method: "POST", code: "network", status: 0, correlation_id: "c0ffee01", source: "booth" },
    { id: 1, reference: "B-7K3Q", at: "2026-12-23T07:15:00Z", kiosk: "addr:192.0.2.10", kiosk_label: "192.0.2.10", error_class: "rate_limited", endpoint: "/api/v1/booth/lookup", method: "POST", code: "lookup_rate_limited", status: 429, correlation_id: "req-42", source: "server" },
  ];
  let limitWait = 41;
  let canned = new Map<string, unknown>();

  const reset = () => {
    lineReports = [firstLine()];
    canned = new Map();
    accounts = [];
    sessions = [];
    failures = new Map();
    twoPerson = false;
    reveals = new Map();
    settings = JSON.parse(readFileSync(opts.settingsFixture, "utf8")) as SettingsDoc;
    limitWait = 41;
    calls.length = 0;
  };

  const view = (a: Account) => ({
    id: a.id,
    username: a.username,
    roles: [...a.roles].sort(),
    status: a.closed ? "closed" : a.oneTime || !a.secret ? "first_login" : "active",
    code_enrolled: a.secret !== null,
    locked_until: null,
    one_time_password_expires_at: a.oneTime ? new Date(Date.now() + 72 * 3600_000).toISOString() : null,
    last_login_at: a.lastLogin,
    created_at: a.createdAt,
    open_sessions: sessions.filter((s) => s.accountId === a.id).length,
  });

  const addAccount: PanelServer["addAccount"] = (username, roles, o = {}) => {
    const enrolled = o.enrolled ?? true;
    const secret = enrolled ? base32(randomBytes(20)) : null;
    const password = o.password ?? randomBytes(18).toString("base64url");
    accounts.push({ id: uuid(), username, roles, password, oneTime: !enrolled, secret, pending: null, closed: false, lastLogin: null, createdAt: new Date().toISOString() });
    return { secret, oneTimePassword: enrolled ? null : password };
  };

  const open = (a: Account, scope: Session["scope"]): Answer => {
    const token = randomBytes(32).toString("base64url");
    sessions.push({ token, accountId: a.id, scope, createdAt: Date.now(), lastSeen: Date.now() });
    return {
      status: 200,
      body: { status: scope === "full" ? "ok" : "password_change_required", csrf_token: csrfFor(token) },
      headers: { "Set-Cookie": `${COOKIE}=${token}; HttpOnly; Max-Age=28800; Path=/; SameSite=Strict`, "Cache-Control": "no-store" },
    };
  };

  const api = (req: IncomingMessage, url: URL, body: Record<string, unknown>, origin: string): Answer => {
    const path = url.pathname.replace("/admin/v1", "");
    const method = req.method ?? "GET";
    const unsafe = method !== "GET";
    const cookie = (req.headers.cookie ?? "").split(/;\s*/).find((c) => c.startsWith(`${COOKIE}=`))?.slice(COOKIE.length + 1);
    const warnings = [{ code: "plain_http", message_tr: "plain_http" }];

    if (path === "/auth/info" && method === "GET") return { status: 200, body: { scheme: "http", warnings } };
    if (unsafe && req.headers.origin !== origin) return error(403, "origin_mismatch");

    if (path === "/auth/login" && method === "POST") {
      const username = String(body.username ?? "").trim().toLowerCase();
      if ((failures.get(username) ?? 0) >= THROTTLE_AFTER) return error(429, "too_many_attempts", { "Retry-After": String(HOLD_S) });
      const a = accounts.find((x) => x.username === username);
      const passwordOk = a !== undefined && !a.closed && a.password === body.password;
      const codeOk = passwordOk && (a.oneTime || (a.secret !== null && [-1, 0, 1].some((o) => totp(a.secret!, Date.now(), o) === body.code)));
      if (!a || !codeOk) {
        failures.set(username, (failures.get(username) ?? 0) + 1);
        // One answer for a wrong password, a wrong code and an unknown or closed account.
        return error(401, "invalid_credentials");
      }
      failures.delete(username);
      a.lastLogin = new Date().toISOString();
      return open(a, a.oneTime ? "enrol" : "full");
    }

    const session = sessions.find((s) => s.token === cookie);
    if (!session) return error(401, "unauthorized");
    const me = accounts.find((a) => a.id === session.accountId);
    if (!me || me.closed) return error(401, "unauthorized");
    if (unsafe && req.headers["x-csrf"] !== csrfFor(session.token)) return error(403, "csrf_failed");
    session.lastSeen = Date.now();
    const enrolment = (a: Account) => {
      a.pending = base32(randomBytes(20));
      return { totp_secret: a.pending, otpauth_uri: `otpauth://totp/${encodeURIComponent(`Önvizit:${a.username}`)}?secret=${a.pending}&issuer=${encodeURIComponent("Önvizit")}&algorithm=SHA1&digits=6&period=30` };
    };
    const weak = (p: unknown) => typeof p !== "string" || p.length < MIN_PASSWORD || p.toLowerCase().includes(me.username) || new Set(p).size < 6;
    const fresh = (code: unknown, secret: string | null) => secret !== null && [-1, 0, 1].some((o) => totp(secret, Date.now(), o) === code);

    if (path === "/auth/session" && method === "GET") {
      return {
        status: 200,
        headers: { "Cache-Control": "no-store" },
        body: {
          sub: me.id,
          username: me.username,
          roles: [...me.roles].sort(),
          status: session.scope === "full" ? "ok" : "password_change_required",
          csrf_token: csrfFor(session.token),
          idle_expires_at: new Date(Date.now() + idleS * 1000).toISOString(),
          expires_at: new Date(session.createdAt + 8 * 3600_000).toISOString(),
          idle_timeout_s: idleS,
          expires_in_s: Math.floor((session.createdAt + 8 * 3600_000 - Date.now()) / 1000),
          two_person_approval: twoPerson,
          scheme: "http",
          warnings,
        },
      };
    }
    if (path === "/auth/logout" && method === "POST") {
      sessions = sessions.filter((s) => s !== session);
      return { status: 204, headers: { "Set-Cookie": `${COOKIE}=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict` } };
    }
    if (path === "/auth/first-login/begin" && method === "POST") {
      return session.scope === "enrol" ? { status: 200, body: enrolment(me) } : error(409, "already_enrolled");
    }
    if (path === "/auth/first-login/complete" && method === "POST") {
      if (session.scope !== "enrol") return error(409, "already_enrolled");
      if (!me.pending) return error(409, "first_login_not_begun");
      if (weak(body.new_password) || body.new_password === me.password) return error(422, "weak_password");
      if (!fresh(body.code, me.pending)) return error(401, "invalid_credentials");
      Object.assign(me, { password: body.new_password, oneTime: false, secret: me.pending, pending: null });
      sessions = sessions.filter((s) => s.accountId !== me.id);
      return open(me, "full");
    }
    if (session.scope !== "full") return error(403, "password_change_required");

    if (path === "/auth/password" && method === "POST") {
      if (body.current_password !== me.password || !fresh(body.code, me.secret)) return error(403, "reauth_failed");
      if (weak(body.new_password) || body.new_password === me.password) return error(422, "weak_password");
      me.password = String(body.new_password);
      sessions = sessions.filter((s) => s.accountId !== me.id);
      return open(me, "full");
    }
    if (path === "/auth/totp/begin" && method === "POST") {
      if (body.current_password !== me.password || !fresh(body.code, me.secret)) return error(403, "reauth_failed");
      return { status: 200, body: enrolment(me) };
    }
    if (path === "/auth/totp/complete" && method === "POST") {
      if (!me.pending) return error(409, "code_change_not_begun");
      if (!fresh(body.code, me.pending)) return error(403, "reauth_failed");
      Object.assign(me, { secret: me.pending, pending: null });
      sessions = sessions.filter((s) => s.accountId !== me.id);
      return open(me, "full");
    }

    if (method === "GET" && canned.has(path)) return { status: 200, body: canned.get(path), headers: { "Cache-Control": "no-store" } };
    if (path === "/settings" && method === "GET") return { status: 200, body: settings, headers: { "Cache-Control": "no-store" } };
    const setting = /^\/settings\/([^/]+)$/.exec(path);
    if (setting && method === "PUT") {
      if (!me.roles.includes("platform_operator")) return error(403, "forbidden");
      const key = decodeURIComponent(setting[1]!);
      const item = settings.items.find((i) => i.key === key);
      if (!item) return error(404, "unknown_key");
      if (!item.editable) return error(409, "restart_apply_unavailable");
      const given = String(req.headers["if-match"] ?? "");
      if (!/^\d+$/.test(given)) return error(428, "version_required");
      if (Number(given) !== settings.version) return error(409, "version_conflict");
      const limits = settings.limits[key] ?? {};
      const value = body.value;
      const outside =
        (typeof value === "number" && ((typeof limits.minimum === "number" && value < limits.minimum) || (typeof limits.maximum === "number" && value > limits.maximum))) ||
        (Array.isArray(limits.enum) && !limits.enum.includes(value as never)) ||
        (typeof value === "string" && typeof limits.maxLength === "number" && value.length > limits.maxLength);
      if (outside) return error(422, "out_of_bounds");
      settings.version += 1;
      settings.values[key] = value;
      if (!settings.changed.includes(key)) settings.changed.push(key);
      return { status: 200, body: { key, value, version: settings.version } };
    }

    // The pre-visit rows, read-only, from the fixture: the list filters as the API does; reveals count per account.
    if (path === "/previsit" || path.startsWith("/previsit/")) {
      if (!me.roles.some((r) => r === "platform_operator" || r === "records_viewer")) return error(403, "forbidden");
      if (!previsit) return error(404, "record_not_found");
      const noStore = { "Cache-Control": "no-store" };
      if (path === "/previsit" && method === "GET") {
        const q = url.searchParams;
        const items = previsit.list.items.filter(
          (i) =>
            (!q.get("red") || String(i.red) === q.get("red")) &&
            (!q.get("status") || i.status === q.get("status")) &&
            (!q.get("department") || i.department_code === q.get("department")) &&
            (!q.get("from") || String(i.visit_date) >= q.get("from")!) &&
            (!q.get("to") || String(i.visit_date) <= q.get("to")!),
        );
        return { status: 200, body: { ...previsit.list, items, total: items.length, limit: 25, offset: 0 }, headers: noStore };
      }
      const one = /^\/previsit\/([^/]+)(\/reveal)?$/.exec(path);
      const row = one ? previsit.details[decodeURIComponent(one[1]!)] : undefined;
      if (one && !one[2] && method === "GET") return row ? { status: 200, body: row, headers: noStore } : error(404, "record_not_found");
      if (one && one[2] && method === "POST") {
        const who = previsit.identities[decodeURIComponent(one[1]!)];
        reveals.set(me.id, (reveals.get(me.id) ?? 0) + 1);
        if ((reveals.get(me.id) ?? 0) > 10) return error(429, "too_many_reveals", { "Retry-After": "600" });
        return who ? { status: 200, body: who, headers: noStore } : error(404, "record_not_found");
      }
      return error(405, "method_not_allowed");
    }

    // RB-57: the booth's line reports by line, and the speech row's "Ses yok" alert.
    if (path === "/line-reports/lines" && method === "GET") {
      if (!me.roles.includes("platform_operator")) return error(403, "forbidden");
      return { status: 200, body: { items: lineReports, total: lineReports.length, offset: 0, limit: 50 }, headers: { "Cache-Control": "no-store" } };
    }
    const lineMark = /^\/line-reports\/lines\/([0-9a-f]{32})\/handled$/.exec(path);
    if (lineMark && method === "POST") {
      const line = lineReports.find((l) => l.line_key === lineMark[1]);
      if (!line) return error(404, "not_found");
      const changed = body.handled ? line.open : line.count - line.open;
      line.open = body.handled ? 0 : line.count;
      return { status: 200, body: { line_key: line.line_key, changed, count: line.count, open: line.open } };
    }
    if (path === "/telemetry/endpoints" && method === "GET") {
      const booth = { no_sound_1h: 3, no_sound_24h: 4, lines_24h: 1, last_at: "2026-12-21T09:41:07Z", alert: "alarm" };
      const row = { last_success_at: "2026-12-21T09:40:00Z", last_error_at: null, last_error_code: null, p50_ms: 420, p95_ms: 900, calls_1h: 12, calls_24h: 80, error_rate_1h: 0, error_rate_24h: 0, recent: [] };
      return { status: 200, body: { inference_reachable: true, booth_reports: booth, endpoints: [{ ...row, service: "inference", endpoint: "tts", state: "up", booth_reports: booth }, { ...row, service: "inference", endpoint: "stt", state: "up" }] } };
    }

    const reader = me.roles.some((r) => r === "platform_operator" || r === "auditor");
    const manager = me.roles.includes("platform_operator");
    if (path === "/accounts" && method === "GET") {
      if (!reader) return error(403, "forbidden");
      return { status: 200, body: { accounts: accounts.map(view), pending: [], roles: ROLES, two_person_approval: twoPerson } };
    }
    if (path === "/accounts" && method === "POST") {
      if (!manager) return error(403, "forbidden");
      const username = String(body.username ?? "").trim().toLowerCase();
      const roles = Array.isArray(body.roles) ? (body.roles as string[]) : [];
      if (!/^[a-z0-9][a-z0-9._-]{2,63}$/.test(username)) return error(422, "invalid_username");
      if (roles.length === 0 || roles.some((r) => !ROLES.includes(r))) return error(422, "invalid_role");
      if (accounts.some((a) => a.username === username)) return error(409, "username_taken");
      const { oneTimePassword } = addAccount(username, roles, { enrolled: false });
      const a = accounts[accounts.length - 1]!;
      return { status: 201, body: { status: "applied", account: view(a), one_time_password: oneTimePassword, one_time_password_expires_at: view(a).one_time_password_expires_at } };
    }
    // "Kiosk hataları": two booth errors under their reference codes; one kiosk held by the lookup limit.
    if (path === "/kiosk-errors/summary" && method === "GET") {
      return { status: 200, body: { day: "2026-12-23", today: kioskErrors.length, by_class: { rate_limited: 1, network: 1 }, last_24h: kioskErrors.length, latest_at: kioskErrors[0]!.at, kiosks_limited_now: limitWait > 0 ? 1 : 0 } };
    }
    if (path === "/kiosk-errors" && method === "GET") {
      const q = (url.searchParams.get("q") ?? "").toUpperCase().replace(/^B-/, "");
      const cls = url.searchParams.get("class");
      const items = kioskErrors.filter((e) => (!q || e.reference.slice(2).includes(q)) && (!cls || e.error_class === cls));
      const counts = { rate_limited: 0, lookup_failed: 0, start_failed: 0, network: 0, server: 0, client: 0 } as Record<string, number>;
      for (const e of items) counts[e.error_class] = (counts[e.error_class] ?? 0) + 1;
      return {
        status: 200,
        body: {
          items,
          total: items.length,
          offset: 0,
          limit: 50,
          counts,
          kiosks: [
            { kiosk: "addr:192.0.2.10", kiosk_label: "192.0.2.10", count: 1 },
            { kiosk: "device:k2", kiosk_label: "Giriş kiosku 2", count: 1 },
          ],
          rate_limits: [{ kiosk: "addr:192.0.2.10", kiosk_label: "192.0.2.10", hits: 3, last_at: kioskErrors[1]!.at, wait_s: limitWait }],
        },
      };
    }
    if (path === "/kiosk-errors/reset-limit" && method === "POST") {
      if (!manager) return error(403, "forbidden");
      if (body.kiosk !== "addr:192.0.2.10") return error(422, "invalid_field");
      limitWait = 0;
      return { status: 200, body: { kiosk: body.kiosk, cleared: 3, reset_by: me.username, reset_at: new Date().toISOString() } };
    }
    const account = /^\/accounts\/([^/]+)\/(reset|lock|unlock|roles|sessions\/revoke)$/.exec(path);
    if (account) {
      const target = accounts.find((a) => a.id === account[1]);
      const action = account[2]!;
      if (action === "sessions/revoke") {
        if (!manager && target?.id !== me.id) return error(403, "forbidden");
        if (!target) return error(404, "account_not_found");
        const before = sessions.length;
        sessions = sessions.filter((s) => s.accountId !== target.id || s === session);
        return { status: 200, body: { revoked: before - sessions.length } };
      }
      if (!manager) return error(403, "forbidden");
      if (!target) return error(404, "account_not_found");
      if ((action === "lock" || action === "roles") && target.id === me.id) return error(409, "self_action_refused");
      if (action === "reset") {
        Object.assign(target, { password: randomBytes(18).toString("base64url"), oneTime: true, secret: null, pending: null });
        sessions = sessions.filter((s) => s.accountId !== target.id);
        return { status: 200, body: { status: "applied", account: view(target), one_time_password: target.password, one_time_password_expires_at: view(target).one_time_password_expires_at } };
      }
      if (action === "lock") {
        target.closed = true;
        sessions = sessions.filter((s) => s.accountId !== target.id);
      } else if (action === "unlock") target.closed = false;
      else target.roles = (body.roles as string[]) ?? target.roles;
      return { status: 200, body: { status: "applied", account: view(target) } };
    }
    // Hata kaynağı (the step tracer): made-up error groups and one trace (tests/fixtures/onprem/steps.json).
    if (path.startsWith("/steps/") && method === "GET") {
      if (!me.roles.includes("platform_operator")) return error(403, "forbidden");
      const steps = JSON.parse(readFileSync(join(process.cwd(), "tests/fixtures/onprem/steps.json"), "utf8")) as { groups: Record<string, unknown>; traces: Record<string, unknown> };
      if (path === "/steps/groups") return { status: 200, body: { ...steps.groups, days: Number(url.searchParams.get("days") ?? 7) } };
      const trace = steps.traces[path.slice("/steps/traces/".length)];
      return trace ? { status: 200, body: trace } : error(404, "not_found");
    }
    return error(404, "not_found");
  };

  const send = (res: ServerResponse, status: number, type: string, body: string | Buffer, extra: Record<string, string> = {}) => {
    res.writeHead(status, { "Content-Type": type, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", ...extra });
    res.end(body);
  };

  const server = createServer((req, res) => {
    const url = new URL(req.url ?? "/", "http://panel.invalid");
    const origin = `http://${req.headers.host ?? ""}`;
    if (url.pathname.startsWith("/admin/v1/")) {
      const chunks: Buffer[] = [];
      req.on("data", (c: Buffer) => chunks.push(c));
      req.on("end", () => {
        let body: Record<string, unknown> = {};
        try {
          body = chunks.length ? (JSON.parse(Buffer.concat(chunks).toString("utf8")) as Record<string, unknown>) : {};
        } catch {
          body = {};
        }
        calls.push({ method: req.method ?? "GET", path: url.pathname, csrf: typeof req.headers["x-csrf"] === "string" });
        const answer = api(req, url, body, origin);
        // As the gateway does for everything that is not a page.
        const headers = { "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'", ...answer.headers };
        if (answer.status === 204) {
          res.writeHead(204, headers);
          return res.end();
        }
        send(res, answer.status, "application/json", JSON.stringify(answer.body ?? {}), headers);
      });
      return;
    }
    const rel = normalize(decodeURIComponent(url.pathname)).replace(/^(\.\.[/\\])+/, "");
    let file = join(opts.out, rel);
    if (!file.startsWith(opts.out)) return send(res, 403, "text/plain", "forbidden");
    if (existsSync(file) && statSync(file).isDirectory()) {
      if (!url.pathname.endsWith("/")) return send(res, 301, "text/plain", "", { Location: `${url.pathname}/${url.search}` });
      file = join(file, "index.html");
    }
    const type = TYPES[extname(file)] ?? "application/octet-stream";
    const csp = { "Content-Security-Policy": contentSecurityPolicy(opts.out) };
    if (!existsSync(file)) return send(res, 404, TYPES[".html"]!, readFileSync(join(opts.out, "404.html")), csp);
    return send(res, 200, type, readFileSync(file), type.startsWith("text/html") ? csp : undefined);
  });

  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address() as AddressInfo;
  return {
    origin: `http://127.0.0.1:${port}`,
    calls,
    addAccount,
    secretOf: (username) => {
      const a = accounts.find((x) => x.username === username);
      return a?.secret ?? a?.pending ?? null;
    },
    expireSessions: () => {
      sessions = [];
    },
    setTwoPerson: (on) => {
      twoPerson = on;
    },
    settings: () => settings,
    changeElsewhere: (key, value) => {
      settings.version += 1;
      settings.values[key] = value;
      if (!settings.changed.includes(key)) settings.changed.push(key);
    },
    answer: (path, body) => {
      canned.set(path, body);
    },
    reset,
    close: () => new Promise<void>((resolve) => server.close(() => resolve())),
  };
}
