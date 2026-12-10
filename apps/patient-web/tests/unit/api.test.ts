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
});
