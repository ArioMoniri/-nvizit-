// @vitest-environment node
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import startSession from "../fixtures/start_session.json";
import redState from "../fixtures/states/red.json";

/**
 * BFF route handlers against local HTTP stand-ins for services/api and services/inference that check
 * what the real services check (booth cookie, staff header, per-caller internal token). Only the
 * Next.js request scope (cookie jar, `after`) and the Keycloak round trips are replaced.
 */

type Opts = { maxAge?: number };
const jar = new Map<string, { value: string; opts: Opts }>();
const cookieStore = {
  get: (name: string) => (jar.has(name) ? { name, value: jar.get(name)!.value } : undefined),
  set: (name: string, value: string, opts: Opts = {}) => {
    if (opts.maxAge !== undefined && opts.maxAge <= 0) jar.delete(name);
    else jar.set(name, { value, opts });
  },
  delete: (arg: string | { name: string }) => jar.delete(typeof arg === "string" ? arg : arg.name),
};
const deferred: Promise<unknown>[] = [];

vi.mock("server-only", () => ({}));
vi.mock("next/headers", () => ({ cookies: async () => cookieStore }));
vi.mock("next/server", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next/server")>()),
  after: (fn: () => unknown) => {
    deferred.push(Promise.resolve().then(fn));
  },
}));
vi.mock("@/server/oidc", () => ({
  boothAccessToken: async () => "booth-device-token",
  completeLogin: async () => ({ sub: "staff-1", name: "Ayla", access_token: "staff-jwt", expires_in: 300 }),
}));

const SID = startSession.session_id;
const API_TOKEN = "api-booth-token-abc";
const BFF_INTERNAL = "booth-bff-internal-token";

interface Seen {
  method: string;
  path: string;
  headers: IncomingMessage["headers"];
}
const apiSeen: Seen[] = [];
/** Booth tokens services/api has ended (`POST /booth/reset`). */
const ended = new Set<string>();
const infSeen: Seen[] = [];

function send(res: ServerResponse, status: number, body: unknown, headers: Record<string, string | string[]> = {}) {
  res.writeHead(status, { "content-type": "application/json", ...headers });
  res.end(JSON.stringify(body));
}

const boothCookieOf = (h: IncomingMessage["headers"]) => /(?:^|;\s*)__Host-onvizit_booth=([^;]+)/.exec(h.cookie ?? "")?.[1];

/** What the api stand-in answers on its catalog routes: a body, or an HTTP status to fail with. */
const catalog: { departments: unknown; languages: unknown; phrases: unknown } = { departments: [], languages: [], phrases: 404 };

