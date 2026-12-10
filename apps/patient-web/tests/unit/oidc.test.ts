import { afterEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));

// Keycloak reached on its internal address still advertises its public issuer (KC_HOSTNAME).
const INTERNAL = "http://keycloak:8080/realms/booth";
const PUBLIC = "https://auth.example.test/realms/booth";

describe("booth device token", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("works when the internal discovery reports the public issuer", async () => {
    vi.stubEnv("BOOTH_ISSUER", INTERNAL);
    vi.stubEnv("BOOTH_CLIENT_ID", "booth-device");
    vi.stubEnv("BOOTH_CLIENT_SECRET", "test-secret");
    const seen: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = input instanceof Request ? input.url : String(input);
        seen.push(url);
        if (url.endsWith("/.well-known/openid-configuration"))
          return Response.json({ issuer: PUBLIC, token_endpoint: `${INTERNAL}/protocol/openid-connect/token` });
        return Response.json({ access_token: "tok", token_type: "Bearer", expires_in: 300 });
      }),
    );
    const { boothAccessToken } = await import("../../src/server/oidc");
    await expect(boothAccessToken()).resolves.toBe("tok");
    expect(seen).toEqual([
      `${INTERNAL}/.well-known/openid-configuration`,
      `${INTERNAL}/protocol/openid-connect/token`,
    ]);
  });
});
