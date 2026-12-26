/**
 * Owner addendum 2026-12-22, items 6 and 7: the booth's three characters. The speaker label drives what is
 * on screen (Viva her figure, Vida her figure or card, Vela her sound-wave badge, never a face); a line with
 * no playable pre-rendered clip is Vela's; the opening names a character only while she is seen.
 */
import { describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { DICTS, LANGS } from "@/i18n";
import { SpeechQueue } from "@/chat/speech";
import { castOf, introduced, names, openingLines, speakerOf } from "@/stage/cast";
import { heardVoice, plan, voiceOf, type TurnSettings } from "@/stage/turn";
import { SpeakerCard } from "@/stage/Voice";
import type { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";
const CAST = { vida: "Vida", vela: "Vela" };
const INTRO = ["Merhaba, hoş geldiniz! Ben Viva.", "Bu da ekip arkadaşım Vida. Hazırsanız başlayalım mı?"];
const VELA_LINE = "Ben de {name}. Beni ekranda görmezsiniz, yalnızca sesimi duyarsınız.";
/** Vela's introduction as owner decision 162 signed it (2026-12-23; en/ar/ru on the AI-draft basis of decision 144). */
const SIGNED_VELA: Record<(typeof LANGS)[number], string> = {
  tr: "Ben de {name}. Beni ekranda görmezsiniz, yalnızca sesimi duyarsınız.",
  en: "And I am {name}. You will not see me on the screen, only hear my voice.",
  ar: "وأنا {name}. لن تروني على الشاشة، بل ستسمعون صوتي فقط.",
  ru: "А я — {name}. Вы не увидите меня на экране, только услышите мой голос.",
};
const ROOT = resolve(__dirname, "../../../..");
const phraseOf = (lang: string, id: string) => {
  const text = readFileSync(resolve(ROOT, "content/phrases", `ui_phrases_${lang}.yaml`), "utf8");
  const at = text.indexOf(`- id: ${id}\n`);
  expect(at).toBeGreaterThan(-1);
  return JSON.parse(/\n\s+text(?:_tr)?: ("(?:[^"\\]|\\.)*")/.exec(text.slice(at))![1]!) as string;
};

describe("speaker → badge or avatar", () => {
  it("Viva is her figure, Vida her card (her figure on video), Vela always the sound-wave badge", () => {
    expect(castOf("viva", "voice_only")).toEqual({ speaker: "viva", mark: "figure" });
    expect(castOf("vida", "voice_only")).toEqual({ speaker: "vida", mark: "card" });
    expect(castOf("vida", "video")).toEqual({ speaker: "vida", mark: "figure" });
    for (const mode of ["voice_only", "video", "off"] as const) expect(castOf("vela", mode)).toEqual({ speaker: "vela", mark: "wave" });
    expect(speakerOf("host")).toBe("viva");
    expect(speakerOf("colleague")).toBe("vida");
    expect(speakerOf("vela")).toBe("vela");
  });

  it("the card follows the label: Vela's has the wave and no face, Vida's her tablet; both on the glass squircle", () => {
    const { container } = render(
      <>
        <SpeakerCard speaker="vela" name="Vela" live={false} level={() => 0} />
        <SpeakerCard speaker="vida" name="Vida" live={false} level={() => 0} intro />
      </>,
    );
    const [vela, vida] = [...container.querySelectorAll(".sg-glass.sg-cast")];
    expect(vela).toHaveAttribute("data-speaker", "vela");
    expect(vela!.querySelectorAll(".av .wv i").length).toBeGreaterThan(3);
    expect(vela!.querySelector(".tab, img, video, svg")).toBeNull();
    expect(vida).toHaveAttribute("data-speaker", "vida");
    expect(vida!.querySelector(".av .tab")).not.toBeNull();
    // In the opening her card is up while the host speaks: no voice meter of her own.
    expect(vida!.querySelector(".sg-who")).toHaveAttribute("data-intro");
    expect(vida!.querySelector(".sg-wave")).toBeNull();
  });
});

describe("a missing clip → Vela", () => {
  const settings: TurnSettings = { colleagueMode: "voice_only", handoverLine: "", returnLine: "", bargeIn: true };

  it("a line whose own clip could not be played and was said live by Vela is Vela's, on screen too", () => {
    expect(heardVoice("host", "/api/v1/clips/viva-1.mp3")).toBe("host");
    expect(heardVoice("host", "/api/v1/clips/viva-1.mp3", "vela")).toBe("vela");
    expect(heardVoice("host", null, "vela")).toBe("vela");
    expect(heardVoice("colleague", null)).toBe("vela");
    expect(voiceOf({ id: 1, text: "x", speaker: "vela" }, settings)).toBe("vela");
  });

  it("the speech queue asks Vela by name for the line whose clip is missing", async () => {
    const resolve = vi.fn(async (item: { clip: string | null }) => (item.clip ? item.clip : "/api/v1/clips/vela.mp3"));
    const q = new SpeechQueue({ resolve, play: async (url) => url !== "/api/v1/clips/missing.mp3", stop: () => undefined });
    q.enqueue({ id: 1, text: "Ateşiniz var mı?", clip: "/api/v1/clips/missing.mp3" });
    await waitFor(() => expect(resolve).toHaveBeenCalledTimes(1));
    expect(resolve.mock.calls[0]![0]).toMatchObject({ clip: null, speaker: "vela" });
  });

  it("Vela's own line is planned as hers, voice only: no lip-synced video, no hand-over", () => {
    const { steps } = plan([{ id: -1, text: "Ben de Vela.", source: "side", speaker: "vela", video: "/v.mp4" }], settings, false, -1);
    expect(steps).toEqual([{ kind: "say", by: "vela", role: "line", line: expect.objectContaining({ video: null }) }]);
  });
});

describe("the opening names a character only while she is seen", () => {
  it("names are whole words, in any case, after a Turkish apostrophe too", () => {
    expect(names("Bu da ekip arkadaşım Vida.", "Vida")).toBe(true);
    expect(names("Vida'yı tanıyın", "vida")).toBe(true);
    expect(names("gravida", "Vida")).toBe(false);
    expect(names("Bu da ekip arkadaşım.", "")).toBe(false);
    expect(introduced(INTRO[1]!, CAST)).toEqual(["vida"]);
    expect(introduced(INTRO[0]!, CAST)).toEqual([]);
  });

  it("the signed lines are not reworded; Vela's own line follows the colleague's, only once signed", () => {
    expect(openingLines(INTRO, "", CAST)).toEqual(INTRO.map((text) => ({ text, speaker: "viva" })));
    expect(openingLines(INTRO, null, CAST)).toHaveLength(2);
    const said = openingLines(INTRO, VELA_LINE, CAST);
    expect(said.map((l) => l.speaker)).toEqual(["viva", "viva", "vela"]);
    expect(said[0]!.text).toBe(INTRO[0]);
    expect(said[1]!.text).toBe(INTRO[1]);
    expect(said[2]!.text).toBe("Ben de Vela. Beni ekranda görmezsiniz, yalnızca sesimi duyarsınız.");
    const longer = ["Ben Viva.", "Bu da Vida.", "Hazırsanız başlayalım mı?"];
    expect(openingLines(longer, VELA_LINE, CAST).map((l) => l.speaker)).toEqual(["viva", "viva", "vela", "viva"]);
    expect(openingLines(["Ben Viva."], VELA_LINE, CAST).map((l) => l.speaker)).toEqual(["viva", "vela"]);
  });

  it("vela_intro is signed under owner decision 162 in every language, the same phrase the api serves, and shown", () => {
    for (const lang of LANGS) {
      expect(DICTS[lang].chat.phrases.vela_intro).toBe(SIGNED_VELA[lang]);
      expect(DICTS[lang].chat.phrases.vela_intro).toBe(phraseOf(lang, "vela_intro"));
      // Said right after the colleague's line, her name filled in, never reworded.
      const said = openingLines(INTRO, DICTS[lang].chat.phrases.vela_intro, CAST);
      expect(said.map((l) => l.speaker)).toEqual(["viva", "viva", "vela"]);
      expect(said[2]!.text).toBe(SIGNED_VELA[lang].replace("{name}", "Vela"));
    }
  });
});

// ── on the stage ──────────────────────────────────────────────────────────────────────────────────────
const STAGE = {
  version: 1,
  host: { intro_lines: INTRO },
  colleague: { mode: "voice_only", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." },
  voice: { rate_default: 1.2, rate_min: 0.8, rate_max: 1.6, rate_step: 0.1, barge_in: true },
  vela: { name: "Vela" },
  mascot: { enabled: true, clips_enabled: true },
  pen_sound: { enabled: true, volume: 0.15 },
  ui: { mode: "stage" },
};
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

async function mockStage(presentation: unknown, phrases: Record<string, string> | null, speaks = false, vidaSays?: RegExp) {
  // `speaks`: with the AI / abroad consent the booth speaks (each clip "plays" for a moment and ends).
  const base = structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>;
  const state = speaks ? { ...base, consents: ["health_data_processing", "ai_processing_cross_border"] } : base;
  if (speaks)
    vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
      window.setTimeout(() => this.onended?.(new Event("ended")), 60);
      return Promise.resolve();
    });
  const tts: unknown[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    if (url.includes("/booth/presentation")) return json(presentation);
    if (url.includes("/booth/phrases")) return phrases ? json({ lang: "tr", phrases }) : json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    if (url.endsWith("/tts")) {
      tts.push(body);
      // `vidaSays` (owner decision 202): the api has Vida say a told confirmation live, whatever voice was asked.
      if (vidaSays?.test((body as { text_tr?: string } | null)?.text_tr ?? "")) return json({ clip_url: "/api/v1/clips/vida-live.mp3", speaker: "vida" });
      const vela = (body as { speaker?: string } | null)?.speaker === "vela";
      return json({ clip_url: vela ? "/api/v1/clips/vela-live.mp3" : "/api/v1/clips/live.mp3", speaker: vela ? "vela" : "viva" });
    }
    return json(state);
  });
  return tts;
}
// The stage's line is one copy of the sentence, word by word (walkthrough item 11, #329: no hidden duplicate):
// it is read whole from the line.
const line = (re: RegExp) =>
  waitFor(
    () => {
      const el = [...document.querySelectorAll(".sg-line")].find((e) => re.test(e.textContent ?? ""));
      expect(el, String(re)).toBeTruthy();
      return el!;
    },
    { timeout: 9000 },
  );
