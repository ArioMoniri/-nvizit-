import { afterEach, describe, expect, it, vi } from "vitest";
import { HEARING_KIND, countHearing, resetHearingCount } from "@/stage/hearingCount";

/** Issue 396 (#353): each hearing line she says is counted for the panel's İzleme, by kind only. */
const SID = "0193a1b2-0000-7000-8000-000000000001";
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const calls: { url: string; body: unknown; method: string }[] = [];
function answer(r: () => Response) {
  calls.length = 0;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    calls.push({ url: String(input), method: init?.method ?? "GET", body: typeof init?.body === "string" ? JSON.parse(init.body) : null });
    return r();
  });
}

afterEach(() => {
  vi.restoreAllMocks();
  resetHearingCount();
});

describe("the hearing count: the kind of prompt, nothing else", () => {
  it("each of her four lines posts its kind, and only its kind", async () => {
    answer(() => json({ counted: true }, 202));
    for (const key of ["hearing_far", "hearing_close", "hearing_noisy", "hearing_unclear"] as const) await countHearing(SID, key);
    expect(calls.map((c) => [c.method, new URL(c.url, "http://x").pathname.endsWith(`/sessions/${SID}/hearing`), c.body])).toEqual([
      ["POST", true, { kind: "far" }],
      ["POST", true, { kind: "close" }],
      ["POST", true, { kind: "noisy" }],
      ["POST", true, { kind: "unclear" }],
    ]);
    // The api takes these four kinds; the louder-speech line (owner approval 2026-12-26) is counted as "far".
    expect([...new Set(Object.values(HEARING_KIND))].sort()).toEqual(["close", "far", "noisy", "unclear"]);
  });

  it("the louder-speech line is counted with too far", async () => {
    answer(() => json({ counted: true }, 202));
    await countHearing(SID, "hearing_quiet");
    expect(calls.map((c) => c.body)).toEqual([{ kind: "far" }]);
  });

  it("an api without the count (404) is not asked again; the booth never fails on it", async () => {
    answer(() => json({ error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404));
    await expect(countHearing(SID, "hearing_far")).resolves.toBeUndefined();
    await countHearing(SID, "hearing_close");
    expect(calls).toHaveLength(1);
  });

  it("any other failure is swallowed and the next prompt is still counted", async () => {
    answer(() => json({ error: { code: "internal_error", message_tr: null, retryable: true } }, 500));
    await expect(countHearing(SID, "hearing_noisy")).resolves.toBeUndefined();
    await countHearing(SID, "hearing_noisy");
    expect(calls).toHaveLength(2);
  });
});
