import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { SessionRunner, podContext } from "@/booth/BoothApp";
import { ar } from "@/i18n/ar";
import { en } from "@/i18n/en";
import { ru } from "@/i18n/ru";
import { tr } from "@/i18n/tr";
import { DEFAULT_PRESENTATION, Presentation } from "@/lib/presentation";
import { SttSound, type BoothContext } from "@/lib/schemas";
import { resetVoiceUnlockForTests } from "@/lib/voiceUnlock";
import { resetHearingCount } from "@/stage/hearingCount";
import { BLESS_GAP_MS, mayBless } from "@/stage/sneeze";
import ctx from "../fixtures/context_session.json";

/**
 * «Çok yaşayın!» (owner feature, v1.0.1): the relay tells the booth the patient sneezed (the sneeze itself is
 * the speech service heard no words in it: services/inference voice/sneeze.py). She says it once per burst, never over her own voice,
 * never as an answer: nothing is posted, the question stays open.
 */
const mic = { sneeze: () => undefined as void, opts: null as Record<string, unknown> | null };
vi.mock("@/hooks/useStt", async (importOriginal) => {
  const React = await import("react");
  const real = await importOriginal<typeof import("@/hooks/useStt")>();
  return {
    ...real,
    useStt: (_sid: string, opts: Record<string, unknown>) => {
      const [status, setStatus] = React.useState<"idle" | "listening">("idle");
      const [sneezeAt, setSneezeAt] = React.useState(0);
      mic.sneeze = () => setSneezeAt(performance.now());
      mic.opts = opts;
      return {
        status,
        text: "",
        finalText: "",
        partial: "",
        level: 0,
        voice: { speech: false, db: -50, noiseDb: -65, heard: null, heardAt: 0, nods: 0, sustained: false },
        hearing: null,
        sneezeAt,
        start: async () => setStatus("listening"),
        stop: () => {
          setStatus("idle");
          return { text: "", sttRunId: "run-1", audio: Promise.resolve(null) };
        },
        reset: () => undefined,
        sttRunId: { current: "run-1" },
        words: { current: [] },
        analyser: { current: null },
      };
    },
  };
});

const SID = (ctx as BoothContext).session_id ?? "";
const BLESS = tr.chat.phrases.bless_sneeze;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

let lineMs = 300;
/** Each play of a line (a repeated line may come from the clip cache, with no new speech request). */
let plays = 0;
async function open(voice: Record<string, unknown> = {}) {
  const stage = { ui: { mode: "stage" }, host: { intro_lines: [] }, mascot: { enabled: false, clips_enabled: false }, voice: { confirm_heard: true, ...voice } };
  window.sessionStorage.setItem(`onvizit.stage.intro.${SID}`, "1");
  const base = { ...(await stateFixture("question_1")), consents: ["health_data_processing", "voice_recording"], mode: "voice" };
  const tts: string[] = [];
  const posts: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    if (url.includes("/booth/presentation")) return json(stage);
    if (url.endsWith("/tts")) {
      tts.push(body?.text_tr ?? "");
      return json({ clip_url: "/api/v1/clips/line.wav", speaker: "viva" });
    }
    if (url.includes("/booth/phrases")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    if ((init?.method ?? "GET") === "POST") posts.push(url);
    return json(base);
  });
  render(<SessionRunner booth={podContext(Presentation.parse(stage), SID)} sessionId={SID} />);
  await waitFor(() => expect(document.querySelector(".stg")).not.toBeNull(), { timeout: 9000 });
  return { tts, posts, said: () => tts.filter((t) => t === BLESS).length };
}

async function settle(ms = 4000) {
  for (let t = 0; t < ms; t += 250) await act(() => vi.advanceTimersByTimeAsync(250));
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "performance", "Date", "requestAnimationFrame", "cancelAnimationFrame"] });
  resetVoiceUnlockForTests();
  resetHearingCount();
  lineMs = 300;
  plays = 0;
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
    plays += 1;
    queueMicrotask(() => this.dispatchEvent(new Event("playing")));
    window.setTimeout(() => this.dispatchEvent(new Event("ended")), lineMs);
    return Promise.resolve();
  });
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
  window.sessionStorage.clear();
});

