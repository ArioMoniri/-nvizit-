import { describe, expect, it } from "vitest";
import { existsSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { HOST_CLIPS, MANIFEST, MOUTHS, PEN_THIN, colleagueFrame, finishFrame, frame, initialMascot, mascotReducer, notepadPoint, penGate, penPassLevel, type MascotEvent, type MascotSettings, type MascotState } from "@/stage/mascot";
import type { Phase } from "@/stage/turn";

const settings: MascotSettings = { clips: true, penSound: true, penVolume: 0.15, rate: 1.2 };
const run = (events: MascotEvent[], from: MascotState = initialMascot) => events.reduce(mascotReducer, from);
const turn = (phase: Phase, lip?: string | null): MascotEvent => ({ type: "turn", phase, lip });

describe("mascot state machine", () => {
  it("follows the turn: looks up to listen, writes while the patient speaks, speaks, checks her notes", () => {
    const seq: [Phase, string, string | null][] = [
      ["listening", "look_up", "idle"],
      ["hearing", "listening_notes", "notes"],
      ["thinking", "checking_notes", "check"],
      // Finding 6: with no lip-synced video of its own, the line is said over her still, her mouth on the voice.
      ["speaking", "speaking", null],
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
    expect(frame(run([turn("speaking", "/media/mascot/lines/a.mp4")]), settings).rate).toBe(1.2);
    expect(frame(run([turn("speaking")]), settings).rate).toBe(1); // her still, her mouth on the voice
    expect(frame(run([turn("hearing")]), settings).rate).toBe(1);
    expect(frame(run([turn("listening")]), settings).rate).toBe(1);
    expect(frame(run([turn("checking")]), settings)).toMatchObject({ rate: 1.2, from: 0.3, loop: false });
  });

  it("a lip-synced video is used for the line it belongs to, then her calm loop; never for another state", () => {
    const lip = "/media/mascot/speaking/q-onset.mp4";
    let st = run([turn("speaking", lip)]);
    expect(frame(st, settings)).toMatchObject({ src: lip, loop: false, volume: 0, rate: 1.2 });
    st = mascotReducer(st, { type: "ended" });
    const talking = { clip: null, src: null, still: MANIFEST.still.host, mouth: "idle", talking: true, volume: 0 };
    expect(frame(st, settings)).toMatchObject(talking);
    expect(run([turn("hearing", lip)]).lip).toBeNull();
    // A lip clip that will not play, or one too late for its voice: her still with her mouth on the voice, not a broken video.
    st = run([turn("speaking", lip), { type: "failed", clip: lip }]);
    expect(frame(st, settings)).toMatchObject(talking);
    expect(frame(run([turn("speaking", lip), { type: "late", clip: lip }]), settings)).toMatchObject(talking);
  });

  it("owner finding 6: the generic speaking loop is never shown, nor fetched ahead, whatever the line", () => {
    const lip = "/media/mascot/lines/a.mp4";
    const cases: MascotEvent[][] = [
      [turn("speaking")],
      [turn("speaking", null)],
      [turn("speaking", lip), { type: "ended" }],
      [turn("speaking", lip), { type: "failed", clip: lip }],
      [turn("speaking", lip), { type: "late", clip: lip }],
      [turn("listening"), { type: "serious" }, turn("speaking")],
      [turn("hearing"), turn("speaking")],
    ];
    for (const evs of cases) {
      const f = frame(run(evs), settings);
      expect(f.src).not.toBe(MANIFEST.clips.speaking.file);
      expect(f.clip).not.toBe("speaking");
      expect(f.volume).toBe(0);
    }
    expect(HOST_CLIPS).not.toContain(MANIFEST.clips.speaking.file);
    // Her mouth is bundled (the same sprites as the v1.0.0 train), cut from her own clips.
    expect(MOUTHS.idle?.sprites).toEqual(["/stage/clips/mouth/viva-1.webp", "/stage/clips/mouth/viva-2.webp", "/stage/clips/mouth/viva-3.webp"]);
    for (const src of MOUTHS.idle!.sprites) expect(existsSync(resolve(__dirname, "../../public" + src))).toBe(true);
    // Her mouth talks only while she says a line: at rest, listening or writing there is none.
    for (const phase of ["idle", "listening", "hearing", "thinking"] as Phase[]) expect(frame(run([turn(phase)]), settings).talking).toBeUndefined();
  });

  it("finding 6 without her mouth sprites: her calm rest loop, mouth closed (the serious loop after a red flag), never the speaking loop", () => {
    const f = frame(run([turn("speaking")]), settings, MANIFEST, {});
    expect(f).toMatchObject({ clip: "idle", src: MANIFEST.clips.idle.file, loop: true, volume: 0 });
    expect(f.talking).toBeUndefined();
    expect(frame(run([turn("listening"), { type: "serious" }, turn("speaking")]), settings, MANIFEST, {}).src).toBe("/stage/clips/serious-loop.mp4");
  });

  it("clips switched off, or a clip that failed: the still image, never a video", () => {
    const off = frame(run([turn("speaking")]), { ...settings, clips: false });
    expect(off).toMatchObject({ clip: null, src: null, still: MANIFEST.still.host });
    const st = run([turn("hearing"), { type: "failed", clip: "notes" }]);
    expect(frame(st, settings)).toMatchObject({ clip: null, src: null, volume: 0 });
    // Only that clip: the others still play.
    expect(frame(mascotReducer(st, turn("speaking")), settings).mouth).toBe("idle");
    expect(mascotReducer(st, { type: "failed", clip: "notes" })).toBe(st);
  });
});

describe("clips that are wired but may not be bundled yet", () => {
  const withExtras = { ...MANIFEST, clips: { ...MANIFEST.clips, nod: { file: "/stage/clips/nod.mp4", duration: 2, loop: null, paced: false }, serious: { file: "/stage/clips/serious-loop.mp4", duration: 6, loop: [0, 6] as [number, number], paced: false }, close_proud: { file: "/stage/clips/close-proud.mp4", duration: 4, loop: null, paced: false } } };

  it("a nod answers a settled item only when the clip exists, only from rest, and ends by itself", () => {
    const rest = run([turn("listening")]);
    expect(mascotReducer(rest, { type: "react", clip: "nod", has: false })).toBe(rest);
    const nodding = mascotReducer(rest, { type: "react", clip: "nod", has: true });
    expect(frame(nodding, settings, withExtras)).toMatchObject({ src: "/stage/clips/nod.mp4", loop: false, volume: 0 });
    expect(frame(mascotReducer(nodding, { type: "ended" }), settings, withExtras).src).toBe(MANIFEST.clips.rest_listen!.file);
    // Not over her speaking or writing; the next turn ends it.
    const speaking = run([turn("speaking")]);
    expect(mascotReducer(speaking, { type: "react", clip: "nod", has: true })).toBe(speaking);
    expect(mascotReducer(nodding, turn("speaking")).reaction).toBeNull();
    // The bundled nod: one nod cut from the clip (2.1 s to 3.6 s), at natural speed, silent.
    expect(frame(nodding, settings)).toMatchObject({ src: "/stage/clips/nod.mp4", from: 2.1, to: 3.6, loop: false, rate: 1, volume: 0 });
    // A manifest without it: she simply stays as she is.
    expect(frame(nodding, settings, { ...MANIFEST, clips: { ...MANIFEST.clips, nod: undefined } }).src).toBe(MANIFEST.clips.rest_listen!.file);
    // The clap belongs to the child tier: never played for adults, even if asked for.
    expect(MANIFEST.clips.clap?.tier).toBe("child");
    expect(frame({ ...rest, reaction: "clap" }, settings).src).toBe(MANIFEST.clips.rest_listen!.file);
  });

  it("after a red-flag answer: no nod, and the serious loop where she would idle (her rest loop if that clip is missing or fails)", () => {
    const st = run([turn("listening"), { type: "serious" }]);
    expect(st.serious).toBe(true);
    expect(mascotReducer(st, { type: "react", clip: "nod", has: true })).toBe(st);
    expect(frame(st, settings, withExtras)).toMatchObject({ src: "/stage/clips/serious-loop.mp4", loop: true });
    expect(frame(st, settings)).toMatchObject({ src: "/stage/clips/serious-loop.mp4", loop: true });
    expect(frame(mascotReducer(st, { type: "failed", clip: "serious" }), settings).src).toBe(MANIFEST.clips.rest_listen!.file);
    // A line with no video of its own is said over her still with her mouth (finding 6); she writes as before.
    expect(frame(mascotReducer(st, turn("speaking")), settings, withExtras)).toMatchObject({ src: null, mouth: "idle", talking: true });
    expect(frame(mascotReducer(st, turn("speaking", "/media/mascot/lines/a.mp4")), settings, withExtras).src).toBe("/media/mascot/lines/a.mp4");
    expect(frame(mascotReducer(st, turn("hearing")), settings, withExtras).src).toBe(MANIFEST.clips.notes.file);
    expect(mascotReducer(st, { type: "serious" })).toBe(st);
  });

  it("the finish: she closes her notepad when that clip exists, else her rest loop; the still when clips are off or it fails", () => {
    expect(finishFrame(settings, [], withExtras)).toMatchObject({ src: "/stage/clips/close-proud.mp4", loop: false });
    // The bundled clip is framed a little closer than the others: its own scale and offset bring her back.
    expect(finishFrame(settings, [])).toMatchObject({ src: "/stage/clips/close-proud.mp4", fit: [0.827, 0.076, 0.072], loop: false });
    expect(finishFrame(settings, [], { ...MANIFEST, clips: { ...MANIFEST.clips, close_proud: undefined } }).src).toBe(MANIFEST.clips.rest_wait!.file);
    expect(finishFrame(settings, ["close_proud"], withExtras).src).toBe(MANIFEST.clips.rest_wait!.file);
    expect(finishFrame({ ...settings, clips: false }, [], withExtras).src).toBeNull();
  });

  it("every host clip says where the notepad is; the note card lands there", () => {
    for (const f of ["idle", "speaking", "notes", "check", "lookaway", "hold", "lookback"] as const) expect(MANIFEST.clips[f].notepad).toEqual([0.45, 0.77]);
    expect(notepadPoint({ left: 100, top: 50, width: 400, height: 400 }, "notes")).toEqual({ x: 280, y: 358 });
    expect(notepadPoint({ left: 0, top: 0, width: 100, height: 100 }, null)).toEqual({ x: 45, y: 77 });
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
      if (!c) continue;
      expect(existsSync(pub + c.file), key).toBe(true);
      expect(c.duration, key).toBeGreaterThan(1);
      if (c.loop) expect(c.loop[1], key).toBeLessThanOrEqual(c.duration);
      else expect(c.from ?? 0, key).toBeLessThan(c.to ?? c.duration);
      expect(c.to ?? 0, key).toBeLessThanOrEqual(c.duration);
    }
    expect(Object.keys(MANIFEST.clips).sort()).toEqual(["check", "clap", "close_proud", "colleague_idle", "colleague_speaking", "cup_ear", "hold", "idle", "l_hmm", "l_jot", "l_lean", "l_look", "l_see", "lean_in", "lookaway", "lookback", "nod", "notes", "rest_listen", "rest_wait", "serious", "speaking", "w_shift", "w_smile", "w_tap", "w_tilt", "w_write"]);
    expect(existsSync(pub + MANIFEST.still.host)).toBe(true);
    expect(existsSync(pub + MANIFEST.still.colleague)).toBe(true);
    // Her six loops and one-shots (not the generic speaking loop, finding 6), her two rest loops (findings 11-12),
    // and her notepad (RB-62).
    expect(HOST_CLIPS).toHaveLength(9);
    expect(HOST_CLIPS.some((f) => f.includes("colleague"))).toBe(false);
  });

  it("the clips stay small and the font ships with its licence", () => {
    const pub = resolve(__dirname, "../../public");
    const total = Object.values(MANIFEST.clips).reduce((n, c) => n + (c ? statSync(pub + c.file).size : 0), 0);
    expect(total).toBeLessThan(5 * 1024 * 1024);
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
