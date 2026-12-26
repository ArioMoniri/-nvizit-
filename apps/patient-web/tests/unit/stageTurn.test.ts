import { describe, expect, it } from "vitest";
import {
  BARGE_LEVEL,
  COMMIT_PAUSE_MS,
  RESUME_MAX_MS,
  STORY_PAUSE_MS,
  VOICE_FRAMES,
  VOICE_LEVEL,
  currentStep,
  initialTurn,
  isEcho,
  phaseOf,
  plan,
  shownStep,
  turnReducer,
  velaIntroAt,
  type Line,
  type TurnEvent,
  type TurnSettings,
  type TurnState,
} from "@/stage/turn";

// Viva's lines carry their lip-synced videos (hotfix 1.0.0a: a line of hers without one is Vela's, tested below).
const settings: TurnSettings = { colleagueMode: "voice_only", handoverLine: "Meslektaşımın size bir sorusu var.", returnLine: "Teşekkürler, not aldım. Devam edelim.", handoverVideo: "/media/mascot/lines/h.mp4", returnVideo: "/media/mascot/lines/r.mp4", bargeIn: true };
const run = (events: TurnEvent[], from: TurnState = initialTurn) => events.reduce(turnReducer, from);
const signed: Line = { id: 1, text: "Her gün kullandığınız bir ilaç var mı?", question: true, source: "signed", video: "/media/mascot/lines/s.mp4" };
const lead: Line = { id: 2, text: "Şimdi birkaç kısa soru soracağım.", source: "signed", video: "/media/mascot/lines/l.mp4" };
const followup: Line = { id: 3, text: "İlacın adını hatırlıyor musunuz?", question: true, source: "followup" };
const kinds = (st: TurnState) => st.steps.map((s) => (s.kind === "say" ? `${s.by}:${s.role}` : s.kind));
/** Finish every step of the script, as the voice and the clips would. */
const through = (st: TurnState) => {
  let s = st;
  while (s.at < s.steps.length) s = turnReducer(s, { type: "stepDone", at: s.at });
  return s;
};
const loud = (level: number, at = 0): TurnEvent[] => Array.from({ length: VOICE_FRAMES }, (_, i) => ({ type: "level", level, at: at + i * 60, settings }));

describe("voice turn: the script", () => {
  it("she glances at her notes before the question she asks herself, not before a lead-in", () => {
    const st = run([{ type: "lines", lines: [lead, signed], settings }]);
    expect(kinds(st)).toEqual(["host:line", "check", "host:line"]);
    expect(phaseOf(st)).toBe("speaking");
    expect(shownStep(st)?.line.text).toBe(lead.text);
  });

  it("a follow-up is asked by the colleague: hand-over line, look away, his line, look back", () => {
    const st = run([{ type: "lines", lines: [followup], settings }]);
    expect(kinds(st)).toEqual(["host:handover", "lookaway", "colleague:line", "lookback"]);
    const first = currentStep(st);
    expect(first?.kind === "say" && first.line.text).toBe(settings.handoverLine);
    let s = turnReducer(st, { type: "stepDone", at: 0 });
    expect(phaseOf(s)).toBe("lookaway");
    // While she turns, her hand-over line stays on screen; nothing of his shows before he speaks.
    expect(shownStep(s)?.role).toBe("handover");
    s = turnReducer(s, { type: "stepDone", at: 1 });
    expect(phaseOf(s)).toBe("colleague");
    expect(shownStep(s)?.by).toBe("colleague");
    s = turnReducer(s, { type: "stepDone", at: 2 });
    expect(phaseOf(s)).toBe("lookback");
  });

  it("after his question the host says the return line before she goes on, once", () => {
    let st = through(run([{ type: "lines", lines: [followup], settings }]));
    st = run([{ type: "sent" }, { type: "lines", lines: [signed], settings }], st);
    expect(kinds(st)).toEqual(["host:return", "check", "host:line"]);
    const ret = currentStep(st);
    expect(ret?.kind === "say" && ret.line.text).toBe(settings.returnLine);
    st = run([{ type: "sent" }, { type: "lines", lines: [lead], settings }], through(st));
    expect(kinds(st)).toEqual(["host:line"]);
  });

  it("colleague off: the host asks the follow-up herself, with no hand-over and no return line", () => {
    const off = { ...settings, colleagueMode: "off" as const };
    let st = run([{ type: "lines", lines: [followup], settings: off }]);
    expect(kinds(st)).toEqual(["check", "host:line"]);
    st = run([{ type: "sent" }, { type: "lines", lines: [signed], settings: off }], through(st));
    expect(kinds(st)).toEqual(["check", "host:line"]);
  });

  it("video mode keeps the same script (the view shows him instead of the off-frame look)", () => {
    const { steps } = plan([followup], { ...settings, colleagueMode: "video" }, false, -1);
    expect(steps.map((s) => s.kind)).toEqual(["say", "lookaway", "say", "lookback"]);
  });

  it("the stage's own lines get ids that never collide with the conversation's", () => {
    const st = run([{ type: "lines", lines: [followup], settings }]);
    const own = st.steps.flatMap((s) => (s.kind === "say" && s.role !== "line" ? [s.line.id] : []));
    expect(own.every((id) => id < 0)).toBe(true);
  });

  it("a stale step report changes nothing; new lines replace what was still to be said", () => {
    const st = run([{ type: "lines", lines: [lead, signed], settings }]);
    expect(turnReducer(st, { type: "stepDone", at: 2 })).toBe(st);
    const next = turnReducer(st, { type: "lines", lines: [followup], settings });
    expect(next.at).toBe(0);
    expect(next.steps).toHaveLength(4);
  });
});