describe("mayBless", () => {
  const ok = { enabled: true, text: "Çok yaşayın!", speaking: false, now: 50_000, lastAt: -Infinity };
  it("says it when on, with text, while she is quiet", () => expect(mayBless(ok)).toBe(true));
  it("never while she speaks, when off, or with no signed text", () => {
    expect(mayBless({ ...ok, speaking: true })).toBe(false);
    expect(mayBless({ ...ok, enabled: false })).toBe(false);
    expect(mayBless({ ...ok, text: " " })).toBe(false);
  });
  it("once per burst: not again within 10 s", () => {
    expect(BLESS_GAP_MS).toBe(10_000);
    expect(mayBless({ ...ok, lastAt: ok.now - 9_999 })).toBe(false);
    expect(mayBless({ ...ok, lastAt: ok.now - 10_000 })).toBe(true);
  });
});

describe("the line and the setting", () => {
  it("Turkish as approved; English, Arabic and Russian empty until the owner signs them; on at install", () => {
    expect(tr.chat.phrases.bless_sneeze).toBe("Çok yaşayın!");
    expect([en, ar, ru].map((d) => d.chat.phrases.bless_sneeze)).toEqual(["", "", ""]);
    expect(DEFAULT_PRESENTATION.voice.bless_sneeze).toBe(true);
    expect(Presentation.parse({}).voice.bless_sneeze).toBe(true);
  });
  it("the relay's event", () => {
    expect(SttSound.safeParse({ type: "sound", kind: "sneeze", stt_run_id: "r" }).success).toBe(true);
    expect(SttSound.safeParse({ type: "sound", kind: "cough", stt_run_id: "r" }).success).toBe(false);
  });
});

describe("«Çok yaşayın!» on the stage", () => {
  it("a sneeze: said once over the open question, nothing posted; a second within 10 s is let pass, one later is blessed", async () => {
    const { said, posts } = await open();
    expect(mic.opts?.sounds).toBe(true);
    await settle(12_000);
    const before = posts.length;
    const start = plays;
    act(() => mic.sneeze());
    await settle(2000);
    expect(said()).toBe(1);
    expect(plays - start).toBe(1);
    expect(document.querySelector(".sg-aside")?.textContent).toBe(BLESS);
    // C-MED, #271: the question stays open, its answers on screen.
    expect(screen.getByRole("button", { name: /^Hayır$/ })).toBeTruthy();
    act(() => mic.sneeze());
    await settle(2000);
    expect(plays - start).toBe(1);
    await settle(BLESS_GAP_MS);
    act(() => mic.sneeze());
    await settle(2000);
    expect(plays - start).toBe(2);
    // Never an answer: the visit is not told anything.
    expect(posts.slice(before).filter((u) => /\/answers$|\/turns?$|\/say$/.test(u))).toEqual([]);
  }, 60_000);

  it("never over her own voice", async () => {
    lineMs = 8000;
    const { said } = await open();
    // Her opening line is sounding (8 s long).
    for (let t = 0; t < 9000 && plays === 0; t += 100) await act(() => vi.advanceTimersByTimeAsync(100));
    expect(plays).toBeGreaterThan(0);
    await act(() => vi.advanceTimersByTimeAsync(1000));
    act(() => mic.sneeze());
    await act(() => vi.advanceTimersByTimeAsync(500));
    expect(said()).toBe(0);
  }, 60_000);

  it("with the setting off the relay is not asked and nothing is said", async () => {
    const { said } = await open({ bless_sneeze: false });
    expect(mic.opts?.sounds).toBe(false);
    await settle(12_000);
    act(() => mic.sneeze());
    await settle(2000);
    expect(said()).toBe(0);
  }, 60_000);
});
