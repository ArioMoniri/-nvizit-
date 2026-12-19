import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  RUNTIME_CONFIG_PATH,
  RuntimeConfigGate,
  apiUrl,
  credentialsMode,
  loadRuntimeConfig,
  parseRuntimeConfig,
  resetRuntimeConfig,
  wsUrl,
} from "../src/runtime";

const HERE = { protocol: "http:", hostname: "booth.test", origin: "http://booth.test:8443" };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => resetRuntimeConfig());

describe("parseRuntimeConfig", () => {
  it("defaults to the page's own origin", () => {
    expect(parseRuntimeConfig({}, HERE)).toEqual({ apiBase: "", crossOrigin: false });
    expect(parseRuntimeConfig({ api_base: "", api_port: null }, HERE)).toEqual({ apiBase: "", crossOrigin: false });
  });

  it("accepts a path prefix and trims the trailing slash", () => {
    expect(parseRuntimeConfig({ api_base: "/booth/" }, HERE)).toEqual({ apiBase: "/booth", crossOrigin: false });
  });

  it("builds the base from the page host when only a port is given", () => {
    expect(parseRuntimeConfig({ api_port: 18080 }, HERE)).toEqual({ apiBase: "http://booth.test:18080", crossOrigin: true });
    expect(parseRuntimeConfig({ api_port: 18080 }, { protocol: "https:", hostname: "[::1]", origin: "https://[::1]:9000" }).apiBase).toBe("https://[::1]:18080");
  });

  it("accepts an absolute http(s) base and knows whether it is another origin", () => {
    expect(parseRuntimeConfig({ api_base: "http://booth.test:8443/" }, HERE)).toEqual({ apiBase: "http://booth.test:8443", crossOrigin: false });
    expect(parseRuntimeConfig({ api_base: "https://api.booth.test/x" }, HERE)).toEqual({ apiBase: "https://api.booth.test/x", crossOrigin: true });
  });

  it.each([
    [{ api_base: "javascript:alert(1)" }],
    [{ api_base: "//evil.test" }],
    [{ api_base: "ftp://booth.test" }],
    [{ api_base: "http://user:pw@booth.test" }],
    [{ api_base: "http://booth.test/?q=1" }],
    [{ api_base: "relative/path" }],
    [{ api_base: 7 }],
    [{ api_port: 0 }],
    [{ api_port: 70000 }],
    [{ api_port: "8080" }],
    [{ api_port: 80.5 }],
    ["not an object"],
    [null],
  ])("falls back to same-origin for %j", (raw) => {
    expect(parseRuntimeConfig(raw, HERE)).toEqual({ apiBase: "", crossOrigin: false });
  });
});

describe("loadRuntimeConfig", () => {
  it("fetches the JSON file once, without caching, and applies it", async () => {
    const f = vi.fn(async () => json({ api_port: 18080 }));
    await loadRuntimeConfig(f, HERE);
    await loadRuntimeConfig(f, HERE);
    expect(f).toHaveBeenCalledTimes(1);
    expect(f).toHaveBeenCalledWith(RUNTIME_CONFIG_PATH, expect.objectContaining({ cache: "no-store" }));
    expect(RUNTIME_CONFIG_PATH).toBe("/runtime-config.json");
    expect(apiUrl("/api/v1/tts")).toBe("http://booth.test:18080/api/v1/tts");
    expect(credentialsMode()).toBe("include");
    expect(wsUrl("/api/v1/sessions/a/stt", HERE.origin)).toBe("ws://booth.test:18080/api/v1/sessions/a/stt");
  });

  it.each([
    ["a missing file", async () => json({}, 404)],
    ["a network failure", async () => Promise.reject(new TypeError("down"))],
    ["a body that is not JSON", async () => new Response("<html>", { status: 200 })],
  ])("keeps same-origin defaults on %s", async (_name, f) => {
    const cfg = await loadRuntimeConfig(f as typeof fetch, HERE);
    expect(cfg).toEqual({ apiBase: "", crossOrigin: false });
    expect(apiUrl("/bff/context")).toBe("/bff/context");
    expect(credentialsMode()).toBe("same-origin");
    expect(wsUrl("/api/v1/sessions/a/stt", "https://booth.test:8443")).toBe("wss://booth.test:8443/api/v1/sessions/a/stt");
  });
});

describe("apiUrl", () => {
  it("is the identity before any config is loaded (server mode)", () => {
    expect(apiUrl("/api/v1/clips/a.mp3")).toBe("/api/v1/clips/a.mp3");
  });

  it("prefixes rooted paths only", async () => {
    await loadRuntimeConfig(async () => json({ api_base: "/booth" }), HERE);
    expect(apiUrl("/api/v1/clips/a.mp3")).toBe("/booth/api/v1/clips/a.mp3");
    expect(apiUrl("https://elsewhere.test/a.mp3")).toBe("https://elsewhere.test/a.mp3");
    expect(apiUrl("blob:abc")).toBe("blob:abc");
    expect(apiUrl("//elsewhere.test/a")).toBe("//elsewhere.test/a");
    expect(credentialsMode()).toBe("same-origin");
  });
});

describe("RuntimeConfigGate", () => {
  it("renders its children only after the config is loaded", async () => {
    let release: (r: Response) => void = () => undefined;
    const f = vi.fn(() => new Promise<Response>((r) => (release = r)));
    render(
      <RuntimeConfigGate fetcher={f}>
        <p>hazır</p>
      </RuntimeConfigGate>,
    );
    expect(screen.queryByText("hazır")).toBeNull();
    release(json({ api_base: "/x" }));
    await waitFor(() => expect(screen.getByText("hazır")).toBeTruthy());
    expect(apiUrl("/a")).toBe("/x/a");
  });
});
