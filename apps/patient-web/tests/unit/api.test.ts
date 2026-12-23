import { describe, expect, it, vi } from "vitest";
import { ApiError, createApi } from "@/lib/api";
import state from "../fixtures/states/question_1.json";

const ok = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

describe("api client", () => {
  it("validates SessionState with zod", async () => {
    const f = vi.fn(async () => ok(state));
    const api = createApi(f as unknown as typeof fetch);
    const s = await api.state("abc");
    expect(s.screen).toBe("question");
    expect(s.question?.kind).toBe("yes_no");
    expect(f).toHaveBeenCalledWith("/api/v1/sessions/abc/state", expect.objectContaining({ credentials: "same-origin" }));
  });

  it("posts answers as JSON to the session path", async () => {
    const f = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => ok(state));
    const api = createApi(f as unknown as typeof fetch);
    await api.answer("s1", { item_id: "i", value: "no", mode: "typed", client_ts: "2026-12-10T10:00:00Z", skipped: false });
    const [url, init] = f.mock.calls[0] ?? [];
    expect(url).toBe("/api/v1/sessions/s1/answers");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toMatchObject({ item_id: "i", value: "no" });
  });

  it("issue 396: a hearing prompt sends its kind only", async () => {
    const f = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => ok({ counted: true }, 202));
    const api = createApi(f as unknown as typeof fetch);
    await api.hearing("s1", "noisy");
    const [url, init] = f.mock.calls[0] ?? [];
    expect(url).toBe("/api/v1/sessions/s1/hearing");
    expect(JSON.parse(String(init?.body))).toEqual({ kind: "noisy" });
  });

  it("maps the contract error body", async () => {
    const api = createApi((async () => ok({ error: { code: "conflict", message_tr: "Lütfen tekrar deneyin.", retryable: true } }, 409)) as unknown as typeof fetch);
    await expect(api.state("x")).rejects.toMatchObject({ status: 409, code: "conflict", messageTr: "Lütfen tekrar deneyin.", retryable: true });
  });

  it("rejects responses that do not match the contract", async () => {
    const api = createApi((async () => ok({ screen: "nope" })) as unknown as typeof fetch);
    await expect(api.state("x")).rejects.toBeInstanceOf(ApiError);
  });

  it("turns network failure into a retryable error", async () => {
    const api = createApi((async () => {
      throw new TypeError("failed");
    }) as unknown as typeof fetch);
    await expect(api.state("x")).rejects.toMatchObject({ code: "network", retryable: true });
  });

  it("research: sends consent (+ terms/text hash), never a recording_id", async () => {
    const f = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => ok({ withdrawal_code: "ABCD-EFGH-IJKL" }));
    const api = createApi(f as unknown as typeof fetch);
    await api.research("s1", { consent: true, terms_version: "v1", text_sha256: "a".repeat(64) });
    await api.research("s1", { consent: false });
    const [join, decline] = f.mock.calls.map(([, init]) => JSON.parse(String(init?.body)) as Record<string, unknown>);
    expect(join).toEqual({ consent: true, terms_version: "v1", text_sha256: "a".repeat(64) });
    expect(decline).toEqual({ consent: false });
  });

  it("intake recording: raw audio body to /recordings/intake", async () => {
    const f = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => ok({ recording_id: "r1" }, 201));
    const api = createApi(f as unknown as typeof fetch);
    const blob = new Blob([new Uint8Array([1, 2, 3])], { type: "audio/webm;codecs=opus" });
    expect(await api.intakeRecording("s1", blob)).toEqual({ recording_id: "r1" });
    const [url, init] = f.mock.calls[0] ?? [];
    expect(url).toBe("/api/v1/sessions/s1/recordings/intake");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe(blob);
    expect(new Headers(init?.headers).get("content-type")).toBe("audio/webm");
  });
});