const cast = (who: string) => document.querySelector(`.sg-say .sg-cast[data-speaker="${who}"]`);

describe("the opening on the stage", () => {
  it("Vida's card is up exactly while the line that names her is said (voice only)", async () => {
    window.sessionStorage.clear();
    await mockStage(STAGE, null);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/Ben Viva/);
    expect(cast("vida")).toBeNull();
    await line(/ekip arkadaşım Vida/);
    expect(cast("vida")).not.toBeNull();
    expect(cast("vida")).toHaveTextContent("Vida");
    // Unsigned, Vela is not named and has no line of her own. (Hotfix 1.0.0a: her badge may be up as the voice of
    // an opening line of Viva's with no lip-synced video, never as a character introduced.)
    expect(document.querySelector('.sg-who[data-speaker="vela"][data-intro]')).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: tr.stage.ready }));
    await line(/kolunuza/);
    expect(cast("vida")).toBeNull();
  }, 30_000);

  it("owner (1.0.0a): an opening line of Viva's with no video is said in her own voice over her listening video, never Vela's", async () => {
    window.sessionStorage.clear();
    const tts = await mockStage(STAGE, null, true);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/Ben Viva/);
    // No Vela card, and the caption is not marked as anyone else's.
    expect(document.querySelector('.sg-who[data-speaker="vela"]')).toBeNull();
    expect(document.querySelector(".stg")).not.toHaveAttribute("data-by");
    // Her own voice is asked for the line, never Vela's.
    await waitFor(() => expect(tts).toContainEqual(expect.objectContaining({ text_tr: expect.stringMatching(/Ben Viva/) })));
    for (const body of tts as { text_tr?: string; speaker?: string }[]) if (/Ben Viva/.test(body.text_tr ?? "")) expect(body.speaker).not.toBe("vela");
    // Viva stays on the stage for her line, with no drawn mouth. While she sounds it without a lip-synced video
    // her frame is her listening video (stageMascot: speaking with no lip clip → look_up, rest_listen).
    expect(document.querySelector(".sg-actor.sg-viva")).not.toBeNull();
    expect(document.querySelector(".sg-mouth")).toBeNull();
  }, 30_000);

  it("owner decision 202 with 1.0.0a: a line of Viva's with no video that the api had Vida say (a told confirmation) shows Vida's card, never Vela's badge", async () => {
    window.sessionStorage.clear();
    await mockStage(STAGE, null, true, /kolunuza/);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    // The opening's last line stays up until "ready" is pressed (pressed earlier, the question never comes); under
    // load the opening takes longer than `line`'s own wait, so this one waits longer.
    await waitFor(() => expect([...document.querySelectorAll(".sg-line")].some((e) => /ekip arkadaşım Vida/.test(e.textContent ?? ""))).toBe(true), { timeout: 20_000 });
    await userEvent.click(screen.getByRole("button", { name: tr.stage.ready }));
    // Vela introduces herself first (the line is hers by plan), then the line is said, in Vida's voice. The question
    // stays on screen while it waits for the answer; Vida's card, and no Vela badge, are checked together, so a
    // frame between Vela's introduction and the line never decides it.
    await waitFor(
      () => {
        expect([...document.querySelectorAll(".sg-line")].some((e) => /kolunuza/.test(e.textContent ?? ""))).toBe(true);
        expect(document.querySelector('.sg-who[data-speaker="vida"]')).not.toBeNull();
        expect(document.querySelector('.sg-who[data-speaker="vela"]')).toBeNull();
      },
      { timeout: 30_000 },
    );
  }, 60_000);

  it("on video her figure stands beside the host while she is named", async () => {
    window.sessionStorage.clear();
    await mockStage({ ...STAGE, colleague: { ...STAGE.colleague, mode: "video" } }, null);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/ekip arkadaşım Vida/);
    expect(document.querySelector(".sg-col")).not.toBeNull();
    expect(document.querySelector(".stg")).toHaveAttribute("data-stage", "hv");
    expect(document.querySelector(".stg")).toHaveAttribute("data-col");
  }, 30_000);

  it("signed (owner decision 162), Vela introduces herself, voice only: her sound-wave badge, her name, live speech asked of her voice", async () => {
    window.sessionStorage.clear();
    // No api phrases: the booth's own signed dictionary line.
    const tts = await mockStage(STAGE, null, true);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/Beni ekranda görmezsiniz/);
    const badge = cast("vela")!;
    expect(badge).not.toBeNull();
    expect(badge).toHaveTextContent("Vela");
    expect(badge).not.toHaveTextContent(tr.chat.phrases.offscreen_asks.replace("{name}", "Vela"));
    expect(badge.querySelector(".wv")).not.toBeNull();
    expect(badge.querySelector("img, video, svg")).toBeNull();
    expect(document.querySelector(".sg-col")).toBeNull();
    await waitFor(() => expect(tts).toContainEqual(expect.objectContaining({ text_tr: SIGNED_VELA.tr.replace("{name}", "Vela"), speaker: "vela" })));
  }, 30_000);
});