describe("voice turn: always listening, barge-in", () => {
  const asking = () => run([{ type: "expect", on: true }, { type: "lines", lines: [signed], settings }, { type: "stepDone", at: 0 }]);

  it("when the script is done the patient has the floor, with no button to press", () => {
    const st = through(asking());
    expect(phaseOf(st)).toBe("listening");
    expect(phaseOf(run(loud(VOICE_LEVEL + 0.05), st))).toBe("hearing");
  });

  it("the patient's voice cuts her line at once; it is not replayed", () => {
    const st = asking();
    expect(phaseOf(st)).toBe("speaking");
    const cut = run(loud(BARGE_LEVEL + 0.1), st);
    expect(cut.interrupted).toBe(true);
    expect(cut.at).toBe(cut.steps.length);
    expect(phaseOf(cut)).toBe("hearing");
  });

  it("a level that is speech in a quiet room is not a barge-in while she speaks", () => {
    const st = run(loud((VOICE_LEVEL + BARGE_LEVEL) / 2), asking());
    expect(st.interrupted).toBe(false);
    expect(phaseOf(st)).toBe("speaking");
  });

  it("her own voice in the microphone is not the patient: an echo of her line is ignored", () => {
    expect(isEcho("kullandığınız bir ilaç", signed.text)).toBe(true);
    expect(isEcho("İlaç var mı", signed.text)).toBe(true);
    expect(isEcho("evet tansiyon ilacı", signed.text)).toBe(false);
    const st = asking();
    expect(turnReducer(st, { type: "heard", text: "her gün kullandığınız", at: 10, settings })).toBe(st);
    const cut = turnReducer(st, { type: "heard", text: "evet var", at: 10, settings });
    expect(cut.interrupted).toBe(true);
    expect(cut.heard).toBe("evet var");
  });

  it("a touch cuts her line too", () => {
    const cut = turnReducer(asking(), { type: "tap", settings });
    expect(cut.interrupted).toBe(true);
    expect(phaseOf(cut)).toBe("listening");
  });

  it("with barge-in switched off she finishes her line", () => {
    const off = { ...settings, bargeIn: false };
    let st = asking();
    st = run(Array.from({ length: VOICE_FRAMES }, (_, i) => ({ type: "level" as const, level: 0.9, at: i * 60, settings: off })), st);
    st = turnReducer(st, { type: "heard", text: "evet var", at: 300, settings: off });
    st = turnReducer(st, { type: "tap", settings: off });
    expect(st.interrupted).toBe(false);
    expect(phaseOf(st)).toBe("speaking");
  });

  it("cutting the colleague still owes the return line", () => {
    let st = run([{ type: "expect", on: true }, { type: "lines", lines: [followup], settings }, { type: "stepDone", at: 0 }, { type: "stepDone", at: 1 }]);
    st = turnReducer(st, { type: "heard", text: "beloc elli", at: 5, settings });
    expect(st.interrupted).toBe(true);
    st = run([{ type: "sent" }, { type: "lines", lines: [signed], settings }], st);
    expect(kinds(st)[0]).toBe("host:return");
  });

  it("spoken words are sent after a pause, the open story after a longer one, never mid-speech", () => {
    let st = through(asking());
    st = turnReducer(st, { type: "heard", text: "evet tansiyon için", at: 1000, settings });
    expect(turnReducer(st, { type: "tick", at: 1000 + COMMIT_PAUSE_MS - 1 }).outbox).toBeNull();
    expect(turnReducer(st, { type: "tick", at: 1000 + COMMIT_PAUSE_MS, story: true }).outbox).toBeNull();
    expect(turnReducer(st, { type: "tick", at: 1000 + STORY_PAUSE_MS, story: true }).outbox).toBe("evet tansiyon için");
    const speaking = run(loud(0.5, 2000), st);
    expect(turnReducer(speaking, { type: "tick", at: 9000 }).outbox).toBeNull();
    const sent = turnReducer(st, { type: "tick", at: 1000 + COMMIT_PAUSE_MS });
    expect(sent.outbox).toBe("evet tansiyon için");
    expect(turnReducer(sent, { type: "tick", at: 99_999 })).toBe(sent);
  });

  it("'Bitirdim' sends at once; sending clears the floor until the server answers", () => {
    let st = through(asking());
    expect(turnReducer(st, { type: "finish" }).outbox).toBeNull();
    st = run([{ type: "heard", text: "yüz miligram", at: 5, settings }, { type: "finish" }], st);
    expect(st.outbox).toBe("yüz miligram");
    st = turnReducer(st, { type: "sent" });
    expect(st).toMatchObject({ outbox: null, heard: "", waiting: true });
    expect(phaseOf(st)).toBe("thinking");
    expect(turnReducer(st, { type: "heard", text: "bir şey daha", at: 9, settings })).toBe(st);
    expect(phaseOf(turnReducer(st, { type: "settled" }))).toBe("listening");
  });

  it("muted for privacy: nothing is heard, nothing is sent", () => {
    let st = turnReducer(through(asking()), { type: "mute", on: true });
    expect(phaseOf(st)).toBe("idle");
    st = run([...loud(0.9), { type: "heard", text: "evet", at: 5, settings }, { type: "tick", at: 99_999 }], st);
    expect(st).toMatchObject({ heard: "", voiced: false, outbox: null });
    expect(phaseOf(turnReducer(st, { type: "mute", on: false }))).toBe("listening");
  });

  it("nothing is asked: a loud room is not a turn", () => {
    const st = run(loud(0.9), run([{ type: "expect", on: false }]));
    expect(phaseOf(st)).toBe("idle");
  });
});

