import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import type { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

/**
 * Sim review r11 (M1): an unexpected server error is `retryable: false`, so the error toast does not
 * offer "Tekrar deneyin"; a retryable error keeps the retry. There is no staff-call button (owner decision).
 */

const booth = { ...(ctx as BoothContext), features: { research_enabled: false } };
const sid = booth.session_id ?? "";

async function narrativeState() {
  const s = structuredClone((await import("../fixtures/states/narrative.json")).default) as Record<string, unknown>;
  s.consents = ["health_data_processing"];
  return s;
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function mockApi(state: Record<string, unknown>, failure: { status: number; retryable: boolean }) {
  const posts: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (method === "POST") posts.push(url);
    if (method === "POST" && url.endsWith("/narrative")) {
      return json({ error: { code: "internal_error", message_tr: "Beklenmeyen bir sorun oluştu.", retryable: failure.retryable } }, failure.status);
    }
    if (url.endsWith("/interpret") || url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  return posts;
}

afterEach(() => {
  vi.restoreAllMocks();
});

async function failTurn(failure: { status: number; retryable: boolean }) {
  const posts = mockApi(await narrativeState(), failure);
  const { container } = render(<SessionRunner booth={booth} sessionId={sid} />);
  await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "Başım ağrıyor");
  await userEvent.click(screen.getByRole("button", { name: "Gönder" }));
  await waitFor(() => expect(container.querySelector(".pw-toast")).not.toBeNull());
  return { toast: container.querySelector(".pw-toast") as HTMLElement, posts };
}

describe("an unexpected server error", () => {
  it("not retryable: the toast says what happened and offers no retry (and no staff call)", async () => {
    const { toast } = await failTurn({ status: 500, retryable: false });
    expect(within(toast).getByRole("alert")).toHaveTextContent("Beklenmeyen bir sorun oluştu.");
    expect(within(toast).queryAllByRole("button")).toHaveLength(0);
  });

  it("retryable: the toast keeps the retry", async () => {
    const { toast } = await failTurn({ status: 503, retryable: true });
    expect(within(toast).getByRole("button", { name: tr.common.retry })).toBeInTheDocument();
  });
});
