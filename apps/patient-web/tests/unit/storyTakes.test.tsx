import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner, podContext } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { writeConsents } from "@/lib/consents";
import { Presentation } from "@/lib/presentation";
import { dropTakes, heldSentences, holdTake, sendTakes } from "@/lib/storyTakes";
import { WAV_RATE, wavBlob, wavFile } from "@/lib/wav";

/** RB-37: the pod's research read-aloud of the patient's story (16 kHz mono WAV, held until the research answer). */
const SID = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d";
const A = "a".repeat(64);
const p = tr.research.passage;

describe("16 kHz mono WAV", () => {
  it("writes a PCM header around the samples", () => {
    const out = new DataView(wavFile(new Int16Array([0, 1000, -1000]).buffer));
    const text = (at: number) => String.fromCharCode(...Array.from({ length: 4 }, (_, i) => out.getUint8(at + i)));
    expect([text(0), text(8), text(12), text(36)]).toEqual(["RIFF", "WAVE", "fmt ", "data"]);
    expect([out.getUint16(20, true), out.getUint16(22, true), out.getUint32(24, true), out.getUint16(34, true)]).toEqual([1, 1, WAV_RATE, 16]);
    expect([out.getUint32(40, true), out.byteLength]).toEqual([6, 50]);
    expect(out.getInt16(46, true)).toBe(1000);
  });

  it("brings a take at the microphone's rate down to 16 kHz", async () => {
    const blob = wavBlob(new Float32Array(48000).fill(0.5), 48000);
    expect(blob.type).toBe("audio/wav");
    const v = new DataView(await blob.arrayBuffer());
    expect(v.getUint32(40, true)).toBe(16000 * 2); // one second of 16-bit samples
    expect(v.getInt16(44, true)).toBe(Math.floor(0.5 * 0x7fff));
  });
});

describe("the held takes", () => {
  afterEach(() => dropTakes(SID));

  it("keep one take a sentence for one story, and are sent once, in order", async () => {
    holdTake(SID, A, 2, new Blob(["b"]));
    holdTake(SID, A, 1, new Blob(["a"]));
    holdTake(SID, A, 1, new Blob(["a2"]));
    expect(heldSentences(SID, A)).toEqual([1, 2]);
    const sent: number[] = [];
    const ok = await sendTakes(SID, async (sha, take) => {
      expect(sha).toBe(A);
      sent.push(take.n);
      if (take.n === 2) throw new Error("offline");
    });
    expect([sent, ok]).toEqual([[1, 2], 1]);
    expect(heldSentences(SID, A)).toEqual([]);
    expect(await sendTakes(SID, async () => undefined)).toBe(0);
  });

  it("a new story drops the takes of the old one", () => {
    holdTake(SID, A, 1, new Blob(["a"]));
    holdTake(SID, "b".repeat(64), 2, new Blob(["b"]));
    expect(heldSentences(SID, A)).toEqual([]);
    expect(heldSentences(SID, "b".repeat(64))).toEqual([2]);
  });
});

describe("the story screen", () => {
  const STORY = { session_id: SID, language: "tr", story_sha256: A, text: "x", decision: null, can_decide: true, sentences: [{ n: 1, text: "Üç gündür başım ağrıyor.", fact_ids: ["onset"] }] };
  const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });

  async function show(research: boolean, ticked: boolean) {
    const st = { ...(await import("../fixtures/states/question_1.json")).default, screen: "story", question: null };
    writeConsents(ticked ? ["health_data_processing", "research"] : ["health_data_processing"]);
    const raw = { ui: { mode: "stage" }, host: { intro_lines: [] }, mascot: { enabled: false, clips_enabled: false }, research: { enabled: research } };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/booth/presentation")) return json(raw);
      if (url.includes("/story")) return json(STORY);
      return json(st);
    });
    const pres = Presentation.parse(raw);
    render(<SessionRunner booth={podContext(pres, SID)} sessionId={SID} />);
    expect(await screen.findByText(STORY.sentences[0]!.text, {}, { timeout: 6000 })).toBeInTheDocument();
  }

  it("offers the read-aloud only with research on and the research line ticked", async () => {
    await show(true, true);
    expect(await screen.findByTestId("read-aloud")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: p.start })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: p.skip }));
    expect(screen.queryByTestId("read-aloud")).toBeNull();
  }, 20_000);

  it.each([
    [false, true],
    [true, false],
  ])("research %s, ticked %s: no recorder", async (research, ticked) => {
    await show(research, ticked);
    await waitFor(() => expect(screen.queryByTestId("read-aloud")).toBeNull());
  }, 20_000);
});

describe("the research answer", () => {
  afterEach(() => dropTakes(SID));
  const booth = { staff: null, session_id: SID, features: { research_enabled: true }, terms_version: "kvkk-2026-01", departments: [] };

  async function answer(join: boolean) {
    const done = (await import("../fixtures/states/done.json")).default as Record<string, unknown>;
    const calls: { url: string; body: unknown }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const raw = init?.body;
      calls.push({ url, body: typeof raw === "string" ? JSON.parse(raw) : (raw ?? null) });
      if (url.endsWith("/research")) return new Response(JSON.stringify({ withdrawal_code: join ? "ABCD-EFGH-JKLM" : null }), { status: 200, headers: { "content-type": "application/json" } });
      if (url.endsWith("/research/story-chunks")) return new Response(JSON.stringify({ accepted: true }), { status: 202, headers: { "content-type": "application/json" } });
      return new Response(JSON.stringify({ ...done, screen: "research" }), { status: 200, headers: { "content-type": "application/json" } });
    });
    holdTake(SID, A, 1, new Blob(["take"], { type: "audio/wav" }));
    render(<SessionRunner booth={booth} sessionId={SID} />);
    if (join) {
      await userEvent.click(await screen.findByRole("checkbox", { name: tr.research.consent }));
      await userEvent.click(screen.getByRole("button", { name: tr.research.join }));
      expect(await screen.findByText("ABCD-EFGH-JKLM")).toBeInTheDocument();
    } else {
      await userEvent.click(await screen.findByRole("button", { name: tr.research.decline }));
      await waitFor(() => expect(calls.some((c) => c.url.endsWith("/research"))).toBe(true));
    }
    return calls.filter((c) => c.url.endsWith("/research/story-chunks")).map((c) => c.body as FormData);
  }

  it("joining sends the held takes with the code, then nothing is held", async () => {
    const [form, ...rest] = await answer(true);
    expect(rest).toEqual([]);
    expect([form!.get("withdrawal_code"), form!.get("story_sha256"), form!.get("n")]).toEqual(["ABCD-EFGH-JKLM", A, "1"]);
    expect((form!.get("audio") as File).name).toBe("001.wav");
    expect(heldSentences(SID, A)).toEqual([]);
  }, 20_000);

  it("declining sends nothing and drops the takes", async () => {
    expect(await answer(false)).toEqual([]);
    expect(heldSentences(SID, A)).toEqual([]);
  }, 20_000);
});
