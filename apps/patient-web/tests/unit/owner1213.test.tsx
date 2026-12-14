import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { ApiError } from "@/lib/api";
import type { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const rangeError = (min: string, max: string) =>
  json({ error: { code: "value_out_of_range", message_tr: "Gönderilen bilgiler geçersiz.", retryable: false, min, max } }, 422);

afterEach(() => vi.restoreAllMocks());

/** Owner report 2026-12 ("if they wrote sth wrong like age 567 ask again"). */
describe("a number the server refuses as out of range is asked again", () => {
  it("keeps the bounds of a value_out_of_range error", async () => {
    const { api } = await import("@/lib/api");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(rangeError("0", "120"));
    const e = await api.answer(sid, { item_id: "age_years", value: 567, mode: "typed", client_ts: "x", skipped: false }).catch((x: unknown) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect((e as ApiError).code).toBe("value_out_of_range");
    expect((e as ApiError).bounds).toEqual({ min: 0, max: 120 });
  });

  it("shows the signed numberRange message, records nothing and takes the next answer", async () => {
    const q2 = await stateFixture("question_2");
    // The client does not know the bounds (an older state): only the server's check refuses the number.
    (q2.question as Record<string, unknown>).min = null;
    (q2.question as Record<string, unknown>).max = null;
    const posted: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
      if (url.endsWith("/answers") && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as { value: number };
        posted.push(body.value);
        return body.value > 1000 ? rangeError("0", "1000") : json(q2);
      }
      return json(q2);
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/aspirin/, { selector: ".pw-bubble__text" });
    const box = () => screen.getByRole("textbox", { name: "Mesajınız" });
    await userEvent.type(box(), "5670{Enter}");
    await screen.findByText(/0 miligram ile 1000 miligram arasında bir sayı/, { selector: ".pw-bubble__text" });
    expect(screen.queryByRole("alert")).toBeNull(); // no generic error banner
    await userEvent.type(box(), "500{Enter}");
    await vi.waitFor(() => expect(posted).toEqual([5670, 500]));
  });

  it("the RED core's age: refused out of range, asked again with the signed message", async () => {
    const core = await stateFixture("red_core");
    core.question = { ...(core.question as Record<string, unknown>), item_id: "age_years", kind: "number", text_tr: "Kaç yaşındasınız?", label_tr: "Yaş", unit: { code: "yil", text_tr: "yaş" }, allow_unknown: false, min: null, max: null };
    const posted: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
      if (url.endsWith("/answers") && init?.method === "POST") {
        posted.push((JSON.parse(String(init.body)) as { value: number }).value);
        return rangeError("0", "120");
      }
      return json(core);
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/Kaç yaşındasınız/, { selector: ".pw-bubble__text" });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "567{Enter}");
    await screen.findByText(/0 yaş ile 120 yaş arasında bir sayı/, { selector: ".pw-bubble__text" });
    expect(posted).toEqual([567]);
  });
});
