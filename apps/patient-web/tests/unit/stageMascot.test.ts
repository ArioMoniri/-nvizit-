import { describe, expect, it } from "vitest";
import { existsSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { HOST_CLIPS, MANIFEST, PEN_THIN, colleagueFrame, frame, initialMascot, mascotReducer, penGate, penPassLevel, type MascotEvent, type MascotSettings, type MascotState } from "@/stage/mascot";
import type { Phase } from "@/stage/turn";

const settings: MascotSettings = { clips: true, penSound: true, penVolume: 0.15, rate: 1.2 };
const run = (events: MascotEvent[], from: MascotState = initialMascot) => events.reduce(mascotReducer, from);
const turn = (phase: Phase, lip?: string | null): MascotEvent => ({ type: "turn", phase, lip });

describe("mascot state machine", () => {
  it("follows the turn: looks up to listen, writes while the patient speaks, speaks, checks her notes", () => {
    const seq: [Phase, string, string][] = [
      ["listening", "look_up", "idle"],
      ["hearing", "listening_notes", "notes"],
      ["thinking", "checking_notes", "check"],
      ["speaking", "speaking", "speaking"],
      ["checking", "checking_notes", "check"],
      ["idle", "idle", "idle"],
    ];
    let st = initialMascot;
    for (const [phase, state, clip] of seq) {
      st = mascotReducer(st, turn(phase));
      expect(st.playing).toBe(state);
      expect(frame(st, settings).clip).toBe(clip);
    }
  });

  it("the colleague speaks: she turns away, holds, and turns back before anything else", () => {
    let st = run([turn("speaking"), turn("lookaway")]);
    expect(st.playing).toBe("lookaway");
    st = mascotReducer(st, turn("colleague"));
    expect(st.playing).toBe("lookaway"); // the turn finishes first
    st = mascotReducer(st, { type: "ended" });
    expect(st.playing).toBe("hold");
    expect(frame(st, settings)).toMatchObject({ clip: "hold", loop: true, rate: 1 });
    // The patient answers: never straight out of the off-frame look.
    st = mascotReducer(st, turn("hearing"));
    expect(st.playing).toBe("lookback");
    expect(frame(st, settings)).toMatchObject({ clip: "lookback", loop: false, from: 1.4, rate: 1.2 });
    st = mascotReducer(st, { type: "ended" });
    expect(st.playing).toBe("listening_notes");
  });

  it("asked to hold with no look-away step, she still turns first", () => {
    expect(run([turn("colleague")]).playing).toBe("lookaway");
  });

  it("the look back alone ends with her looking up; a glance at her notes ends the same way", () => {
    expect(run([turn("lookaway"), { type: "ended" }, turn("lookback"), { type: "ended" }]).playing).toBe("look_up");
    expect(run([turn("thinking"), { type: "ended" }]).playing).toBe("look_up");
  });

  it("speech and head turns play at the speaking rate; waiting and writing loops keep natural speed", () => {
    expect(frame(run([turn("speaking")]), settings).rate).toBe(1.2);
    expect(frame(run([turn("hearing")]), settings).rate).toBe(1);
    expect(frame(run([turn("listening")]), settings).rate).toBe(1);
    expect(frame(run([turn("checking")]), settings)).toMatchObject({ rate: 1.2, from: 0.3, loop: false });
  });

  it("a lip-synced video is used for the line it belongs to, then the generic loop; never for another state", () => {
    const lip = "/media/mascot/speaking/q-onset.mp4";
    let st = run([turn("speaking", lip)]);
    expect(frame(st, settings)).toMatchObject({ src: lip, loop: false, volume: 0, rate: 1.2 });
    st = mascotReducer(st, { type: "ended" });
    expect(frame(st, settings)).toMatchObject({ clip: "speaking", src: MANIFEST.clips.speaking.file, loop: true });
    expect(run([turn("hearing", lip)]).lip).toBeNull();
    // A lip clip that will not play: the generic loop, not a broken video.
    st = run([turn("speaking", lip), { type: "failed", clip: lip }]);
    expect(frame(st, settings).src).toBe(MANIFEST.clips.speaking.file);
  });

  it("clips switched off, or a clip that failed: the still image, never a video", () => {
    const off = frame(run([turn("speaking")]), { ...settings, clips: false });
    expect(off).toMatchObject({ clip: null, src: null, still: MANIFEST.still.host });
    const st = run([turn("hearing"), { type: "failed", clip: "notes" }]);
    expect(frame(st, settings)).toMatchObject({ clip: null, src: null, volume: 0 });
    // Only that clip: the others still play.
    expect(frame(mascotReducer(st, turn("speaking")), settings).clip).toBe("speaking");
    expect(mascotReducer(st, { type: "failed", clip: "notes" })).toBe(st);
  });
});

describe("pen sound", () => {
  it("is heard only while she writes, at the volume of the setting", () => {
    expect(frame(run([turn("hearing")]), settings).volume).toBeCloseTo(0.15);
    for (const phase of ["speaking", "listening", "checking", "lookaway", "idle", "thinking"] as Phase[]) expect(frame(run([turn(phase)]), settings).volume).toBe(0);
    expect(frame(run([turn("hearing")]), { ...settings, penVolume: 0.4 }).volume).toBeCloseTo(0.4);
    expect(frame(run([turn("hearing")]), { ...settings, penVolume: 7 }).volume).toBe(1);
    expect(frame(run([turn("hearing")]), { ...settings, penSound: false }).volume).toBe(0);
  });

  it("is gated to the hand movement: silent between the strokes of the clip", () => {
    const notes = MANIFEST.clips.notes;
    expect(notes.sound?.writing).toEqual([[1.28, 2.88], [3.08, 4.72]]);
    expect(penGate(notes, 0.5)).toBe(0);
    expect(penGate(notes, 2)).toBe(1);
    expect(penGate(notes, 3)).toBe(0);
    expect(penGate(notes, 4)).toBe(1);
    expect(penGate(notes, 5.5)).toBe(0);
    expect(penGate(MANIFEST.clips.idle, 2)).toBe(0);
  });

  it("thins over a long answer: full, silent, softer, then silent and softer in turn; a new answer starts full", () => {
    expect([0, 1, 2, 3, 4, 5].map(penPassLevel)).toEqual([1, 0, 0.7, 0, 0.7, 0]);
    expect(PEN_THIN[0]).toBe(1);
    let st = run([turn("hearing"), { type: "wrapped" }]);
    expect(frame(st, settings).volume).toBe(0);
    st = mascotReducer(st, { type: "wrapped" });
    expect(frame(st, settings).volume).toBeCloseTo(0.105);
    st = run([turn("speaking"), turn("hearing")], st);
    expect(st.pass).toBe(0);
    // A wrap of another loop is not a pass of the pen.
    expect(run([turn("listening"), { type: "wrapped" }]).pass).toBe(0);
  });
});

describe("clip manifest", () => {
  it("names a bundled file with its length and loop points for every state, and the stills", () => {
    const pub = resolve(__dirname, "../../public");
    for (const [key, c] of Object.entries(MANIFEST.clips)) {
      expect(existsSync(pub + c.file), key).toBe(true);
      expect(c.duration, key).toBeGreaterThan(1);
      if (c.loop) expect(c.loop[1], key).toBeLessThanOrEqual(c.duration);
      else expect(c.from ?? 0, key).toBeLessThan(c.duration);
    }
    expect(existsSync(pub + MANIFEST.still.host)).toBe(true);
    expect(existsSync(pub + MANIFEST.still.colleague)).toBe(true);
    expect(HOST_CLIPS).toHaveLength(7);
    expect(HOST_CLIPS.some((f) => f.includes("colleague"))).toBe(false);
  });

  it("the clips stay small and the font ships with its licence", () => {
    const pub = resolve(__dirname, "../../public");
    const total = Object.values(MANIFEST.clips).reduce((n, c) => n + statSync(pub + c.file).size, 0);
    expect(total).toBeLessThan(4 * 1024 * 1024);
    expect(existsSync(`${pub}/stage/fonts/InterVariable.woff2`)).toBe(true);
    expect(existsSync(`${pub}/stage/fonts/LICENSE.txt`)).toBe(true);
  });

  it("the colleague on video has his own loops and still", () => {
    expect(colleagueFrame(true, settings, [])).toMatchObject({ clip: "colleague_speaking", loop: true, rate: 1.2, volume: 0 });
    expect(colleagueFrame(false, settings, [])).toMatchObject({ clip: "colleague_idle", rate: 1 });
    expect(colleagueFrame(true, settings, ["colleague_speaking"])).toMatchObject({ clip: null, still: MANIFEST.still.colleague });
    expect(colleagueFrame(true, { ...settings, clips: false }, []).clip).toBeNull();
  });
});
