import { afterEach, describe, expect, it, vi } from "vitest";
import { checkLogin, rolesFromAccessToken, usedWebAuthn } from "@/server/claims";
import { continuePage } from "@/server/continuePage";
import { safeReturnTo } from "@/server/returnTo";

const jwt = (payload: object) => `h.${Buffer.from(JSON.stringify(payload)).toString("base64url")}.s`;
const AMR = ["webauthn", "hwk"];
const ACR = ["webauthn"];

describe("claims", () => {
  it("requires WebAuthn in amr or acr", () => {
    expect(usedWebAuthn({ amr: ["pwd", "hwk"] }, AMR, ACR)).toBe(true);
    expect(usedWebAuthn({ amr: "webauthn" }, AMR, ACR)).toBe(true);
    expect(usedWebAuthn({ acr: "webauthn" }, AMR, ACR)).toBe(true);
    expect(usedWebAuthn({ amr: ["pwd", "otp"], acr: "1" }, AMR, ACR)).toBe(false);
    expect(usedWebAuthn({}, AMR, ACR)).toBe(false);
  });
  it("reads only ops roles", () => {
    expect(rolesFromAccessToken(jwt({ realm_access: { roles: ["auditor", "offline_access"] } }))).toEqual(["auditor"]);
    expect(rolesFromAccessToken("garbage")).toEqual([]);
    expect(rolesFromAccessToken("a.!!!.b")).toEqual([]);
  });
  it("refuses logins without WebAuthn or without a role", () => {
    const tok = jwt({ realm_access: { roles: ["platform_operator"] } });
    expect(checkLogin({ amr: ["pwd"] }, tok, AMR, ACR)).toEqual({ ok: false, reason: "webauthn" });
    expect(checkLogin({ amr: ["hwk"] }, jwt({ realm_access: { roles: [] } }), AMR, ACR)).toEqual({ ok: false, reason: "role" });
    expect(checkLogin({ amr: ["hwk"] }, tok, AMR, ACR)).toEqual({ ok: true, roles: ["platform_operator"] });
    expect(checkLogin({}, jwt({ amr: ["webauthn"], realm_access: { roles: ["auditor"] } }), AMR, ACR)).toEqual({ ok: true, roles: ["auditor"] });
  });
});

describe("redirect safety", () => {
  it("only accepts same-origin paths", () => {
    expect(safeReturnTo("/kapasite?aralik=hafta")).toBe("/kapasite?aralik=hafta");
    for (const bad of ["//evil.example", "https://evil.example", "/\\evil", "/bff/auth/login", "", null]) expect(safeReturnTo(bad)).toBe("/");
  });
  it("escapes the continue target", async () => {
    const html = await continuePage('/x?a=1&b="<script>').text();
    expect(html).toContain("/x?a=1&amp;b=&quot;&lt;script&gt;");
    expect(html).not.toContain("<script>");
  });
});

describe("env", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("accepts the names infra/compose sets and strips /ops/v1 from the metrics URL", async () => {
    vi.stubEnv("OPS_METRICS_URL", "");
    vi.stubEnv("METRICS_BASE_URL", "http://metrics:8000/ops/v1");
    vi.stubEnv("OPS_OIDC_ISSUER", "");
    vi.stubEnv("OPS_ISSUER", "http://auth.localhost:8080/realms/ops");
    const { env } = await import("@/server/env");
    expect(env.metricsUrl()).toBe("http://metrics:8000");
    expect(env.issuer()).toBe("http://auth.localhost:8080/realms/ops");
  });

  it("refuses a short session secret", async () => {
    vi.stubEnv("OPS_SESSION_SECRET", "short");
    const { env } = await import("@/server/env");
    expect(() => env.sessionSecret()).toThrow(/32/);
  });
});

describe("BFF query allow-list", () => {
  it("forwards the fixed time-series panel name and nothing like a raw query", async () => {
    const { QUERY_KEYS } = await import("@/server/bff");
    expect(QUERY_KEYS.has("panel")).toBe(true);
    expect(QUERY_KEYS.has("range")).toBe(true);
    for (const k of ["query", "expr", "promql", "match[]"]) expect(QUERY_KEYS.has(k)).toBe(false);
  });
});