describe("voice turn: who speaks (owner decisions 103, 104)", () => {
  const vela: Line = { ...followup, speaker: "vela", video: "/media/mascot/lines/x.mp4" };
  it("Vela asks from off screen: the hand-over, the turn toward her voice, her line with no lip-sync, the turn back", () => {
    const st = run([{ type: "lines", lines: [vela], settings }]);
    expect(kinds(st)).toEqual(["host:handover", "lookaway", "vela:line", "lookback"]);
    const said = st.steps[2]!;
    expect(said.kind === "say" && said.line.video).toBeNull();
    const at = turnReducer(turnReducer(st, { type: "stepDone", at: 0 }), { type: "stepDone", at: 1 });
    expect(phaseOf(at)).toBe("colleague");
  });
  it("Vela asks even with the colleague switched off (no hand-over then); the host never voices her line", () => {
    const st = run([{ type: "lines", lines: [vela], settings: { ...settings, colleagueMode: "off" } }]);
    expect(kinds(st)).toEqual(["lookaway", "vela:line", "lookback"]);
  });
  it("a signed question the api gave to Vela is hers; Viva's own question stays Viva's", () => {
    const st = run([{ type: "lines", lines: [lead, { ...signed, speaker: "vela" }], settings }]);
    expect(kinds(st)).toEqual(["host:line", "host:handover", "lookaway", "vela:line", "lookback"]);
    expect(kinds(run([{ type: "lines", lines: [{ ...signed, speaker: "viva" }], settings }]))).toEqual(["check", "host:line"]);
  });
  it("a line of Vela that asks nothing is said off screen with no hand-over", () => {
    expect(kinds(run([{ type: "lines", lines: [{ ...lead, speaker: "vela" }], settings }]))).toEqual(["vela:line"]);
  });
  it("the host owes the return line after Vela asked", () => {
    const st = through(run([{ type: "lines", lines: [vela], settings }]));
    expect(st.owesReturn).toBe(true);
    expect(kinds(run([{ type: "lines", lines: [signed], settings }], st))).toEqual(["host:return", "check", "host:line"]);
  });
});

