import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { I18nProvider } from "@/i18n/context";
import { DICTS, LANGS } from "@/i18n";
import { tr } from "@/i18n/tr";
import { DEFAULT_PRESENTATION, Presentation } from "@/lib/presentation";
import { SPEECH_RATE, configureSpeechRate, getRateStops, getSpeechRate, stepSpeechRate } from "@/lib/speechRate";
import { Collected, type BoothContext } from "@/lib/schemas";
import type { Msg } from "@/chat/model";
import { Options, YesNo } from "@/stage/Dock";
import { Mascot } from "@/stage/Mascot";
import { HistoryBody, SummaryBody } from "@/stage/Panels";
import { NOTEPAD_WORDS } from "@/stage/notepadWords";
import { StageOnboarding } from "@/stage/StageOnboarding";
import StageDone from "@/stage/StageDone";
import { glyphFor } from "@/stage/icons";
import { frame, initialMascot } from "@/stage/mascot";
import { markQuiet } from "@/stage/session";
import { CONFETTI, FINISH_PARTICLES_AT, FINISH_SUBTLE_CONFETTI } from "@/stage/celebrate";
import { historyOf, itemValue, journeyOf, litWords, minutesLeft, newlyComplete, padSheetOf, readingMs } from "@/stage/view";
import ctx from "../fixtures/context_session.json";

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";
const INTRO = ["Merhaba, hoş geldiniz! Ben Viva.", "Bu da ekip arkadaşım Vida. Hazırsanız başlayalım mı?"];
const STAGE = {
  version: 1,
  host: { intro_lines: INTRO },
  colleague: { mode: "voice_only", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." },
  voice: { rate_default: 1.2, rate_min: 0.8, rate_max: 1.6, rate_step: 0.1, barge_in: true },
  mascot: { enabled: true, clips_enabled: true },
  pen_sound: { enabled: true, volume: 0.15 },
  ui: { mode: "stage" },
};

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}
type Call = { url: string; body: unknown; method: string };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const NOT_FOUND = () => json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);

function mockApi(state: Record<string, unknown>, presentation: unknown = STAGE, routes: Record<string, (body: unknown) => Response> = {}) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    const method = init?.method ?? "GET";
    calls.push({ url, body, method });
    const key = Object.keys(routes).find((k) => (k.startsWith("PUT ") ? method === "PUT" && url.includes(k.slice(4)) : method !== "PUT" && url.includes(k)));
    if (key) return routes[key]!(body);
    if (url.includes("/booth/presentation")) return presentation ? json(presentation) : NOT_FOUND();
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return NOT_FOUND();
    return json(state);
  });
  return calls;
}
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.url.endsWith(path)).map((c) => c.body);
const stage = () => document.querySelector<HTMLElement>(".stg");
// The line is one copy of the sentence, its words in spans (walkthrough item 11): matched by its whole text.
const line = (re: RegExp) => screen.findByText((_, el) => !!el?.matches(".sg-line") && re.test(el.textContent ?? ""), undefined, { timeout: 9000 });
/** The stage with the intro already behind it. */
const started = () => window.sessionStorage.setItem(`onvizit.stage.intro.${sid}`, "1");

describe("which view shows the session", () => {
  it("without the presentation endpoint (the cloud product) the chat view stays", async () => {
    mockApi(await stateFixture("question_1"), null);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/kolunuza/, { selector: ".pw-bubble__text" }, { timeout: 9000 });
    expect(stage()).toBeNull();
  });

  it("ui.mode chat keeps the chat view; an unreadable answer does too", async () => {
    expect(DEFAULT_PRESENTATION.ui.mode).toBe("chat");
    expect(Presentation.parse({ ui: { mode: "dark" } }).ui.mode).toBe("chat");
    expect(Presentation.parse({ session_id: "x", screen: "question" }).ui.mode).toBe("chat");
    expect(Presentation.parse(STAGE).ui.mode).toBe("stage");
    mockApi(await stateFixture("question_1"), { ...STAGE, ui: { mode: "chat" } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/kolunuza/, { selector: ".pw-bubble__text" }, { timeout: 9000 });
    expect(stage()).toBeNull();
  });

  it("ui.mode stage shows the call with the host", async () => {
    started();
    mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    // Hotfix 1.0.0a: the question has no lip-synced video here, so Vela asks it, after her signed introduction
    // (3f.2): one more line before it, so this waits as long as the other stage tests do.
    await line(/kolunuza/);
    expect(stage()).toHaveAttribute("data-stage", "call");
    expect(document.querySelector(".pw-bubble__text")).toBeNull();
  }, 20_000);
});