/** services/api booth routes: issues `__Host-onvizit_booth` and requires it on /sessions/{id}/*. */
function api(req: IncomingMessage, res: ServerResponse) {
  const path = req.url ?? "";
  apiSeen.push({ method: req.method ?? "", path, headers: req.headers });
  if (req.headers.authorization !== "Bearer booth-device-token") return send(res, 401, { error: { code: "unauthorized" } });
  if (req.method === "GET" && (path === "/api/v1/booth/departments" || path === "/api/v1/booth/languages")) {
    const body = path.endsWith("departments") ? catalog.departments : catalog.languages;
    return typeof body === "number" ? send(res, body, { error: { code: "unavailable" } }) : send(res, 200, body);
  }
  if (req.method === "GET" && path.startsWith("/api/v1/booth/phrases?")) {
    const body = catalog.phrases;
    return typeof body === "number" ? send(res, body, { error: { code: "not_found" } }) : send(res, 200, body);
  }
  if (req.method === "POST" && path === "/api/v1/booth/sessions") {
    if (req.headers["x-staff-authorization"] !== "Bearer staff-jwt") return send(res, 401, { error: { code: "unauthorized" } });
    // resume_until is relative to now: a fixed instant would expire the booth cookie once it passes.
    return send(res, 201, { ...startSession, resume_until: new Date(Date.now() + 60 * 60 * 1000).toISOString() }, {
      "set-cookie": `__Host-onvizit_booth=${API_TOKEN}; HttpOnly; Max-Age=600; Path=/; SameSite=strict; Secure`,
    });
  }
  if (req.method === "POST" && path === "/api/v1/booth/reset") {
    // RB-66: the session of the cookie sent ends; that token is refused from now on.
    const sent = boothCookieOf(req.headers);
    if (sent) ended.add(sent);
    return send(res, 200, { ok: true }, { "set-cookie": "__Host-onvizit_booth=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=strict" });
  }
  const m = /^\/api\/v1\/sessions\/([^/]+)\/(.+)$/.exec(path);
  if (!m) return send(res, 404, { error: { code: "not_found" } });
  const cookie = boothCookieOf(req.headers);
  if (!cookie) return send(res, 401, { error: { code: "booth_cookie_missing" } });
  if (cookie !== API_TOKEN || m[1] !== SID || ended.has(cookie)) return send(res, 401, { error: { code: "booth_cookie_invalid" } });
  if (m[2] === "state") return send(res, 200, startSession.state);
  if (m[2] === "tts" && req.method === "POST") return send(res, 200, { clip_url: "/api/v1/clips/" + "e".repeat(64) + ".mp3" });
  if (m[2] === "red/acknowledge" && req.method === "POST") {
    if (req.headers["x-staff-authorization"] !== "Bearer staff-jwt") return send(res, 401, { error: { code: "unauthorized" } });
    return send(res, 200, redState);
  }
  if (m[2] === "recordings/intake" && req.method === "POST") {
    if (req.headers["content-type"] !== "audio/webm") return send(res, 415, { error: { code: "unsupported_media_type" } });
    return send(res, 201, { recording_id: "rec-1" });
  }
  if (/^answers\/[^/]+$/.test(m[2]!) && req.method === "PUT") return send(res, 200, startSession.state);
  if (m[2] === "staff-call" && req.method === "POST") return send(res, 202, { status: "accepted", called_at: "2026-12-10T09:00:00Z" });
  if (/^answers\/[^/]+\/interpret$/.test(m[2]!) && req.method === "POST") {
    return send(res, 200, { candidates: [{ code: "no", label: "Hayır", quote: "yok" }], needs_confirmation: true });
  }
  if (m[2] === "done") {
    return send(res, 200, { visit_time: null, location_tr: null }, {
      "set-cookie": '__Host-onvizit_booth=""; expires=Thu, 01 Jan 1970 00:00:00 GMT; HttpOnly; Max-Age=0; Path=/; SameSite=strict; Secure',
    });
  }
  return send(res, 404, { error: { code: "not_found" } });
}

/** services/inference: /tts and /internal/gpu/warm need a caller token; /clips is public. */
function inference(req: IncomingMessage, res: ServerResponse) {
  const path = req.url ?? "";
  infSeen.push({ method: req.method ?? "", path, headers: req.headers });
  const sha = "a".repeat(64);
  if (req.method === "GET" && path === `/clips/${sha}.mp3`) {
    res.writeHead(200, { "content-type": "audio/mpeg", "cache-control": "public, max-age=31536000, immutable", etag: `"${sha}"` });
    return res.end(Buffer.from([0x49, 0x44, 0x33]));
  }
  if (req.headers.authorization !== `Bearer ${BFF_INTERNAL}`) return send(res, 401, { detail: "unauthorized" });
  const role = req.headers["x-onvizit-actor-role"];
  if (role && role !== "booth_bff") return send(res, 403, { detail: "forbidden" });
  if (req.method === "POST" && path === "/tts") return send(res, 200, { clip_url: `/api/v1/clips/${sha}.mp3` });
  if (req.method === "POST" && path === "/internal/gpu/warm") return send(res, 202, { state: "launching" });
  return send(res, 404, { detail: "not_found" });
}

let apiServer: Server;
let infServer: Server;
const listen = (s: Server) => new Promise<string>((ok) => s.listen(0, "127.0.0.1", () => ok(`http://127.0.0.1:${(s.address() as AddressInfo).port}`)));

beforeAll(async () => {
  apiServer = createServer(api);
  infServer = createServer(inference);
  process.env.API_BASE_URL = `${await listen(apiServer)}/api/v1`;
  process.env.INFERENCE_BASE_URL = await listen(infServer);
  process.env.INTERNAL_TOKEN = BFF_INTERNAL;
  process.env.SESSION_SECRET = "unit-test-cookie-secret-0123456789abcdef";
  process.env.PUBLIC_ORIGIN = "https://onvizit.test";
});
afterAll(() => {
  apiServer.close();
  infServer.close();
});
beforeEach(async () => {
  (await import("@/server/catalog")).clearCatalogCache();
  catalog.departments = [];
  catalog.languages = [];
  delete process.env.BOOTH_DEPARTMENTS;
  jar.clear();
  apiSeen.length = 0;
  infSeen.length = 0;
  ended.clear();
});

