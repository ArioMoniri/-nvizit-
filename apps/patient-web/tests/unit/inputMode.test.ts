import { describe, expect, it } from "vitest";
import { tr } from "@/i18n/tr";
import type { Question } from "@/lib/schemas";
import { DEFAULT_PRESENTATION, Presentation } from "@/lib/presentation";
import { HEARD_PICK_MS, heardCodes, micOpen, routeHeard, stillCurrent, tcKey, type ShownChoice } from "@/stage/inputMode";
import { COMMIT_PAUSE_MS, initialTurn, turnReducer, type TurnEvent, type TurnSettings, type TurnState } from "@/stage/turn";

/** #429: one input at a time on the stage (voice, the keyboard, a tap), as a pure state model. */

const settings: TurnSettings = { colleagueMode: "off", handoverLine: "", returnLine: "", bargeIn: true };
const run = (events: TurnEvent[], from: TurnState = initialTurn) => events.reduce(turnReducer, from);
const base = { help_tr: null, unit: null, allow_skip: false, allow_unknown: true, tier: "T0", clip_url: null, group_id: null, min: null, max: null } as const;
const yn: Question = { ...base, item_id: "fever", kind: "yes_no", text_tr: "Ateşiniz var mı?", options: [] } as Question;
const single: Question = {
  ...base,
  item_id: "pain_kind",
  kind: "single_choice",
  text_tr: "Ağrı nasıl bir ağrı?",
  options: [
    { code: "pressing", text_tr: "Baskı" },
    { code: "burning", text_tr: "Yanma" },
  ],
} as Question;
const multi: Question = {
  ...base,
  item_id: "assoc",
  kind: "multi_choice",
  text_tr: "Hangileri oluyor?",
  options: [
    { code: "sweat", text_tr: "Terleme" },
    { code: "nausea", text_tr: "Bulantı" },
    { code: "none", text_tr: "Hiçbiri" },
  ],
} as Question;
const shownYn: ShownChoice = { itemId: "fever", kind: "yn", codes: ["yes", "no"], multi: false };
const shownSingle: ShownChoice = { itemId: "pain_kind", kind: "opts", codes: ["pressing", "burning", "unknown"], exclusive: ["unknown"], multi: false };
const shownMulti: ShownChoice = { itemId: "assoc", kind: "opts", codes: ["sweat", "nausea", "none", "unknown"], exclusive: ["unknown"], multi: true };
const heard = (itemId: string, text: string, p = 0.95) => ({ itemId, text, words: text.split(" ").map((w) => ({ w, start_ms: 0, end_ms: 1, p })) });

describe("the turn: the keyboard drops what was being heard", () => {
  it("words heard, then the keyboard: nothing reaches the outbox after the pause, and the floor stays open", () => {
    const heardSt = run([{ type: "expect", on: true }, { type: "heard", text: "evet galiba", at: 0, settings }]);
    expect(heardSt.heard).toBe("evet galiba");
    // Without the drop the pause would send it (the bug: the voice reading went in beside the typed one).
    expect(turnReducer(heardSt, { type: "tick", at: COMMIT_PAUSE_MS + 1 }).outbox).toBe("evet galiba");
    const dropped = run([{ type: "drop" }, { type: "tick", at: COMMIT_PAUSE_MS + 1 }, { type: "tick", at: 10 * COMMIT_PAUSE_MS }], heardSt);
    expect(dropped).toMatchObject({ heard: "", outbox: null, voiced: false, waiting: false, expects: true });
  });

  it("a drop with nothing heard changes nothing; an outbox not yet sent is dropped too", () => {
    const idle = run([{ type: "expect", on: true }]);
    expect(turnReducer(idle, { type: "drop" })).toBe(idle);
    const ready = run([{ type: "heard", text: "hayır", at: 0, settings }, { type: "finish" }], idle);
    expect(ready.outbox).toBe("hayır");
    expect(turnReducer(ready, { type: "drop" }).outbox).toBeNull();
  });
});

describe("the microphone is open only when nothing else is used", () => {
  it("typing, a sheet, the report or the mute key closes it", () => {
    const open = { voiceAllowed: true, muted: false, typing: false, sheet: false, reporting: false };
    expect(micOpen(open)).toBe(true);
    for (const k of ["muted", "typing", "sheet", "reporting"] as const) expect(micOpen({ ...open, [k]: true })).toBe(false);
    expect(micOpen({ ...open, voiceAllowed: false })).toBe(false);
  });
});

