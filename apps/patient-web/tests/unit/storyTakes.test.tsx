import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner, podContext } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { writeConsents } from "@/lib/consents";
import { Presentation } from "@/lib/presentation";
import { dropTakes, heldSentences, holdTake, sendTakes } from "@/lib/storyTakes";
import { WAV_RATE, wavBlob, wavFile } from "@/lib/wav";
import { BUDGET_MS, END_MAX_MS, END_MIN_MS, NO_WORD_TIMINGS, PLANE_PATHS, TIMELINES, phaseAt, sceneMs, sceneVars, wordsOf, wordsRead } from "@/stage/scene";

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
    let decided = false;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/booth/presentation")) return json(raw);
      if (url.endsWith("/story/decision")) {
        decided = true;
        return json({ ...st, screen: research && ticked ? "research" : "done" });
      }
      if (url.includes("/story")) return json(STORY);
      return json(decided ? { ...st, screen: research && ticked ? "research" : "done" } : st);
    });
    const pres = Presentation.parse(raw);
    render(<SessionRunner booth={podContext(pres, SID)} sessionId={SID} />);
    expect(await screen.findByText(STORY.sentences[0]!.text, {}, { timeout: 6000 })).toBeInTheDocument();
  }

  it("RB-61: with research on and the line ticked, the read-aloud is at the table after the approval, then the research screen", async () => {
    await show(true, true);
    expect(screen.queryByTestId("read-aloud")).toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: tr.stage.story.approve }));
    expect(await screen.findByTestId("read-aloud", {}, { timeout: 6000 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: p.start })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: p.skip }));
    expect(await screen.findByRole("button", { name: tr.research.decline }, { timeout: 6000 })).toBeInTheDocument();
    expect(screen.queryByTestId("read-aloud")).toBeNull();
  }, 30_000);

  it.each([
    [false, true],
    [true, false],
  ])("research %s, ticked %s: no recorder, before or after the approval", async (research, ticked) => {
    await show(research, ticked);
    expect(screen.queryByTestId("read-aloud")).toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: tr.stage.story.approve }));
    await waitFor(() => expect(screen.queryByText(STORY.sentences[0]!.text)).toBeNull(), { timeout: 6000 });
    expect(screen.queryByTestId("read-aloud")).toBeNull();
  }, 30_000);

});

describe("scene timelines (RB-61, RB-62)", () => {
  it("the printing with the drift stays within the owner's budget of about 6 s", () => {
    expect(sceneMs("print") + sceneMs("drift")).toBeLessThanOrEqual(BUDGET_MS);
  });

  it("the end of the visit (sign, fold, fly) is unhurried: about 4 to 6 s, each stage as the brief says", () => {
    const end = sceneMs("stamp") + sceneMs("plane");
    expect(end).toBeGreaterThanOrEqual(END_MIN_MS);
    expect(end).toBeLessThanOrEqual(END_MAX_MS);
    const at = (sc: "stamp" | "plane", p: string) => TIMELINES[sc].find((x) => x.phase === p)?.ms ?? 0;
    expect(at("stamp", "sign") + at("stamp", "seal")).toBeGreaterThanOrEqual(1300);
    expect(at("plane", "fold")).toBeGreaterThanOrEqual(1000);
    expect(at("plane", "fold")).toBeLessThanOrEqual(1500);
    expect(at("plane", "fly")).toBeGreaterThanOrEqual(1500);
    expect(at("plane", "fly")).toBeLessThanOrEqual(2000);
    expect(at("plane", "hold")).toBeGreaterThan(0);
    expect(at("stamp", "rest")).toBeGreaterThan(0);
  });

  it("v1.0.1 receipt out of the pill: the reference's phases within 10%, the cutter before the lift, within the budget with the drift", () => {
    expect(TIMELINES.feed.map((x) => x.phase)).toEqual(["gather", "print", "cut", "settle"]);
    expect(TIMELINES.feed.find((x) => x.phase === "print")?.waits).toBe(true);
    // measured on the owner's reference (notes: c-paper-ref-timing.md), release to rest
    const ref = { print: 2530, cut: 600, settle: 400 };
    for (const [phase, ms] of Object.entries(ref)) {
      const ours = TIMELINES.feed.find((x) => x.phase === phase)!.ms;
      expect(Math.abs(ours - ms) / ms).toBeLessThanOrEqual(0.1);
    }
    expect(sceneMs("feed") + sceneMs("drift")).toBeLessThanOrEqual(BUDGET_MS);
  });

  it("says the phase at a time, and done at the end", () => {
    expect(phaseAt("print", 0).phase).toBe("gather");
    expect(phaseAt("print", 500).phase).toBe("walk");
    expect(phaseAt("plane", sceneMs("plane")).phase).toBe("done");
    expect(sceneVars("plane")).toEqual({ "--sc-fold": "1200ms", "--sc-hold": "200ms", "--sc-fly": "1600ms" });
  });

  it("the plane's outlines morph point for point", () => {
    const n = (d: string) => d.match(/[ML]/g)?.length;
    expect(new Set(Object.values(PLANE_PATHS).map(n))).toEqual(new Set([7]));
  });

  it("word timings: one past the furthest word heard, never past the sentence, bad events ignored", () => {
    expect(wordsRead([], 4)).toBe(0);
    expect(
      wordsRead(
        [
          { word_index: 0, start_ms: 0, end_ms: 200 },
          { word_index: 2, start_ms: 400, end_ms: 600 },
          { word_index: -1, start_ms: 0, end_ms: 1 },
          { word_index: 1, start_ms: 300, end_ms: 100 },
        ],
        4,
      ),
    ).toBe(3);
    expect(wordsRead([{ word_index: 9, start_ms: 0, end_ms: 1 }], 4)).toBe(4);
    expect(wordsOf(" Üç  gündür başım ağrıyor. ")).toEqual(["Üç", "gündür", "başım", "ağrıyor."]);
    expect(NO_WORD_TIMINGS.subscribe({ sessionId: SID, n: 1 }, () => undefined)).toBeTypeOf("function");
  });
});

describe("the research answer", () => {
  afterEach(() => dropTakes(SID));
  const booth = { staff: null, session_id: SID, features: { research_enabled: true }, terms_version: "kvkk-2026-01", departments: [], deployment: "onprem" as const };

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
      await userEvent.click(await screen.findByRole("checkbox", { name: tr.legal.onprem.research.consent }));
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