const ctx = <T>(params: T) => ({ params: Promise.resolve(params) });
const post = (url: string, body?: unknown) =>
  new Request(`https://onvizit.test${url}`, { method: "POST", headers: { "content-type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });

async function signInStaff() {
  const { writeStaff } = await import("@/server/cookies");
  await writeStaff({ sub: "staff-1", name: "Ayla", access_token: "staff-jwt" }, 300);
}

async function startPatientSession() {
  await signInStaff();
  const { POST } = await import("@/app/api/v1/booth/sessions/route");
  const res = await POST(post("/api/v1/booth/sessions", { first_name: "A", last_name: "B", protocol_no: "1", language: "tr", booked_department: null }));
  expect(res.status).toBe(201);
}

describe("finding 4: the booth BFF relays the API booth cookie", () => {
  it("keeps the API token sealed and sends it upstream on /sessions/{id}/*", async () => {
    await startPatientSession();
    const { readBooth, BOOTH_COOKIE, API_BOOTH_COOKIE } = await import("@/server/cookies");
    expect(BOOTH_COOKIE).not.toBe(API_BOOTH_COOKIE);
    expect((await readBooth())?.api_token).toBe(API_TOKEN);
    // The STT WebSocket goes from the browser to services/api, which reads its own cookie: the raw token.
    expect(jar.get(API_BOOTH_COOKIE)?.value).toBe(API_TOKEN);
    expect(jar.get(BOOTH_COOKIE)?.value).not.toContain(API_TOKEN);

    const route = await import("@/app/api/v1/sessions/[id]/[...rest]/route");
    const res = await route.GET(new Request(`https://onvizit.test/api/v1/sessions/${SID}/state`), ctx({ id: SID, rest: ["state"] }));
    expect(res.status).toBe(200);
    expect((await res.json()).session_id).toBe(SID);
    const sent = apiSeen.at(-1)!;
    expect(sent.path).toBe(`/api/v1/sessions/${SID}/state`);
    expect(boothCookieOf(sent.headers)).toBe(API_TOKEN);
  });

  it("ends both cookies when the API destroys its cookie (done)", async () => {
    await startPatientSession();
    const { BOOTH_COOKIE, API_BOOTH_COOKIE } = await import("@/server/cookies");
    const route = await import("@/app/api/v1/sessions/[id]/[...rest]/route");
    const res = await route.GET(new Request(`https://onvizit.test/api/v1/sessions/${SID}/done`), ctx({ id: SID, rest: ["done"] }));
    expect(res.status).toBe(200);
    expect(jar.has(BOOTH_COOKIE)).toBe(false);
    expect(jar.has(API_BOOTH_COOKIE)).toBe(false);
  });

  it("forwards the intake recording (raw audio) with the booth cookie", async () => {
    await startPatientSession();
    const route = await import("@/app/api/v1/sessions/[id]/[...rest]/route");
    const req = new Request(`https://onvizit.test/api/v1/sessions/${SID}/recordings/intake`, {
      method: "POST",
      headers: { "content-type": "audio/webm" },
      body: new Uint8Array([1, 2, 3]),
    });
    const res = await route.POST(req, ctx({ id: SID, rest: ["recordings", "intake"] }));
    expect(res.status).toBe(201);
    expect(await res.json()).toEqual({ recording_id: "rec-1" });
    const sent = apiSeen.at(-1)!;
    expect([sent.method, sent.path, boothCookieOf(sent.headers)]).toEqual(["POST", `/api/v1/sessions/${SID}/recordings/intake`, API_TOKEN]);
  });

  it("sends session text to services/api, which checks the AI consent; nothing of it goes to inference", async () => {
    await startPatientSession();
    const tts = await import("@/app/api/v1/tts/route");
    const before = infSeen.length;
    const r = await tts.POST(post("/api/v1/tts", { text_tr: "Göğüs ağrısı dediniz, doğru mu?", language: "tr" }));
    expect(r.status).toBe(200);
    const sent = apiSeen.at(-1)!;
    expect([sent.method, sent.path, boothCookieOf(sent.headers)]).toEqual(["POST", `/api/v1/sessions/${SID}/tts`, API_TOKEN]);
    expect(infSeen.slice(before).some((s) => s.path === "/tts")).toBe(false);
  });

  it("serves the booth's own static texts (intro steps) and /clips from services/inference with the booth BFF's caller token", async () => {
    await startPatientSession();
    const tts = await import("@/app/api/v1/tts/route");
    const { introSpeech } = await import("@/lib/staticSpeech");
    const r = await tts.POST(post("/api/v1/tts", { text_tr: introSpeech("tr", "morning", 1), language: "tr" }));
    expect(r.status).toBe(200);
    const { clip_url } = (await r.json()) as { clip_url: string };
    const t = infSeen.at(-1)!;
    expect([t.method, t.path, t.headers.authorization, t.headers["x-onvizit-actor-role"]]).toEqual(["POST", "/tts", `Bearer ${BFF_INTERNAL}`, "booth_bff"]);

    const file = clip_url.split("/").at(-1)!;
    const clips = await import("@/app/api/v1/clips/[file]/route");
    const c = await clips.GET(new Request(`https://onvizit.test${clip_url}`), ctx({ file }));
    expect(c.status).toBe(200);
    expect(c.headers.get("content-type")).toBe("audio/mpeg");
    expect(c.headers.get("cache-control")).toContain("immutable");
    expect(infSeen.at(-1)!.path).toBe(`/clips/${file}`);
    expect(apiSeen.some((s) => s.path.includes("/clips"))).toBe(false);
  });

  it("warms the GPU with the booth_bff role", async () => {
    const { warmGpu } = await import("@/server/upstream");
    await warmGpu();
    const w = infSeen.at(-1)!;
    expect([w.path, w.headers.authorization, w.headers["x-onvizit-actor-role"]]).toEqual(["/internal/gpu/warm", `Bearer ${BFF_INTERNAL}`, "booth_bff"]);
  });
});

describe("RB-66: a reset ends the session upstream, so nothing earlier can be replayed", () => {
  it("POST /bff/reset ends the API session, clears every cookie, and a replayed sealed cookie is refused", async () => {
    await startPatientSession();
    const { BOOTH_COOKIE, API_BOOTH_COOKIE, STAFF_COOKIE } = await import("@/server/cookies");
    const sealed = jar.get(BOOTH_COOKIE)!.value;
    const { POST } = await import("@/app/bff/reset/route");
    const res = await POST();
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    const reset = apiSeen.find((s) => s.path === "/api/v1/booth/reset");
    expect(reset?.method).toBe("POST");
    expect(boothCookieOf(reset!.headers)).toBe(API_TOKEN);
    for (const name of [BOOTH_COOKIE, API_BOOTH_COOKIE, STAFF_COOKIE]) expect(jar.has(name)).toBe(false);

    const route = await import("@/app/api/v1/sessions/[id]/[...rest]/route");
    const state = () => route.GET(new Request(`https://onvizit.test/api/v1/sessions/${SID}/state`), ctx({ id: SID, rest: ["state"] }));
    // The browser has no cookie any more: the BFF refuses.
    expect((await state()).status).toBe(401);
    // A copy of the old sealed cookie put back: the BFF forwards it, services/api refuses it.
    jar.set(BOOTH_COOKIE, { value: sealed, opts: {} });
    const replayed = await state();
    expect(replayed.status).toBe(401);
    expect((await replayed.json()).error.code).toBe("booth_cookie_invalid");
  });

  it("POST /bff/reset without a session still answers ok and calls nothing upstream", async () => {
    const { POST } = await import("@/app/bff/reset/route");
    expect((await POST()).status).toBe(200);
    expect(apiSeen).toHaveLength(0);
  });
});

describe("finding 5: staff sign-in on a RED takeover records red/acknowledge", () => {
  it("calls POST /sessions/{id}/red/acknowledge with the staff token and booth cookie, then ends the booth session", async () => {
    await startPatientSession();
    const { writeTx, BOOTH_COOKIE, API_BOOTH_COOKIE } = await import("@/server/cookies");
    await writeTx({ verifier: "v", state: "s", nonce: "n", intent: "red_ack" });
    const { GET } = await import("@/app/bff/auth/callback/route");
    const res = await GET(new NextRequest("https://onvizit.test/bff/auth/callback?code=c&state=s"));
    await Promise.all(deferred);
    expect(res.status).toBe(303);
    // RB-66: the booth runs resetBooth on arrival; staff stays signed in for the next patient's T.C.
    expect(res.headers.get("location")).toBe("https://onvizit.test/?ended=1");
    expect(apiSeen.some((s) => s.path === "/api/v1/booth/reset" && boothCookieOf(s.headers) === API_TOKEN)).toBe(true);
    expect(jar.has("__Host-onvizit_staff")).toBe(true);
    const ack = apiSeen.find((s) => s.path.endsWith("/red/acknowledge"));
    expect(ack?.method).toBe("POST");
    expect(ack?.path).toBe(`/api/v1/sessions/${SID}/red/acknowledge`);
    expect(ack?.headers["x-staff-authorization"]).toBe("Bearer staff-jwt");
    expect(boothCookieOf(ack!.headers)).toBe(API_TOKEN);
    expect(jar.has(BOOTH_COOKIE)).toBe(false);
    expect(jar.has(API_BOOTH_COOKIE)).toBe(false);
  });

  it("allows red/acknowledge through the session proxy only with a staff sign-in", async () => {
    await startPatientSession();
    const route = await import("@/app/api/v1/sessions/[id]/[...rest]/route");
    const call = () => route.POST(post(`/api/v1/sessions/${SID}/red/acknowledge`), ctx({ id: SID, rest: ["red", "acknowledge"] }));
    const denied = await call();
    expect(denied.status).toBe(401);
    expect((await denied.json()).error.code).toBe("staff_signin_required");
    await signInStaff();
    const ok = await call();
    expect(ok.status).toBe(200);
    expect(apiSeen.at(-1)!.headers["x-staff-authorization"]).toBe("Bearer staff-jwt");
  });
});

describe("catalog: departments and languages come from services/api", () => {
  const cardio = { code: "kardiyoloji", name_tr: "Kardiyoloji", names: { en: "Cardiology" } };

  it("/bff/context lists the api's departments (localized names kept) and caches them", async () => {
    catalog.departments = [cardio];
    process.env.BOOTH_DEPARTMENTS = JSON.stringify([{ code: "env", name_tr: "Env" }]);
    const { GET } = await import("@/app/bff/context/route");
    const first = await (await GET()).json();
    expect(first.departments).toEqual([cardio]);
    catalog.departments = [];
    const second = await (await GET()).json();
    expect(second.departments).toEqual([cardio]); // cached, the api was asked once
    expect(apiSeen.filter((x) => x.path === "/api/v1/booth/departments")).toHaveLength(1);
    expect(apiSeen[0]!.headers.authorization).toBe("Bearer booth-device-token");
  });

  it("/bff/context carries the lean confirmation flag, on unless ONVIZIT_LEAN_CONFIRM is off", async () => {
    catalog.departments = [cardio];
    const { GET } = await import("@/app/bff/context/route");
    delete process.env.ONVIZIT_LEAN_CONFIRM;
    expect((await (await GET()).json()).features).toMatchObject({ lean_confirm: true });
    process.env.ONVIZIT_LEAN_CONFIRM = "off";
    try {
      expect((await (await GET()).json()).features).toMatchObject({ lean_confirm: false });
    } finally {
      delete process.env.ONVIZIT_LEAN_CONFIRM;
    }
  });

  it("falls back to BOOTH_DEPARTMENTS only when the api call fails", async () => {
    catalog.departments = 503;
    process.env.BOOTH_DEPARTMENTS = JSON.stringify([{ code: "dahiliye", name_tr: "Dahiliye" }]);
    const { GET } = await import("@/app/bff/context/route");
    expect((await (await GET()).json()).departments).toEqual([{ code: "dahiliye", name_tr: "Dahiliye" }]);
  });

  it("GET /api/v1/booth/languages needs staff or a patient session, and answers Turkish only on an older api", async () => {
    const route = await import("@/app/api/v1/booth/languages/route");
    expect((await route.GET()).status).toBe(401);
    await signInStaff();
    catalog.languages = 404;
    expect(await (await route.GET()).json()).toEqual([{ code: "tr", name: "Türkçe", dir: "ltr", reviewed: true }]);
    (await import("@/server/catalog")).clearCatalogCache();
    const list = [
      { code: "tr", name: "Türkçe", dir: "ltr", reviewed: true },
      { code: "ar", name: "العربية", dir: "rtl", reviewed: false },
    ];
    catalog.languages = list;
    expect(await (await route.GET()).json()).toEqual(list);
  });

  it("GET /api/v1/booth/phrases needs a patient session, passes the language, and is 404 on an older api", async () => {
    const route = await import("@/app/api/v1/booth/phrases/route");
    const get = (lang: string) => route.GET(new Request(`https://onvizit.test/api/v1/booth/phrases?lang=${lang}`));
    expect((await get("tr")).status).toBe(401);
    await startPatientSession();
    catalog.phrases = 404;
    expect((await get("tr")).status).toBe(404);
    expect((await get("xx")).status).toBe(404);
    (await import("@/server/catalog")).clearCatalogCache();
    catalog.phrases = { lang: "ar", phrases: { greeting: "مرحبًا" } };
    expect(await (await get("ar")).json()).toEqual({ lang: "ar", phrases: { greeting: "مرحبًا" } });
    expect(apiSeen.at(-1)!.path).toBe("/api/v1/booth/phrases?lang=ar");
    catalog.phrases = 404;
  });
});

describe("interpret: the patient's own words, through the BFF with the booth cookie", () => {
  it("POST /sessions/{id}/answers/{item}/interpret is relayed; other answer sub-paths are not", async () => {
    await startPatientSession();
    const route = await import("@/app/api/v1/sessions/[id]/[...rest]/route");
    const url = `/api/v1/sessions/${SID}/answers/cp_radiation_arm/interpret`;
    const res = await route.POST(post(url, { text: "yok" }), ctx({ id: SID, rest: ["answers", "cp_radiation_arm", "interpret"] }));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ candidates: [{ code: "no", label: "Hayır", quote: "yok" }], needs_confirmation: true });
    expect(boothCookieOf(apiSeen.at(-1)!.headers)).toBe(API_TOKEN);
    const bad = await route.POST(post(`/api/v1/sessions/${SID}/answers/x/delete`, {}), ctx({ id: SID, rest: ["answers", "x", "delete"] }));
    expect(bad.status).toBe(404);
  });
});

describe("corrections and staff calls go through the BFF with the booth cookie", () => {
  it("PUT /sessions/{id}/answers/{item} is relayed; PUT elsewhere is not", async () => {
    await startPatientSession();
    const route = await import("@/app/api/v1/sessions/[id]/[...rest]/route");
    const put = (url: string, body: unknown) =>
      new Request(`https://onvizit.test${url}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    const body = { value: "yes", mode: "typed", client_ts: "2026-12-10T09:00:00Z" };
    const res = await route.PUT(put(`/api/v1/sessions/${SID}/answers/cp_radiation_arm`, body), ctx({ id: SID, rest: ["answers", "cp_radiation_arm"] }));
    expect(res.status).toBe(200);
    expect(apiSeen.at(-1)).toMatchObject({ method: "PUT", path: `/api/v1/sessions/${SID}/answers/cp_radiation_arm` });
    expect(boothCookieOf(apiSeen.at(-1)!.headers)).toBe(API_TOKEN);
    const bad = await route.PUT(put(`/api/v1/sessions/${SID}/consent`, {}), ctx({ id: SID, rest: ["consent"] }));
    expect(bad.status).toBe(404);
    const viaPost = await route.POST(post(`/api/v1/sessions/${SID}/answers/cp_radiation_arm`, body), ctx({ id: SID, rest: ["answers", "cp_radiation_arm"] }));
    expect(viaPost.status).toBe(404);
  });

  it("POST /sessions/{id}/staff-call is relayed with its 202", async () => {
    await startPatientSession();
    const route = await import("@/app/api/v1/sessions/[id]/[...rest]/route");
    const res = await route.POST(post(`/api/v1/sessions/${SID}/staff-call`, { reason: "patient_request" }), ctx({ id: SID, rest: ["staff-call"] }));
    expect(res.status).toBe(202);
    expect(await res.json()).toEqual({ status: "accepted", called_at: "2026-12-10T09:00:00Z" });
    expect(boothCookieOf(apiSeen.at(-1)!.headers)).toBe(API_TOKEN);
  });
});
