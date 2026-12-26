import { describe, expect, it, vi } from "vitest";
import { act, configure, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { BoothContext } from "@/lib/schemas";
import { tr } from "@/i18n/tr";
import { sha256Hex } from "@/lib/consentText";
import ctx from "../fixtures/context_session.json";

/**
 * The research consent text read aloud with the letter-level read-along, and the reading data it makes:
 * held in the page, sent with the withdrawal code only once the patient joins, dropped when they decline.
 */
import { legalFor } from "@/i18n/legal";
const { SessionRunner } = await import("@/booth/BoothApp");
// The highlight follows a frame loop: give it time on a busy test machine.
configure({ asyncUtilTimeout: 4000 });
const booth = { ...(ctx as BoothContext), features: { research_enabled: true } };
const sid = booth.session_id ?? "";
const SHA = "cd".repeat(32);
// The research texts are the deployment's legal texts (#322).
const RESEARCH = legalFor(tr, booth.deployment ?? "cloud").research;
const details = RESEARCH.details.join(" ");

class FakeClip {
  static last: FakeClip | null = null;
  duration = 12;
  currentTime = 0;
  paused = true;
  ended = false;
  playbackRate = 1;
  onended: (() => void) | null = null;
  onpause: (() => void) | null = null;
  constructor(public src: string) {
    FakeClip.last = this;
  }
  addEventListener() {}
  play = vi.fn(async () => {
    this.paused = false;
  });
  pause = vi.fn(() => {
    this.paused = true;
  });
}

/** A provider timing of the consent text: 40 ms a letter from 100 ms. */
const providerTiming = () => ({
  format: "onvizit.char-alignment",
  version: 1,
  source: "provider",
  model: "eleven_v4",
  text: details,
  starts_ms: Array.from(details, (_, i) => 100 + 40 * i),
  ends_ms: Array.from(details, (_, i) => 140 + 40 * i),
  duration_ms: 140 + 40 * (details.length - 1),
});

async function researchState() {
  const done = (await import("../fixtures/states/done.json")).default as Record<string, unknown>;
  return { ...done, screen: "research" };
}

async function mount(code: string | null) {
  vi.stubGlobal("Audio", FakeClip);
  const calls: { url: string; body: unknown }[] = [];
  const state = await researchState();
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const raw = init?.body;
    calls.push({ url, body: typeof raw === "string" ? JSON.parse(raw) : (raw ?? null) });
    const body = url.endsWith("/tts")
      ? { clip_url: `/api/v1/clips/${SHA}.mp3?v=1` }
      : url.endsWith(".align.json")
        ? providerTiming()
        : url.endsWith("/research")
          ? { withdrawal_code: code }
          : url.endsWith("/research/readalong")
            ? { stored: 1 }
            : state;
    return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
  });
  render(<SessionRunner booth={booth} sessionId={sid} />);
  await screen.findByRole("heading", { level: 1, name: tr.research.title });
  return calls;
}

describe("research consent: read aloud letter by letter, and its reading kept only with the consent", () => {
  it("lights the provider's letters on the signed text, unchanged, one statement a line", async () => {
    await mount("ABCD-EFGH-JKLM");
    const text = document.querySelector(".pw-readalong-lines")!;
    expect(text).toHaveTextContent(details);
    await userEvent.click(screen.getByRole("button", { name: tr.readback.listen }));
    await waitFor(() => expect(FakeClip.last?.play).toHaveBeenCalled());
    const clip = FakeClip.last!;
    await waitFor(() => expect(document.querySelector(".pw-listen")).toHaveAttribute("data-readalong-source", "provider"));
    // 2.1 s in: letter (2100 - 100) / 40 = 50 is being said
    act(() => {
      clip.currentTime = 2.1;
    });
    await waitFor(() => expect(document.querySelector(".pw-ra-letters")?.textContent?.[0]).toBe(details[50]));
    expect(document.querySelector('[aria-current="true"]')).toHaveTextContent(RESEARCH.details[0]!);
  });

  it("joining sends the consent text's reading with the code: its id, its hash, the timing source", async () => {
    const calls = await mount("ABCD-EFGH-JKLM");
    await userEvent.click(screen.getByRole("button", { name: tr.readback.listen }));
    await waitFor(() => expect(FakeClip.last?.play).toHaveBeenCalled());
    await waitFor(() => expect(document.querySelector(".pw-listen")).toHaveAttribute("data-readalong-source", "provider"));
    expect(calls.some((c) => c.url.endsWith("/research/readalong"))).toBe(false); // nothing before the answer
    await userEvent.click(screen.getByRole("checkbox", { name: RESEARCH.consent }));
    await userEvent.click(screen.getByRole("button", { name: tr.research.join }));
    expect(await screen.findByText("ABCD-EFGH-JKLM")).toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/research/readalong"))).toBe(true));
    const sent = calls.find((c) => c.url.endsWith("/research/readalong"))!.body as { withdrawal_code: string; readings: Record<string, unknown>[] };
    expect(sent.withdrawal_code).toBe("ABCD-EFGH-JKLM");
    expect(sent.readings).toHaveLength(1);
    expect(sent.readings[0]).toMatchObject({ screen: "consent", wording_id: "consent:research", alignment_source: "provider", text_sha256: await sha256Hex(details) });
    vi.unstubAllGlobals();
  });

  it("declining sends no reading at all", async () => {
    const calls = await mount(null);
    await userEvent.click(screen.getByRole("button", { name: tr.readback.listen }));
    await waitFor(() => expect(FakeClip.last?.play).toHaveBeenCalled());
    await userEvent.click(screen.getByRole("button", { name: tr.research.decline }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/research"))).toBe(true));
    await new Promise((r) => setTimeout(r, 50));
    expect(calls.some((c) => c.url.endsWith("/research/readalong"))).toBe(false);
    vi.unstubAllGlobals();
  });
});