describe("hotfix 1.0.0a: Viva speaks only in a real lip-synced video", () => {
  it("a line of hers without a video (or with a stale one) is Vela's, voice only, never Viva's clip", () => {
    const bare: Line = { id: 7, text: "Şimdi birkaç kısa soru soracağım.", source: "signed", clip: "/api/v1/clips/aa.mp3" };
    const stale: Line = { ...lead, id: 8, listen: true };
    const lip: TurnSettings = { ...settings, lipOnly: true };
    const st = run([{ type: "lines", lines: [bare, stale, signed], settings: lip }]);
    expect(kinds(st)).toEqual(["vela:line", "vela:line", "check", "host:line"]);
    const said = st.steps.flatMap((x) => (x.kind === "say" ? [x.line] : []));
    expect(said[0]).toMatchObject({ video: null, clip: null });
    expect(said[1]).toMatchObject({ video: null, clip: null });
    expect(said[2]?.video).toBe(signed.video);
    // No figure on screen (clips or the mascot off): her lines keep her voice.
    expect(kinds(run([{ type: "lines", lines: [bare], settings }]))).toEqual(["host:line"]);
  });

  it("owner (1.0.0a): Viva's own opening lines without a video stay hers, her voice over her listening video", () => {
    const lip: TurnSettings = { ...settings, lipOnly: true };
    const intro: Line = { id: -1000, text: "Merhaba, ben Viva.", source: "signed", clip: "/api/v1/clips/bb.mp3", video: null, intro: true };
    const st = run([{ type: "lines", lines: [intro], settings: lip }]);
    expect(kinds(st)).toEqual(["host:line"]);
    const said = st.steps[0]!.kind === "say" ? st.steps[0]!.line : null;
    expect(said).toMatchObject({ clip: intro.clip, video: null });
    expect(said?.hostLine).toBeUndefined();
    // Nothing of Vela's in it: no introduction of hers is owed for it.
    expect(velaIntroAt([intro], lip, false)).toBe(-1);
    // Any other line of hers with no video is still Vela's.
    expect(kinds(run([{ type: "lines", lines: [{ ...intro, intro: undefined }], settings: lip }]))).toEqual(["vela:line"]);
  });

  it("the hand-over and return lines without their videos are Vela's too", () => {
    const plain: TurnSettings = { ...settings, handoverVideo: null, returnVideo: null, lipOnly: true };
    const st = run([{ type: "lines", lines: [followup], settings: plain }]);
    expect(kinds(st)).toEqual(["vela:handover", "lookaway", "colleague:line", "lookback"]);
  });

  it("3f.2: Vela's introduction comes before a return or hand-over line that is hers now", () => {
    const lip: TurnSettings = { ...settings, lipOnly: true, returnVideo: null, handoverVideo: null };
    // A return owed and no video of it: before everything, and planned before the return line.
    expect(velaIntroAt([signed], lip, true)).toBe(0);
    const meet: Line = { id: -2000, text: "Ben Vela.", source: "side", speaker: "vela", meet: true };
    const st = turnReducer({ ...initialTurn, owesReturn: true }, { type: "lines", lines: [meet, signed], settings: lip });
    expect(kinds(st).slice(0, 2)).toEqual(["vela:line", "vela:return"]);
    expect(st.steps[0]!.kind === "say" && st.steps[0]!.line.text).toBe("Ben Vela.");
    // A hand-over without its video: before the colleague's question.
    expect(velaIntroAt([signed, followup], lip, false)).toBe(1);
    // Everything of Viva's has its video: nothing of Vela's, no introduction.
    expect(velaIntroAt([signed, followup], settings, false)).toBe(-1);
  });
});