describe("the stage, wired to the same session", () => {
  it("the host introduces herself from the settings, once; 'Hazırım' begins and the question follows", async () => {
    mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/Ben Viva/);
    expect(screen.queryByText(/kolunuza/)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: tr.stage.ready }));
    await line(/kolunuza/);
    expect(window.sessionStorage.getItem(`onvizit.stage.intro.${sid}`)).toBe("1");
    // The chat view's own opening lines are not said on top of her introduction.
    expect(screen.queryByText(tr.chat.phrases.how_it_works)).toBeNull();
  }, 20_000);

  it("her name already said on the T.C. screen is not said again: the stage intro begins at its next line", async () => {
    window.sessionStorage.setItem("onvizit.stage.tcIntro", INTRO[0]!);
    mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/ekip arkadaşım/);
    expect(screen.queryByText(/Ben Viva/, { selector: ".sg-line .sg-sr" })).toBeNull();
  }, 20_000);

  it("Evet posts the same answer body as the chat view's tap", async () => {
    started();
    const calls = mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/kolunuza/);
    await userEvent.click(await screen.findByRole("button", { name: "Evet" }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "yes", mode: "typed", skipped: false });
  }, 20_000);

  it("the closing question for the doctor (dq-1) goes straight to /answers, never through /interpret (kit 3f.2d, C-SIM finding 5)", async () => {
    started();
    const closing = await stateFixture("question_2");
    closing.question = {
      ...(closing.question as Record<string, unknown>),
      item_id: "dq-1",
      kind: "free_text",
      text_tr: "Doktorunuza sormak istediğiniz bir soru var mı? Varsa söyleyin, not alayım.",
      help_tr: null,
      unit: null,
      allow_unknown: false,
    };
    const asked = "Bu ilaçları birlikte kullanabilir miyim?";
    const calls = mockApi(closing, STAGE, {
      "/interpret": () => json({ error: { code: "question_mismatch", message_tr: "x", retryable: false } }, 409),
      "/answers": () => json(closing),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/Doktorunuza sormak/);
    const open = screen.queryByRole("button", { name: tr.stage.typeAnswer });
    if (open) await userEvent.click(open);
    await userEvent.type(screen.getByRole("textbox", { name: tr.stage.field }), `${asked}{Enter}`);
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "dq-1", value: asked, text: asked, skipped: false })]));
    expect(calls.filter((c) => c.url.includes("/interpret"))).toHaveLength(0);
  }, 20_000);

  it("typing is always one tap away: the field, Enter sends, the answer goes through the same reader", async () => {
    started();
    const q2 = await stateFixture("question_2");
    const calls = mockApi(await stateFixture("question_1"), STAGE, { "/answers": () => json(q2) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/kolunuza/);
    await userEvent.click(await screen.findByRole("button", { name: tr.stage.typeAnswer }));
    await userEvent.type(screen.getByRole("textbox", { name: tr.stage.field }), "yok{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "cp_radiation_arm", value: "no", text: "yok" })]));
    await line(/miligram/);
  }, 20_000);

  it("on-site spec D3: a key typed outside any field opens the typed answer with it; Enter sends, Escape goes back to voice", async () => {
    started();
    const q2 = await stateFixture("question_2");
    const calls = mockApi(await stateFixture("question_1"), STAGE, { "/answers": () => json(q2) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/kolunuza/);
    await screen.findByRole("button", { name: "Evet" });
    // "y": the field opens with the first character kept.
    fireEvent.keyDown(window, { key: "y" });
    const field = await screen.findByRole("textbox", { name: tr.stage.field });
    expect((field as HTMLInputElement).value).toBe("y");
    expect(document.activeElement).toBe(field);
    // Escape: back to voice, the answer buttons again.
    fireEvent.keyDown(field, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("textbox", { name: tr.stage.field })).toBeNull());
    fireEvent.keyDown(window, { key: "y" });
    await userEvent.type(await screen.findByRole("textbox", { name: tr.stage.field }), "ok{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "cp_radiation_arm", value: "no", text: "yok" })]));
  }, 20_000);

  it("options are tiles with an icon each; a multi-choice is sent with 'Devam'", async () => {
    started();
    const calls = mockApi(await stateFixture("question_3"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/hangileri/);
    const sweat = await screen.findByRole("button", { name: "Terleme" });
    // An object picture (bundled, decorative: the label is the name); a code with no honest picture keeps the bead.
    // The tap movement is on by default (v1.0.0): a picture with a tap clip stands as its still inside the clip box.
    const pic = sweat.querySelector(".sg-gl--obj");
    expect(pic).toHaveClass("sg-clip");
    expect(pic!.querySelector("img.sg-still")).toHaveAttribute("src", "/stage/icons/droplets.webp");
    expect(pic!.querySelector("img.sg-still")).toHaveAttribute("alt", "");
    expect(sweat.querySelector('[data-mark="check"]')).not.toBeNull();
    expect(screen.getByRole("button", { name: tr.stage.next })).toBeDisabled();
    // the answer follows when the movement ends (CLIP_MS), one movement at a time
    await userEvent.click(sweat);
    await waitFor(() => expect(sweat).toHaveAttribute("aria-pressed", "true"), { timeout: 4000 });
    const heart = screen.getByRole("button", { name: "Çarpıntı" });
    await userEvent.click(heart);
    await waitFor(() => expect(heart).toHaveAttribute("aria-pressed", "true"), { timeout: 4000 });
    await userEvent.click(screen.getByRole("button", { name: tr.stage.next }));
    await waitFor(() => expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "assoc_symptoms", value: ["sweat", "palpitation"] }));
  }, 20_000);

  it("history: an answer is reopened with its own control and corrected through PUT; the old value is struck", async () => {
    started();
    const q1 = await stateFixture("question_1");
    const q2 = await stateFixture("question_2");
    const calls = mockApi(q1, STAGE, { "PUT /answers/cp_radiation_arm": () => json(q2), "/answers": () => json(q2) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/kolunuza/);
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    await line(/miligram/);
    await userEvent.click(screen.getByRole("button", { name: tr.stage.historyOpen }));
    const sheet = screen.getByRole("dialog");
    await userEvent.click(await within(sheet).findByRole("button", { name: /kolunuza.*düzelt/ }));
    // The same question comes back, with "Hayır" ringed and a way out.
    await line(/kolunuza/);
    expect(await screen.findByRole("button", { name: "Hayır" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: tr.chat.fixCancel })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Evet" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "PUT")).toHaveLength(1));
    expect(calls.find((c) => c.method === "PUT")!.body).toMatchObject({ value: "yes", mode: "typed" });
    // The sheet comes back with old → new.
    const again = await screen.findByRole("dialog");
    await waitFor(() => expect(within(again).getByText("Hayır", { selector: "s" })).toBeInTheDocument());
    expect(within(again).getByText(tr.stage.summary.changed)).toBeInTheDocument();
  }, 30_000);

  it("a correction by typing starts from the old words, the caret at their end", async () => {
    started();
    const q1 = await stateFixture("question_1");
    const q2 = await stateFixture("question_2");
    const q3 = await stateFixture("question_3");
    let n = 0;
    mockApi(q1, STAGE, { "PUT /answers/med_aspirin_dose": () => json(q3), "/interpret": () => json({ candidates: [{ value: 100, label: "100 miligram" }], needs_confirmation: true }), "/answers": () => json(++n === 1 ? q2 : q3) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/kolunuza/);
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    await line(/miligram/);
    await userEvent.type(await screen.findByRole("textbox", { name: tr.stage.field }), "100 miligram{Enter}");
    await line(/hangileri/);
    await userEvent.click(screen.getByRole("button", { name: tr.stage.historyOpen }));
    await userEvent.click(await within(screen.getByRole("dialog")).findByRole("button", { name: /miligram.*düzelt/ }));
    await line(/miligram/);
    const field = (await screen.findByRole("textbox", { name: tr.stage.field })) as HTMLInputElement;
    expect(field).toHaveValue("100 miligram");
    await waitFor(() => expect(field.selectionStart).toBe("100 miligram".length));
    expect(field.selectionEnd).toBe("100 miligram".length);
  }, 30_000);

  it("captions are announced politely, once, as whole sentences", async () => {
    started();
    mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const sr = await line(/kolunuza/);
    expect(sr.closest("[aria-live]")).toHaveAttribute("aria-live", "polite");
    // Walkthrough item 11: one copy of the sentence, no hidden duplicate beside it.
    expect(sr.querySelector("[aria-hidden='true'], .sg-sr")).toBeNull();
    expect(sr).toHaveTextContent(/^Ağrı kolunuza.*mu\?$/);
  }, 20_000);
});

describe("the colleague", () => {
  // Vida speaks only his own cached clips (owner decision 103): his follow-up comes with one.
  const followup = async () => {
    const st = await stateFixture("question_2");
    return { ...st, question: { ...(st.question as Record<string, unknown>), clip_url: "/api/v1/clips/vida-followup.mp3" }, utterance: { id: "fu-1", source: "followup", mascot: { state: "checking_notes", video_url: null } } };
  };

  it("voice only (the default): hand-over line, then his question as a caption with his name; no avatar, no second figure", async () => {
    started();
    mockApi(await followup());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/Meslektaşımın size bir sorusu var/);
    // Owner hotfix 1.0.0a (30a6329c): a hand-over line without its own lip-synced video is said by Vela, so
    // her card may show for it; his card comes only with his question
    expect(document.querySelector('.sg-who[data-speaker="vida"]')).toBeNull();
    await line(/miligram/);
    const who = document.querySelector('.sg-who[data-speaker="vida"]')!;
    expect(who).toHaveTextContent("Vida");
    expect(who.querySelector(".sg-wave")).not.toBeNull();
    expect(who.querySelector("img, video, svg")).toBeNull();
    expect(document.querySelector(".sg-col")).toBeNull();
    // One figure only (the empty measuring probe aside).
    expect(document.querySelectorAll(".sg-actor:not(.sg-rest)")).toHaveLength(1);
    expect(document.querySelector(".sg-rest")!.childElementCount).toBe(0);
    expect(stage()).toHaveAttribute("data-by", "col");
    expect(stage()).toHaveAttribute("data-stage", "call");
  }, 25_000);

  it("RB-55: her follow-up without a cached clip of her own is Vela's: Vela's card, never Vida's", async () => {
    started();
    mockApi({ ...(await stateFixture("question_2")), utterance: { id: "fu-1", source: "followup", mascot: { state: "checking_notes", video_url: null } } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/miligram/);
    const who = document.querySelector(".sg-who")!;
    expect(who).toHaveAttribute("data-speaker", "vela");
    expect(who).toHaveTextContent("Vela soruyor");
    expect(who.querySelector(".wv")).not.toBeNull();
    expect(who.querySelector(".tab")).toBeNull();
  }, 25_000);

  it("RB-55: her follow-up with her cached clip shows Vida's card, with her tablet", async () => {
    started();
    mockApi(await followup());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/miligram/);
    const who = document.querySelector(".sg-who")!;
    expect(who).toHaveAttribute("data-speaker", "vida");
    expect(who).toHaveTextContent("Vida");
    expect(who.querySelector(".tab")).not.toBeNull();
  }, 25_000);

  it("video (a setting): he is shown while he asks", async () => {
    started();
    mockApi(await followup(), { ...STAGE, colleague: { ...STAGE.colleague, mode: "video" } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/miligram/);
    expect(document.querySelector(".sg-col")).not.toBeNull();
    expect(stage()).toHaveAttribute("data-stage", "hv");
  }, 25_000);

  it("off: Viva asks the question herself, with no hand-over and no name", async () => {
    started();
    mockApi(await followup(), { ...STAGE, colleague: { ...STAGE.colleague, mode: "off" } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/miligram/);
    expect(screen.queryByText(/Meslektaşımın/)).toBeNull();
    // no colleague: never his card or name; her question without a lip-synced video is voiced by Vela
    // (owner hotfix 1.0.0a, 30a6329c), so the only card that may show is Vela's
    expect(document.querySelector('.sg-who[data-speaker="vida"]')).toBeNull();
    for (const who of document.querySelectorAll(".sg-who")) expect(who).toHaveAttribute("data-speaker", "vela");
    expect(screen.queryByText(/Vida/)).toBeNull();
    expect(document.querySelector(".sg-col")).toBeNull();
    // the caption is marked as the cast's only while Vela's card stands for her voice
    if (!document.querySelector(".sg-who")) expect(stage()).not.toHaveAttribute("data-by");
  }, 25_000);
});

describe("Vela, off screen (owner decisions 103, 104)", () => {
  const vela = async () => ({ ...(await stateFixture("question_2")), utterance: { id: "fu-1", source: "followup", speaker: "vela", mascot: { state: "checking_notes", video_url: null } } });

  it("asks with a caption chip and a wave, never an avatar, never Viva's lip-sync", async () => {
    started();
    mockApi(await vela());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/Meslektaşımın size bir sorusu var/);
    await line(/miligram/);
    const who = document.querySelector(".sg-who")!;
    expect(who).toHaveTextContent("Vela soruyor");
    expect(who).toHaveAttribute("data-speaker", "vela");
    expect(who.querySelector(".sg-wave")).not.toBeNull();
    expect(document.querySelector(".sg-col")).toBeNull();
    expect(stage()).toHaveAttribute("data-by", "col");
  }, 25_000);

  it("is never shown, even with the colleague on video, and still asks with the colleague off", async () => {
    started();
    mockApi(await vela(), { ...STAGE, colleague: { ...STAGE.colleague, mode: "video" } });
    const view = render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/miligram/);
    expect(document.querySelector(".sg-col")).toBeNull();
    expect(stage()).toHaveAttribute("data-stage", "call");
    view.unmount();
    started();
    mockApi(await vela(), { ...STAGE, colleague: { ...STAGE.colleague, mode: "off" } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/miligram/);
    expect(screen.queryByText(/Meslektaşımın/)).toBeNull();
    expect(document.querySelector(".sg-who")).toHaveTextContent("Vela soruyor");
  }, 40_000);
});

describe("settings applied", () => {
  it("the speaking rate defaults to 1.2 and follows voice.rate_default", () => {
    expect(SPEECH_RATE).toBe(1.2);
    expect(getSpeechRate()).toBe(1.2);
    const voice = DEFAULT_PRESENTATION.voice;
    configureSpeechRate({ ...voice, rate_default: 1.0 });
    expect(getSpeechRate()).toBe(1);
    // The range and the step come from the settings too: 0.8 to 1.6 in steps of 0.1 by default.
    expect(getRateStops()).toEqual([0.8, 0.9, 1, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6]);
    configureSpeechRate(voice);
    expect(getSpeechRate()).toBe(1.2);
    expect(stepSpeechRate(1)).toBe(1.3);
    expect(stepSpeechRate(-1)).toBe(1.2);
    window.sessionStorage.clear();
    configureSpeechRate({ rate_default: 1.0, rate_min: 0.9, rate_max: 1.1, rate_step: 0.05 });
    expect(getRateStops()).toEqual([0.9, 0.95, 1, 1.05, 1.1]);
    expect(stepSpeechRate(1)).toBe(1.05);
    expect(stepSpeechRate(1)).toBe(1.1);
    expect(stepSpeechRate(1)).toBe(1.1);
    // Values that make no range fall back to the built-in stops.
    window.sessionStorage.clear();
    configureSpeechRate({ rate_default: 1.2, rate_min: 2, rate_max: 1, rate_step: 0 });
    expect(getRateStops()).toEqual([0.8, 1.0, 1.2, 1.4, 1.6]);
    expect(getSpeechRate()).toBe(1.2);
    expect(DEFAULT_PRESENTATION.voice.rate_default).toBe(1.2);
    expect(DEFAULT_PRESENTATION.pen_sound).toEqual({ enabled: true, volume: 0.15 });
  });

  it("mascot clips switched off: the still image, no video element", async () => {
    started();
    mockApi(await stateFixture("question_1"), { ...STAGE, mascot: { enabled: true, clips_enabled: false } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/kolunuza/);
    const viva = document.querySelector(".sg-viva")!;
    expect(viva.querySelector("video")).toBeNull();
    expect(viva.querySelector("img")).toHaveClass("is-on");
    expect(viva).toHaveAttribute("data-clip", "still");
  }, 20_000);

  it("a clip that fails to load is reported and removed: the still stays, never a broken video", () => {
    const failed: string[] = [];
    const settings = { clips: true, penSound: true, penVolume: 0.15, rate: 1.2 };
    const writing = { ...initialMascot, want: "listening_notes" as const, playing: "listening_notes" as const };
    render(<Mascot className="sg-viva" frame={frame(writing, settings)} onFailed={(c) => failed.push(c)} />);
    const video = document.querySelector("video")!;
    expect(video).toHaveAttribute("src", "/stage/clips/notes.mp4");
    video.dispatchEvent(new Event("error"));
    expect(failed).toEqual(["notes"]);
    return waitFor(() => {
      expect(document.querySelector("video")).toBeNull();
      expect(document.querySelector(".sg-viva img")).toHaveClass("is-on");
    });
  });

  it("the pen plays at the volume of the setting and never above it", () => {
    const st = { ...initialMascot, want: "listening_notes" as const, playing: "listening_notes" as const };
    expect(frame(st, { clips: true, penSound: true, penVolume: 0.15, rate: 1.2 }).volume).toBeCloseTo(0.15);
    expect(frame(st, { clips: true, penSound: true, penVolume: 0.3, rate: 1.2 }).volume).toBeCloseTo(0.3);
  });
});

describe("Evet / Hayır and option tiles", () => {
  it("Evet and Hayır differ by shape and icon, not by colour alone, and are the same size class", async () => {
    const picked: string[] = [];
    render(
      <I18nProvider lang="tr">
        <YesNo yes="Evet" no="Hayır" onPick={(v) => picked.push(v)} />
      </I18nProvider>,
    );
    const yes = screen.getByRole("button", { name: "Evet" });
    const no = screen.getByRole("button", { name: "Hayır" });
    expect(yes).toHaveClass("sg-key", "sg-yes");
    expect(no).toHaveClass("sg-key", "sg-no");
    expect(yes.querySelector("svg path")!.getAttribute("d")).not.toBe(no.querySelector("svg path")!.getAttribute("d"));
    await userEvent.click(no);
    await userEvent.click(yes);
    expect(picked).toEqual(["no", "yes"]);
  });

  it("the answer being corrected is ringed", () => {
    render(
      <I18nProvider lang="tr">
        <YesNo yes="Evet" no="Hayır" pressed="no" onPick={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByRole("button", { name: "Hayır" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Evet" })).toHaveAttribute("aria-pressed", "false");
  });

  it("every option has an icon from the fixed set, by its code; an unknown code gets the neutral one", () => {
    expect(glyphFor("drug_allergy")).toBe("medicine");
    expect(glyphFor("food")).toBe("food");
    expect(glyphFor("pollen")).toBe("plant");
    expect(glyphFor("none")).toBe("none");
    expect(glyphFor("other")).toBe("other");
    // Whole words of the code only: "sweat" is not "eat".
    expect(glyphFor("sweat")).toBe("dot");
    expect(glyphFor("")).toBe("dot");
    render(
      <I18nProvider lang="tr">
        <Options label="Alerji" picked={["food"]} options={[{ code: "food", label: "Yiyecek" }, { code: "zz", label: "Başka bir şey" }]} exclusive={[{ code: "unknown", label: "Bilmiyorum" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByRole("button", { name: "Yiyecek" }).querySelector("img.sg-gl--obj")).toHaveAttribute("data-icon", "plate");
    // a card of a picture set with no picture and no category: the name's first letter on the neutral disc
    expect(screen.getByRole("button", { name: "Başka bir şey" }).querySelector(".sg-tok")).toHaveAttribute("data-glyph", "letter");
    expect(screen.getByRole("button", { name: "Yiyecek" })).toHaveAttribute("aria-pressed", "true");
    // "I do not know" is a card of the same grid, with a neutral mark
    const unknown = screen.getByRole("button", { name: "Bilmiyorum" });
    expect(unknown).toHaveClass("sg-opt", "sg-opt--quiet");
    expect(unknown.closest(".sg-grid")).toBe(screen.getByRole("button", { name: "Yiyecek" }).closest(".sg-grid"));
    expect(unknown.querySelector("svg.sg-gl")).toHaveAttribute("data-glyph", "unknown");
  });
});

describe("journey, summary and history", () => {
  const collected = Collected.parse({
    sections: [
      { section_id: "a", title_tr: "Şikâyetiniz", progress: { done: 2, total: 2 }, items: [
        { item_id: "a1", label_tr: "Ana şikâyet", value_tr: "Baş ağrısı", status: "done" },
        { item_id: "a2", label_tr: "İlacın adı", value_tr: "Günde iki", previous_value_tr: "Günde bir", status: "done" },
      ] },
      { section_id: "b", title_tr: "İlaçlarınız", progress: { done: 1, total: 4 }, items: [
        { item_id: "b1", label_tr: "Alerji türü", value_tr: "x", chips: ["Penisilin", "Polen"], status: "done", added: true },
        { item_id: "b2", label_tr: "Ne zamandır", status: "not_needed", reason: "covered_by", by_label: "Ana şikâyet" },
        { item_id: "b3", label_tr: "Ağrı şiddeti", status: "upcoming", rank: 1 },
        { item_id: "b4", label_tr: "Düzenli ilaç", status: "asking" },
      ] },
      { section_id: "c", title_tr: "Geçmişiniz", progress: { done: 0, total: 1 }, items: [{ item_id: "c1", label_tr: "Ameliyat", status: "upcoming" }] },
    ],
    progress: { done: 3, total: 7 },
  });

  it("sections are stations: done, the one in progress with its share, and those to come", () => {
    expect(journeyOf(collected).map((s) => [s.state, s.fill])).toEqual([["done", 100], ["cur", 25], ["next", 0]]);
    expect(journeyOf(null)).toEqual([]);
    const before = structuredClone(collected);
    before.sections[0]!.progress.done = 1;
    expect(newlyComplete(before, collected).map((s) => s.section_id)).toEqual(["a"]);
    expect(newlyComplete(collected, collected)).toEqual([]);
    expect(newlyComplete(null, collected)).toEqual([]);
  });

  it("the notepad tells what was told, what is asked now, what was skipped and what is still to come (RB-62)", async () => {
    const withGap = structuredClone(collected);
    withGap.sections[1]!.items.push({ ...withGap.sections[1]!.items[2]!, item_id: "b5", label_tr: "Ateş", status: "skipped" });
    const sheet = padSheetOf(withGap);
    expect(sheet).toMatchObject({ done: 3, total: 7 });
    expect(sheet.sections.map((x) => x.state)).toEqual(["done", "cur", "next"]);
    expect(sheet.sections[0]).toMatchObject({ changed: true, done: 2, total: 2 });
    expect(sheet.sections[1]!.rows.map((r) => [r.item.item_id, r.kind])).toEqual([["b1", "told"], ["b2", "gone"], ["b4", "asking"], ["b5", "skipped"]]);
    expect(sheet.sections[1]!.upcoming).toEqual(["Ağrı şiddeti"]);
    expect(sheet.sections[2]).toMatchObject({ rows: [], upcoming: ["Ameliyat"], more: 0 });
    // What is missing in the sections reached so far: the skipped row (a section still to come has no gaps).
    expect(sheet.gaps.map((g) => g.item_id)).toEqual(["b5"]);
    expect(itemValue(collected.sections[1]!.items[0]!, tr, "tr")).toBe("Penisilin, Polen");
    expect(minutesLeft(240)).toBe(4);
    expect(minutesLeft(20)).toBe(1);
    expect(minutesLeft(null)).toBeNull();
    expect(padSheetOf(null)).toEqual({ done: 0, total: 0, sections: [], gaps: [] });
    const fixed: string[] = [];
    const { rerender } = render(
      <I18nProvider lang="tr">
        <SummaryBody sheet={sheet} sub={tr.stage.summary.left(4)} fixFor={(it) => (it.item_id === "a1" ? () => fixed.push(it.item_id) : null)} onFix={(run) => run()} onClose={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByRole("heading", { name: tr.stage.summary.title })).toBeInTheDocument();
    expect(screen.getByText("Yaklaşık 4 dakika kaldı.")).toBeInTheDocument();
    // What the patient told, in their own words, under every section reached (a finished one too).
    expect(screen.getByText("Baş ağrısı")).toBeInTheDocument();
    expect(screen.getByText("Günde bir", { selector: "s" })).toBeInTheDocument();
    expect(screen.getByText(tr.stage.summary.changed)).toBeInTheDocument();
    expect(screen.getByText(tr.collectedLive.addedBecause)).toBeInTheDocument();
    expect(screen.getByText("Ne zamandır", { selector: "s" })).toBeInTheDocument();
    // Asked now, skipped, and still to come: signed status words only.
    expect(document.querySelector('[data-row="asking"]')).toHaveTextContent(`Düzenli ilaç${tr.collected.status.asking}`);
    expect(document.querySelector('[data-row="skipped"]')).toHaveTextContent(`Ateş${tr.collected.status.skipped}`);
    expect(screen.getByText("Sırada: Ağrı şiddeti")).toBeInTheDocument();
    // A section still to come is a grey line of the journey (the earlier sheet's design); under the first
    // one, what it will ask.
    expect(screen.getByText("Sırada: Ameliyat")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Geçmişiniz" })).toBeDisabled();
    // Done stations carry the Önvizit mark; the current one is marked as the step.
    expect(document.querySelector('.is-done .g [data-mark="onvizit"]')).not.toBeNull();
    expect(screen.getByRole("button", { name: /İlaçlarınız/ })).toHaveAttribute("aria-current", "step");
    // What is missing is named in its own section, in the signed status word (round 5: no box of its own);
    // the unsigned words stay off unless the setting is on.
    expect(document.querySelector('[data-detail="b"] [data-row="skipped"]')).toHaveTextContent(`Ateş${tr.collected.status.skipped}`);
    expect(document.querySelector(".sg-gaps, .sg-index, .sg-prog, .sg-answers")).toBeNull();
    expect(document.querySelector(".sg-then, .sg-proxy")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Ana şikâyet.*Baş ağrısı.*Düzelt/ }));
    expect(fixed).toEqual(["a1"]);
    // A row that cannot be reopened is not a dead button with a pencil.
    expect(screen.getByText(/→ Günde iki/).closest("button")).toBeDisabled();
    // The journey: a line per section with its mark, the notes under every section reached; a tap on a
    // section's name folds its notes away and back.
    expect([...document.querySelectorAll(".sg-path > li")].map((li) => li.getAttribute("data-state"))).toEqual(["done", "cur", "next"]);
    const head = screen.getByRole("button", { name: /Şikâyetiniz/ });
    expect(head).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(head);
    expect(head).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Baş ağrısı")).toBeNull();
    await userEvent.click(head);
    expect(screen.getByText("Baş ağrısı")).toBeInTheDocument();
    rerender(
      <I18nProvider lang="tr">
        <SummaryBody sheet={sheet} sub={null} fixFor={() => null} onFix={(run) => run()} onClose={() => undefined} words={NOTEPAD_WORDS.tr} />
      </I18nProvider>,
    );
    expect(screen.getByText(NOTEPAD_WORDS.tr.skippedNext)).toBeInTheDocument();
  });

  it("after a skip moves the visit on, only the section of the question on screen is asked now; the one passed over has gaps (RB-62 round 2)", async () => {
    // Round 2 (users and artist): "Ağrınız" read as asked now while the aspirin question, in a later
    // section, was on screen. The section asked is the one holding the question; told rows wait to be checked.
    const moved = Collected.parse({
      sections: [
        { section_id: "a", title_tr: "Şikâyetiniz", progress: { done: 1, total: 1 }, items: [{ item_id: "a1", label_tr: "Ana şikâyet", value_tr: "Göğsümde baskı var", status: "done" }] },
        { section_id: "p", title_tr: "Ağrınız", progress: { done: 0, total: 2 }, items: [
          { item_id: "p1", label_tr: "Göğüs ağrısı", value_tr: "Evet", status: "to_check" },
          { item_id: "p2", label_tr: "Ağrı şiddeti", status: "skipped" },
        ] },
        { section_id: "m", title_tr: "İlaçlarınız", progress: { done: 1, total: 2 }, items: [
          { item_id: "m1", label_tr: "Düzenli ilaç", value_tr: "Evet", status: "done" },
          { item_id: "m2", label_tr: "Aspirin dozu", status: "asking" },
        ] },
        { section_id: "h", title_tr: "Geçmişiniz", progress: { done: 0, total: 1 }, items: [{ item_id: "h1", label_tr: "Ameliyat", status: "upcoming" }] },
      ],
      progress: { done: 2, total: 6 },
    });
    const sheet = padSheetOf(moved);
    expect(sheet.sections.map((x) => x.state)).toEqual(["done", "open", "cur", "next"]);
    expect(sheet.sections[1]).toMatchObject({ skipped: 1, check: 1, upcoming: [], told: 1 });
    // Round 3: the journey capsule names the same section as asked now (it said "Ağrınız" over the aspirin question).
    expect(journeyOf(moved).map((x) => x.state)).toEqual(["done", "next", "cur", "next"]);
    expect(journeyOf(moved).find((x) => x.state === "cur")?.title).toBe("İlaçlarınız");
    // Without a question on screen (the check of what was told): the first section with something to check.
    const checking = structuredClone(moved);
    checking.sections[2]!.items[1]!.status = "upcoming";
    expect(padSheetOf(checking).sections.map((x) => x.state)).toEqual(["done", "cur", "next", "next"]);
    render(
      <I18nProvider lang="tr">
        <SummaryBody sheet={sheet} sub={null} fixFor={() => null} onFix={(run) => run()} onClose={() => undefined} />
      </I18nProvider>,
    );
    const st = tr.collected.status;
    // One "asked now" for the section and one for its row, both in the same place; never two places.
    expect(document.querySelectorAll('[aria-current="step"]')).toHaveLength(2);
    expect(screen.getByRole("button", { name: /İlaçlarınız/ })).toHaveAttribute("aria-current", "step");
    expect(document.querySelector('[data-detail="m"] [data-row="asking"]')).toHaveTextContent("Aspirin dozu");
    // The section passed over says what is missing (signed words), and what the patient told is there, to check.
    // The section passed over is marked amber; what was told waits to be checked, the skipped row is named.
    expect(document.querySelector('[data-section="p"]')).toHaveClass("is-gap");
    expect(document.querySelector('[data-detail="p"] [data-row="skipped"]')).toHaveTextContent(`Ağrı şiddeti${st.skipped}`);
    expect(document.querySelector('[data-detail="p"] [data-row="check"]')).toHaveTextContent(`Göğüs ağrısıEvet${st.to_check}`);
    expect(document.querySelector('[data-detail="p"]')).not.toHaveTextContent(/Sırada/);
    // The journey marks the section asked now (blue) and the one passed over with gaps (amber).
    expect([...document.querySelectorAll(".sg-path > li")].map((li) => li.getAttribute("data-state"))).toEqual(["done", "open", "cur", "next"]);
  });

  it("history: answers in order, the off-screen asker named, a correction shown on the answer it corrected", async () => {
    const q = { item_id: "a2", text_tr: "İlacın adını hatırlıyor musunuz?" } as never;
    const msgs: Msg[] = [
      { id: 1, from: "assistant", text: "Bugün sizi buraya ne getirdi?" },
      { id: 2, from: "patient", text: "Başım ağrıyor", via: "voice", noted: "" },
      { id: 3, from: "assistant", text: "Not aldım: Baş ağrısı", silent: true },
      { id: 4, from: "assistant", text: "İlacın adını hatırlıyor musunuz?", question: true },
      { id: 5, from: "patient", text: "Beloc", via: "voice", noted: "Günde iki", card: { label: "İlacın adını hatırlıyor musunuz?", value: "Günde iki", q, corrected: true } },
      { id: 6, from: "patient", text: "Evet, doğru", via: "chip", reply: true },
      { id: 7, from: "patient", text: "günde iki", via: "typed", noted: "Günde iki" },
    ];
    const turns = historyOf(msgs, collected, new Map([[5, "Günde bir"]]), new Map([["a2", "Vela"]]));
    expect(turns.map((t) => [t.id, t.question, t.answer, t.previous, t.editable, t.askedBy, t.section])).toEqual([
      [2, "Bugün sizi buraya ne getirdi?", "Başım ağrıyor", null, false, null, null],
      [5, "İlacın adını hatırlıyor musunuz?", "Günde iki", "Günde bir", true, "Vela", "Şikâyetiniz"],
    ]);
    const edited: number[] = [];
    const view = render(
      <I18nProvider lang="tr">
        <HistoryBody turns={turns} busy={false} onEdit={(id) => edited.push(id)} onClose={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByText("Vela · İlacın adını hatırlıyor musunuz?")).toBeInTheDocument();
    expect(screen.getByText("Günde bir", { selector: "s" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /İlacın adını.*düzelt/ }));
    expect(edited).toEqual([5]);
    expect(screen.getByText("Başım ağrıyor").closest("button")).toBeDisabled();
    view.rerender(
      <I18nProvider lang="tr">
        <HistoryBody turns={turns} busy onEdit={(id) => edited.push(id)} onClose={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByText(/→ Günde iki/).closest("button")).toBeDisabled();
    view.rerender(
      <I18nProvider lang="tr">
        <HistoryBody turns={[]} busy={false} onEdit={() => undefined} onClose={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByText(tr.stage.history.empty)).toBeInTheDocument();
  });

  it("read-along: words light with the share of the line said", () => {
    expect(litWords(8, 0)).toBe(0);
    expect(litWords(8, 0.5)).toBe(4);
    expect(litWords(8, 1)).toBe(8);
    expect(litWords(8, 3)).toBe(8);
    expect(readingMs("Merhaba")).toBe(340 + 7 * 41);
  });
});

describe("Arabic: the layout mirrors", () => {
  it("the stage is right-to-left, with logical insets and the keypad kept left-to-right", async () => {
    started();
    mockApi({ ...(await stateFixture("question_1")), language: "ar" });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await waitFor(() => expect(stage()).not.toBeNull(), { timeout: 9000 });
    await waitFor(() => expect(stage()).toHaveAttribute("dir", "rtl"));
    const root = stage()!;
    expect({ dir: root.getAttribute("dir"), lang: root.getAttribute("lang"), stage: root.dataset.stage, label: root.getAttribute("aria-label") }).toMatchInlineSnapshot(`
      {
        "dir": "rtl",
        "label": "محادثة ما قبل المعاينة مع Viva",
        "lang": "ar",
        "stage": "call",
      }
    `);
    expect(await screen.findByRole("button", { name: DICTS.ar.chat.yes }, { timeout: 9000 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: DICTS.ar.stage.historyOpen })).toBeInTheDocument();
  }, 25_000);

  it("every stage string exists in tr, en, ar and ru", () => {
    const keys = (o: object, p = ""): string[] => Object.entries(o).flatMap(([k, v]) => (v && typeof v === "object" && !Array.isArray(v) ? keys(v as object, `${p}${k}.`) : [`${p}${k}`]));
    const want = keys(tr.stage).sort();
    expect(want.length).toBeGreaterThan(40);
    for (const lang of LANGS) expect(keys(DICTS[lang].stage).sort(), lang).toEqual(want);
    // The translations are their own text, not the Turkish copied over.
    for (const lang of ["en", "ar", "ru"] as const) expect(DICTS[lang].stage.listening).not.toBe(tr.stage.listening);
  });
});

describe("the first screens: T.C. number and the appointment", () => {
  const two = {
    lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
    appointments: [
      { choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null },
      { choice_id: "c2", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Göz Hastalıkları", doctor: "Dr. Örnek Hekim", date: "2026-12-19", time: "14:00", existing: null },
    ],
  };
  const mount = (onVerified = vi.fn()) => {
    render(
      <I18nProvider lang="tr">
        <StageOnboarding presentation={DEFAULT_PRESENTATION} onVerified={onVerified} />
      </I18nProvider>,
    );
    return onVerified;
  };
  const key = async (digits: string) => {
    for (const d of digits) await userEvent.click(screen.getByRole("button", { name: d }));
  };

  it("on-site spec D2: digits from a physical keyboard or a card reader fill the boxes without a tap", async () => {
    const calls = mockApi({}, null, { "/booth/lookup": () => json(two) });
    mount();
    // A reader types fast: eleven digits, a letter it may add (ignored), a Backspace, the digit again, Enter.
    for (const k of [..."1000000014", "x", "7"]) fireEvent.keyDown(window, { key: k });
    expect(screen.getByRole("img", { name: /11\/11/ })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Backspace" });
    expect(screen.getByRole("img", { name: /10\/11/ })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "6" });
    fireEvent.keyDown(window, { key: "Enter" });
    await screen.findByText(tr.stage.onboarding.pick);
    expect(posts(calls, "/booth/lookup")).toEqual([{ tc: "10000000146" }]);
    // The number never reaches the address.
    expect(window.location.href).not.toContain("10000000146");
    // The on-screen pad works beside it (the number step again after "Benim değil" is covered below).
  });

  it("eleven digits, the lookup, a choice between two appointments, the verification screen", async () => {
    const calls = mockApi({}, null, { "/booth/lookup": () => json(two) });
    const done = mount();
    const go = screen.getByRole("button", { name: tr.stage.onboarding.go });
    expect(go).toBeDisabled();
    await key("1000000014");
    // Ten digits: "Devam" says what is missing instead of doing nothing (no lookup is sent).
    await userEvent.click(go);
    expect(await screen.findByRole("alert")).toHaveTextContent(tr.boothErrors.tc.short.title);
    expect(posts(calls, "/booth/lookup")).toEqual([]);
    // "Numarayı düzelt" brings the keypad back with the ten digits kept.
    await userEvent.click(screen.getByRole("button", { name: tr.boothErrors.tc.fix }));
    await key("6");
    // The number in 11 slots (3-3-3-2), its digits shown (decision 9: no masking); a screen reader hears only
    // how many digits are in, as before (the slots are presentational inside role="img").
    expect(screen.getByRole("img", { name: /11\/11/ })).toBeInTheDocument();
    expect(document.querySelectorAll(".sg-tc i")).toHaveLength(11);
    expect(document.querySelector(".sg-tc")!.textContent).toBe("10000000146");
    expect([...document.querySelectorAll(".sg-tc i")].map((c) => c.hasAttribute("data-g"))).toEqual([false, false, false, true, false, false, true, false, false, true, false]);
    // "Numarayı düzelt" drew the keys again: the button of now.
    await userEvent.click(screen.getByRole("button", { name: tr.stage.onboarding.go }));
    await screen.findByText(tr.stage.onboarding.pick);
    expect(posts(calls, "/booth/lookup")).toEqual([{ tc: "10000000146" }]);
    const next = screen.getByRole("button", { name: tr.stage.onboarding.go });
    expect(next).toBeDisabled();
    await userEvent.click(screen.getByRole("radio", { name: /Göz Hastalıkları/ }));
    await userEvent.click(next);
    await screen.findByText(tr.stage.onboarding.found);
    expect(screen.getByText("14:00")).toBeInTheDocument();
    expect(screen.getByText("Deneme Hasta · Kadın · 47 yaş")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: tr.stage.onboarding.mine }));
    expect(done).toHaveBeenCalledWith({ lookupId: two.lookup_id, appointment: expect.objectContaining({ choice_id: "c2" }) }, false);
  });

  it("the colourful Ö stands on the T.C. screen only (never on the appointment pages or in the pre-visit)", async () => {
    mockApi({}, null, { "/booth/lookup": () => json(two) });
    mount();
    const brand = document.querySelector("[data-testid='orb-tc-fill']");
    expect(brand).not.toBeNull();
    expect(brand!.getAttribute("aria-hidden")).toBe("true");
    // No words of its own: the screen reader hears the page as before.
    expect(screen.queryByRole("img", { name: "Önvizit" })).toBeNull();
    await key("10000000146");
    await userEvent.click(screen.getByRole("button", { name: tr.stage.onboarding.go }));
    await screen.findByText(tr.stage.onboarding.pick);
    expect(document.querySelector("[data-testid='orb-tc-fill']")).toBeNull();
  });

  it("'Benim değil' deletes the lookup and returns to the number; refusals are said plainly", async () => {
    let answer: () => Response = () => json({ ...two, appointments: [two.appointments[0]] });
    const calls = mockApi({}, null, { "/reject": () => new Response(null, { status: 204 }), "/booth/lookup": () => answer() });
    mount();
    await key("10000000146");
    await userEvent.click(screen.getByRole("button", { name: tr.stage.onboarding.go }));
    await screen.findByText(tr.stage.onboarding.found);
    await userEvent.click(screen.getByRole("button", { name: tr.stage.onboarding.notMine }));
    await screen.findByText(tr.stage.onboarding.ask);
    expect(calls.some((c) => c.method === "POST" && c.url.endsWith(`/booth/lookup/${two.lookup_id}/reject`))).toBe(true);
    const e = tr.boothErrors.tc;
    for (const [code, status, text] of [["tc_invalid", 422, e.checksum.title], ["lookup_no_result", 404, e.notFound.title]] as const) {
      answer = () => json({ error: { code, message_tr: "x", retryable: false } }, status);
      await key("10000000146");
      await userEvent.click(screen.getByRole("button", { name: tr.stage.onboarding.go }));
      const alert = await screen.findByRole("alert");
      expect(alert).toHaveTextContent(text);
      expect(alert).not.toHaveTextContent(code);
      // The number stays for a correction, masked but for its last two digits.
      expect(screen.getByRole("img", { name: /11\/11/ })).toBeInTheDocument();
      // The screen reader is told its last two digits (signed, owner decision 166).
      expect(screen.getByRole("img", { name: /11\/11/ }).getAttribute("aria-label")).toContain(e.masked("4", "6"));
      expect(document.querySelector(".sg-tc")!.textContent).toBe("46");
      await userEvent.click(within(alert).getByRole("button", { name: e.fix }));
      for (let i = 0; i < 11; i += 1) await userEvent.click(screen.getByRole("button", { name: tr.stage.onboarding.erase }));
    }
  });
});

describe("nothing celebrates when a red-flag fact was told", () => {
  const props = { sessionId: sid, booth, act: async () => true, refresh: async () => undefined, busy: false, mode: "typed" as const, voiceAllowed: false, phrases: null };

  it("the finish: the ring and the check, the owner's lines; adults get real confetti once (owner, 2026-12-26); after a red-flag fact the same words in ink, nothing green, nothing moving", async () => {
    mockApi({}, null, { "/done": () => json({ visit_time: null, location_tr: null }) });
    const state = (await stateFixture("done")) as never;
    const show = (presentation = DEFAULT_PRESENTATION, consents: string[] = [], st: never = state) =>
      render(
        <I18nProvider lang="tr">
          <StageDone {...props} consents={consents as never} state={st} presentation={presentation} />
        </I18nProvider>,
      );
    let view = show();
    expect(screen.getByRole("heading", { name: tr.stage.done.title })).toBeInTheDocument();
    expect(document.querySelector(".sg-fin svg .rg")).not.toBeNull();
    expect(screen.getByText("Anlattıklarınız doktorunuza iletildi.")).toBeInTheDocument();
    expect(screen.getByText("Doktorunuz sizi çağırana kadar bekleme salonunda bekleyebilirsiniz.")).toBeInTheDocument();
    // No research thanks unless a recording was really made; no time or place the server did not send.
    expect(screen.queryByText(tr.stage.done.research)).toBeNull();
    expect(screen.queryByText(new RegExp(tr.done.visitTime))).toBeNull();
    // Nothing moves before the tick has drawn (1.4 s in), so the whole finish stays within 3 s.
    expect(document.querySelector(".sg-cele")).toBeNull();
    const burst = () =>
      waitFor(
        () => {
          const el = document.querySelector(".sg-cele");
          if (!el) throw new Error("no confetti yet");
          return el;
        },
        { timeout: 2500 },
      );
    // Subtle (the default): the lighter confetti burst, once.
    let layer = await burst();
    expect(layer).toHaveAttribute("data-effect", "confetti");
    expect(layer.querySelectorAll("i")).toHaveLength(FINISH_SUBTLE_CONFETTI);
    view.unmount();

    view = show({ ...DEFAULT_PRESENTATION, celebrations: { level: "full" } });
    expect(document.querySelector(".sg-cele")).toBeNull();
    layer = await burst();
    expect(layer).toHaveAttribute("data-effect", "confetti");
    expect(layer).toHaveAttribute("aria-hidden", "true");
    expect(layer.querySelectorAll("i")).toHaveLength(CONFETTI);
    // Under her and under the text: it comes before both in the page.
    expect(layer.compareDocumentPosition(document.querySelector(".sg-viva")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(layer.compareDocumentPosition(document.querySelector(".sg-say")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // Shown once: gone within its time, and it does not come back.
    await waitFor(() => expect(document.querySelector(".sg-cele")).toBeNull(), { timeout: 2500 });
    view.unmount();

    // A child's finish (child mode): no confetti; they keep the light motes.
    view = show({ ...DEFAULT_PRESENTATION, celebrations: { level: "full" } }, [], { ...(state as object), presentation: { ...((state as { presentation?: object }).presentation ?? {}), child_mode: "playful" } } as never);
    layer = await burst();
    expect(layer).toHaveAttribute("data-effect", "motes");
    view.unmount();

    // A visit that reached the RED core: none, though no red-flag fact was stored on this device.
    view = show({ ...DEFAULT_PRESENTATION, celebrations: { level: "full" } }, [], { ...(state as object), red: { title_tr: "x" } } as never);
    await new Promise((r) => setTimeout(r, FINISH_PARTICLES_AT + 400));
    expect(document.querySelector(".sg-cele")).toBeNull();
    expect(document.querySelector(".sg-fin")).toHaveAttribute("data-quiet");
    view.unmount();

    window.sessionStorage.setItem(`onvizit.stage.recorded.${sid}`, "1");
    view = show(DEFAULT_PRESENTATION, ["research"]);
    expect(screen.getByText("Ses kaydınızla araştırmaya katkıda bulunduğunuz için teşekkür ederiz.")).toBeInTheDocument();
    view.unmount();
    // Recorded, but research was not agreed to: no thanks for it.
    view = show(DEFAULT_PRESENTATION, []);
    expect(screen.queryByText(tr.stage.done.research)).toBeNull();
    view.unmount();

    markQuiet(sid);
    show({ ...DEFAULT_PRESENTATION, celebrations: { level: "full" } });
    expect(screen.getByRole("heading", { name: tr.stage.done.title })).toBeInTheDocument();
    expect(screen.getByText(tr.stage.done.sent)).toBeInTheDocument();
    // After a red-flag fact: no confetti, ever (waited past the moment it would start).
    await new Promise((r) => setTimeout(r, FINISH_PARTICLES_AT + 400));
    expect(document.querySelector(".sg-cele")).toBeNull();
    expect(document.querySelector(".sg-fin")).toHaveAttribute("data-quiet");
    expect(document.querySelector(".stg")).toHaveAttribute("data-quiet");
  }, 30_000);

  it("the RED core on the stage: the visit turns quiet, and no word, colour or icon tells the patient why", async () => {
    started();
    mockApi(await stateFixture("red_core"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await line(/alerjiniz var mı/);
    await waitFor(() => expect(window.sessionStorage.getItem(`onvizit.stage.quiet.${sid}`)).toBe("1"));
    expect(stage()).toHaveAttribute("data-quiet");
    // Owner decision 1: red is a column in the database; the stage shows no urgency banner.
    expect(screen.queryByTestId("red-core-banner")).toBeNull();
    expect(screen.queryByText(tr.redCore.banner)).toBeNull();
    expect(document.querySelector(".sg-won svg")).toBeNull();
  }, 20_000);
});