describe("a spoken answer to a choice question", () => {
  it("names a visible option: exactly the one the conversation would take", () => {
    expect(heardCodes(yn, shownYn, heard("fever", "evet"), tr, "tr")).toEqual(["yes"]);
    expect(heardCodes(yn, shownYn, heard("fever", "hayır"), tr, "tr")).toEqual(["no"]);
    expect(heardCodes(single, shownSingle, heard("pain_kind", "yanma"), tr, "tr")).toEqual(["burning"]);
    expect(heardCodes(multi, shownMulti, heard("assoc", "terleme ve bulantı"), tr, "tr").sort()).toEqual(["nausea", "sweat"]);
  });

  it("names nothing for a sentence, a question back, a low-confidence word, or another question's tiles", () => {
    expect(heardCodes(single, shownSingle, heard("pain_kind", "biraz yanma gibi ama emin değilim"), tr, "tr")).toEqual([]);
    expect(heardCodes(yn, shownYn, heard("fever", "ne demek"), tr, "tr")).toEqual([]);
    expect(heardCodes(yn, shownYn, heard("fever", "evet", 0.3), tr, "tr")).toEqual([]);
    expect(heardCodes(single, { ...shownSingle, itemId: "other" }, heard("pain_kind", "yanma"), tr, "tr")).toEqual([]);
    expect(heardCodes(single, shownSingle, heard("old_item", "yanma"), tr, "tr")).toEqual([]);
    // Never an option that is not drawn.
    expect(heardCodes(single, { ...shownSingle, codes: ["pressing"] }, heard("pain_kind", "yanma"), tr, "tr")).toEqual([]);
  });

  it("the told-confirm check: a plain yes or no presses Evet or Hayır; a told 'no' takes only the plain yes word", () => {
    const check: ShownChoice = { ...shownYn, check: { absent: false } };
    expect(heardCodes(yn, check, heard("fever", "evet"), tr, "tr")).toEqual(["yes"]);
    expect(heardCodes(yn, check, heard("fever", "hayır"), tr, "tr")).toEqual(["no"]);
    const absent: ShownChoice = { ...shownYn, check: { absent: true } };
    expect(heardCodes(yn, absent, heard("fever", "aynen öyle"), tr, "tr")).toEqual([]);
    expect(heardCodes(yn, absent, heard("fever", "evet"), tr, "tr")).toEqual(["yes"]);
  });

  it("with 'what we heard' off: shown pressed then sent; a multi-choice tick waits for İleri", () => {
    expect(routeHeard({ dock: "opts", shown: shownSingle, codes: ["burning"], confirmHeard: false, offer: false })).toEqual({ to: "pick", codes: ["burning"] });
    expect(routeHeard({ dock: "yn", shown: shownYn, codes: ["yes"], confirmHeard: false, offer: false })).toEqual({ to: "pick", codes: ["yes"] });
    expect(routeHeard({ dock: "opts", shown: shownMulti, codes: ["sweat"], confirmHeard: false, offer: false })).toEqual({ to: "tick", codes: ["sweat"] });
    // An exclusive option alone answers a multi-choice (as its tap does).
    expect(routeHeard({ dock: "opts", shown: shownMulti, codes: ["unknown"], confirmHeard: false, offer: false })).toEqual({ to: "pick", codes: ["unknown"] });
    expect(routeHeard({ dock: "opts", shown: shownSingle, codes: [], confirmHeard: false, offer: false })).toEqual({ to: "send" });
    // The answer keys offered beside the field (r25 U1): the words go on, as before.
    expect(routeHeard({ dock: "opts", shown: shownSingle, codes: ["burning"], confirmHeard: true, offer: true })).toEqual({ to: "pick", codes: ["burning"] });
  });

  it("with 'what we heard' on (RB-67): nothing is sent; the field stands under the options, the named one pressed", () => {
    expect(routeHeard({ dock: "opts", shown: shownSingle, codes: ["burning"], confirmHeard: true, offer: false })).toEqual({ to: "field", withOptions: true, codes: ["burning"] });
    expect(routeHeard({ dock: "yn", shown: shownYn, codes: ["no"], confirmHeard: true, offer: false })).toEqual({ to: "field", withOptions: true, codes: ["no"] });
    expect(routeHeard({ dock: "opts", shown: shownSingle, codes: [], confirmHeard: true, offer: false })).toEqual({ to: "field", withOptions: true, codes: [] });
    // A multi-choice tick is already a check: it waits for İleri.
    expect(routeHeard({ dock: "opts", shown: shownMulti, codes: ["sweat", "nausea"], confirmHeard: true, offer: false })).toEqual({ to: "tick", codes: ["sweat", "nausea"] });
  });

  it("the patient's own words keep RB-67's field; a card or keys of their own keep it under them (decision 127)", () => {
    expect(routeHeard({ dock: "listen", shown: null, codes: [], confirmHeard: true, offer: false })).toEqual({ to: "field", withOptions: false, codes: [] });
    expect(routeHeard({ dock: "listen", shown: null, codes: [], confirmHeard: true, offer: true })).toEqual({ to: "send" });
    expect(routeHeard({ dock: "listen", shown: null, codes: [], confirmHeard: false, offer: false })).toEqual({ to: "send" });
    expect(routeHeard({ dock: "card", shown: null, codes: [], confirmHeard: true, offer: false })).toEqual({ to: "field", withOptions: true, codes: [] });
    expect(routeHeard({ dock: "keys", shown: null, codes: [], confirmHeard: true, offer: false })).toEqual({ to: "field", withOptions: true, codes: [] });
    expect(routeHeard({ dock: "card", shown: null, codes: [], confirmHeard: false, offer: false })).toEqual({ to: "send" });
    expect(routeHeard({ dock: "none", shown: null, codes: [], confirmHeard: true, offer: false })).toEqual({ to: "field", withOptions: false, codes: [] });
    // Tiles drawn for another dock form are never pressed by voice.
    expect(routeHeard({ dock: "card", shown: shownSingle, codes: ["burning"], confirmHeard: false, offer: false })).toEqual({ to: "send" });
  });

  it("a reading kept for a question is used only while it is the one on screen", () => {
    expect(stillCurrent({ itemId: "fever" }, "fever")).toBe(true);
    expect(stillCurrent({ itemId: "fever" }, "pain_kind")).toBe(false);
    expect(stillCurrent(null, "fever")).toBe(false);
  });
});