describe("v1.0.1: a stray press is followed by her question once (owner, C-MED)", () => {
  // Her question in progress, then a press that is no answer (empty space, a finger slid off, a voided tap).
  const pressed = () => {
    let st = run([{ type: "expect", on: true }, { type: "lines", lines: [lead, signed], settings }]);
    while (!(currentStep(st)?.kind === "say" && (currentStep(st) as { line: Line }).line.question)) st = turnReducer(st, { type: "stepDone", at: st.at });
    st = turnReducer(st, { type: "tap", settings, press: true });
    expect(phaseOf(st)).toBe("listening");
    return turnReducer(st, { type: "tick", at: 1000 }); // the tick that starts its clock
  };
  const asksAgain = (st: TurnState) => phaseOf(st) === "speaking" && (currentStep(st) as { line?: Line } | undefined)?.line?.text === signed.text;

  it("nothing for 4 s: her question is said again, once", () => {
    let st = pressed();
    st = turnReducer(st, { type: "tick", at: 1000 + RESUME_MAX_MS - 1 });
    expect(asksAgain(st)).toBe(false);
    st = turnReducer(st, { type: "tick", at: 1000 + RESUME_MAX_MS });
    expect(asksAgain(st)).toBe(true);
    expect(st.wordsOnly).toBe(true); // a sound with no words never cuts the repeat
    // A second stray press over the repeat cuts it, and nothing is said again (once per question).
    st = turnReducer(st, { type: "tap", settings, press: true });
    st = run([{ type: "tick", at: 9000 }, { type: "tick", at: 9000 + RESUME_MAX_MS * 3 }], st);
    expect(phaseOf(st)).toBe("listening");
  });

  it("a new question may be said again after a stray press too", () => {
    let st = run([{ type: "tick", at: 1000 + RESUME_MAX_MS }], pressed());
    expect(asksAgain(st)).toBe(true);
    st = run([{ type: "lines", lines: [signed], settings }], st);
    while (!(currentStep(st)?.kind === "say")) st = turnReducer(st, { type: "stepDone", at: st.at });
    st = turnReducer(st, { type: "tap", settings, press: true });
    st = run([{ type: "tick", at: 20_000 }, { type: "tick", at: 20_000 + RESUME_MAX_MS }], st);
    expect(asksAgain(st)).toBe(true);
  });

  const cancels: [string, TurnEvent[]][] = [
    ["an answer (tapped, typed or spoken)", [{ type: "sent", tapped: true }]],
    ["words heard", [{ type: "heard", text: "evet", at: 1500, settings }]],
    ["the patient's voice", loud(0.9, 1500)],
    ["the keyboard or typing (a tap that is not a press)", [{ type: "tap", settings }]],
    ["the keyboard taking what was heard", [{ type: "drop" }]],
    ["a control the press used (a tick, a stepper)", [{ type: "pressUsed" }]],
  ];
  for (const [what, events] of cancels) {
    it(`never after ${what}`, () => {
      let st = run(events, pressed());
      st = run([{ type: "tick", at: 1000 + RESUME_MAX_MS }, { type: "tick", at: 1000 + RESUME_MAX_MS * 3 }], st);
      expect(asksAgain(st)).toBe(false);
    });
  }

  // C-MED: a pending re-ask never says an old question on a new screen.
  const next: Line = { id: 9, text: "Ateşiniz var mı?", question: true, source: "signed", video: "/media/mascot/lines/n.mp4" };
  const resumePreface: Line = { id: 10, text: "Kaldığımız yerden devam edelim.", source: "signed", video: "/media/mascot/lines/k.mp4" };
  const saysOld = (st: TurnState) => st.steps.some((x, i) => i >= st.at && x.kind === "say" && x.line.text === signed.text);
  const changes: [string, (st: TurnState) => TurnState][] = [
    ["an answer, then the next question", (st) => run([{ type: "sent", tapped: true }, { type: "lines", lines: [next], settings }], st)],
    ["advance: new lines", (st) => run([{ type: "lines", lines: [next], settings }], st)],
    ["resume: her resume preface and the question the server gives", (st) => run([{ type: "lines", lines: [resumePreface, next], settings }], st)],
    ["reset: a new turn (the booth reloaded or reset)", () => run([{ type: "expect", on: true }, { type: "lines", lines: [next], settings }], initialTurn)],
  ];
  for (const [what, change] of changes) {
    it(`a stray press is forgotten when the question changes (${what}): no old question, the new one not repeated`, () => {
      let st = change(pressed());
      expect(st.pressAt ?? null).toBeNull();
      st = through(st);
      const done = st.at;
      st = run([{ type: "tick", at: 1000 + RESUME_MAX_MS }, { type: "tick", at: 1000 + RESUME_MAX_MS * 3 }], st);
      expect(st.at).toBe(done); // nothing said again
      expect(saysOld(st)).toBe(false);
      expect(phaseOf(st)).toBe("listening");
    });
  }

  it("a press while she is not speaking is not followed by her question", () => {
    let st = through(run([{ type: "expect", on: true }, { type: "lines", lines: [signed], settings }]));
    st = turnReducer(st, { type: "tap", settings, press: true });
    st = run([{ type: "tick", at: 1000 }, { type: "tick", at: 1000 + RESUME_MAX_MS }], st);
    expect(phaseOf(st)).toBe("listening");
  });
});
