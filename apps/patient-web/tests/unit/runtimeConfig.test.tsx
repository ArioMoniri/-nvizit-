import { loadRuntimeConfig, resetRuntimeConfig } from "@onvizit/ui/runtime";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createApi } from "@/lib/api";
import SignInScreen from "@/screens/SignInScreen";
import state from "../fixtures/states/question_1.json";

/** Static build: every API address comes from /runtime-config.json; the default is the page's own origin. */
const HERE = { protocol: "http:", hostname: "booth.test", origin: "http://booth.test:8443" };
const ok = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
const configure = (cfg: unknown) => loadRuntimeConfig((async () => ok(cfg)) as unknown as typeof fetch, HERE);

afterEach(() => resetRuntimeConfig());

describe("booth API client with a runtime config", () => {
  it("calls the configured port on the page's host and sends the booth cookies", async () => {
    await configure({ api_port: 18080 });
    const f = vi.fn(async () => ok(state));
    await createApi(f as unknown as typeof fetch).state("abc");
    expect(f).toHaveBeenCalledWith("http://booth.test:18080/api/v1/sessions/abc/state", expect.objectContaining({ credentials: "include" }));
  });

  it("prefixes BFF paths and clip addresses with a path base", async () => {
    await configure({ api_base: "/booth" });
    const f = vi.fn(async (url: string) => (url.endsWith("/tts") ? ok({ clip_url: "/api/v1/clips/aa.mp3" }) : ok({ ok: true })));
    const api = createApi(f as unknown as typeof fetch);
    await api.reset();
    expect(f).toHaveBeenCalledWith("/booth/bff/reset", expect.objectContaining({ credentials: "same-origin", method: "POST" }));
    expect((await api.tts("Merhaba", "tr")).clip_url).toBe("/booth/api/v1/clips/aa.mp3");
  });

  it("resolves the question's own clip under the base", async () => {
    await configure({ api_port: 18080 });
    const withClip = { ...state, question: { ...state.question, clip_url: "/api/v1/clips/bb.mp3" } };
    const s = await createApi((async () => ok(withClip)) as unknown as typeof fetch).state("abc");
    expect(s.question?.clip_url).toBe("http://booth.test:18080/api/v1/clips/bb.mp3");
  });

  it("opens the speech socket on the API's address", async () => {
    const api = createApi();
    expect(api.sttUrl("s1", "https://booth.test:8443")).toBe("wss://booth.test:8443/api/v1/sessions/s1/stt");
    await configure({ api_port: 18080 });
    expect(api.sttUrl("s1", HERE.origin)).toBe("ws://booth.test:18080/api/v1/sessions/s1/stt");
  });

  it("points the staff sign-in link at the configured base", async () => {
    await configure({ api_base: "/booth" });
    render(<SignInScreen notice={null} />);
    expect(screen.getAllByRole("link").map((a) => a.getAttribute("href"))).toContain("/booth/bff/auth/login");
  });
});