describe("the T.C. number from a physical keyboard", () => {
  const key = (k: string, more: Record<string, unknown> = {}) => ({ key: k, ...more });
  it("digits type up to eleven, Backspace erases, Enter goes as the on-screen go key does", () => {
    expect(tcKey(key("5"), "", 11)).toEqual({ digits: "5", go: false });
    expect(tcKey(key("٣"), "12", 11)).toEqual({ digits: "123", go: false });
    expect(tcKey(key("9"), "12345678901", 11)).toEqual({ digits: "12345678901", go: false });
    expect(tcKey(key("Backspace"), "123", 11)).toEqual({ digits: "12", go: false });
    // A short number goes too: the screen says it is short (tc.short) without a lookup, as the go key does.
    expect(tcKey(key("Enter"), "123", 11)).toEqual({ digits: "123", go: true });
    // Nothing typed: nothing to send (the go key is disabled then).
    expect(tcKey(key("Enter"), "", 11)).toEqual({ digits: "", go: false });
    expect(tcKey(key("Enter"), "12345678901", 11)).toEqual({ digits: "12345678901", go: true });
  });
  it("leaves other keys, shortcuts and fields alone", () => {
    expect(tcKey(key("a"), "", 11)).toBeNull();
    expect(tcKey(key("1", { ctrlKey: true }), "", 11)).toBeNull();
    expect(tcKey(key("1", { target: { tagName: "select" } as unknown as EventTarget }), "", 11)).toBeNull();
    expect(tcKey(key("1", { isComposing: true }), "", 11)).toBeNull();
    // A keypad key reached with Tab keeps Enter: it presses that key.
    expect(tcKey(key("Enter", { target: { tagName: "BUTTON" } as unknown as EventTarget }), "12345678901", 11)).toBeNull();
    expect(tcKey(key("7", { target: { tagName: "BUTTON" } as unknown as EventTarget }), "", 11)).toEqual({ digits: "7", go: false });
  });
});

describe("voice.heard_pick_ms (owner decision 208)", () => {
  it("1.5 s by default; the panel's value within 500–5000 ms, else the default", () => {
    expect(HEARD_PICK_MS).toBe(1500);
    expect(DEFAULT_PRESENTATION.voice.heard_pick_ms).toBe(1500);
    expect(Presentation.parse({ voice: { heard_pick_ms: 2500 } }).voice.heard_pick_ms).toBe(2500);
    expect(Presentation.parse({ voice: { heard_pick_ms: 100 } }).voice.heard_pick_ms).toBe(1500);
    expect(Presentation.parse({ voice: { heard_pick_ms: 9000 } }).voice.heard_pick_ms).toBe(1500);
  });
});
