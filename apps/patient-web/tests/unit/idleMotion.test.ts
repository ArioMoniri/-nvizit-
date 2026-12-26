import { describe, expect, it } from "vitest";
import { HMM_AFTER, LEAN_AFTER, LISTEN_GAP, LISTEN_SHOTS, WAIT_GAP, WAIT_SHOTS, idleStep, initialIdle, pickShot, playable, seedOf, seeded, type IdleClock, type IdleContext, type IdleEvent } from "@/stage/idleMotion";
import { MANIFEST, frame, initialMascot, mascotReducer, type Manifest, type MascotSettings, type MascotState, type OptionalClip } from "@/stage/mascot";

const settings: MascotSettings = { clips: true, penSound: true, penVolume: 0.15, rate: 1.2 };
const one = (file: string, duration = 4) => ({ file, duration, loop: null, paced: false });
const loop = (file: string, duration = 6) => ({ file, duration, loop: [0, duration] as [number, number], paced: false });
/** Every findings 11-12 clip bundled, as once the picked takes land. */
const FULL: Manifest = {
  ...MANIFEST,
  clips: {
    ...MANIFEST.clips,
    rest_wait: loop("/stage/clips/rest-wait.mp4"),
    rest_listen: loop("/stage/clips/rest-listen.mp4"),
    ...Object.fromEntries([...WAIT_SHOTS, ...LISTEN_SHOTS].map((k) => [k, one(`/stage/clips/${k.replace("_", "-")}.mp4`)])),
  },
};
/** None of them bundled: the stand-ins only. */
const BARE: Manifest = { ...MANIFEST, clips: Object.fromEntries(Object.entries(MANIFEST.clips).filter(([k]) => !/^(rest_|w_|l_)/.test(k))) as Manifest["clips"] };

const ctx = (playing: string, over: Partial<IdleContext> = {}): IdleContext => ({ playing, busy: false, serious: false, failed: [], manifest: FULL, ...over });

function drive(events: [number, IdleEvent, string][], manifest: Manifest = FULL, seed = 7) {
  const rnd = seeded(seed);
  let clock: IdleClock = initialIdle(0, rnd);
  const out: [number, OptionalClip][] = [];
  for (const [at, e, playing] of events) {
    const r = idleStep(clock, e, at, ctx(playing, { manifest }), rnd);
    clock = r.clock;
    if (r.clip) out.push([at, r.clip]);
  }
  return out;
}

describe("findings 11-12: her own moves while she waits", () => {
  it("moves now and then, 7-15 s apart, never one of her last two again", () => {
    const ticks: [number, IdleEvent, string][] = [];
    for (let t = 0; t <= 600_000; t += 1000) ticks.push([t, { type: "tick" }, "idle"]);
    const moves = drive(ticks);
    expect(moves.length).toBeGreaterThan(600 / 15 - 2);
    expect(moves.length).toBeLessThan(600 / 7 + 2);
    for (let i = 1; i < moves.length; i++) {
      const gap = moves[i]![0] - moves[i - 1]![0];
      expect(gap).toBeGreaterThanOrEqual(WAIT_GAP[0]);
      expect(gap).toBeLessThanOrEqual(WAIT_GAP[1] + 1000);
      expect(moves.slice(Math.max(0, i - 2), i).map((m) => m[1])).not.toContain(moves[i]![1]);
    }
    expect(new Set(moves.map((m) => m[1]))).toEqual(new Set(WAIT_SHOTS));
  });

  it("is the same for the same session and differs between sessions (seeded)", () => {
    const ticks: [number, IdleEvent, string][] = Array.from({ length: 120 }, (_, i) => [i * 1000, { type: "tick" }, "idle"]);
    expect(drive(ticks, FULL, seedOf("a"))).toEqual(drive(ticks, FULL, seedOf("a")));
    expect(drive(ticks, FULL, seedOf("a"))).not.toEqual(drive(ticks, FULL, seedOf("b")));
  });

  it("never smiles after a red flag; nothing while she is busy or away from rest", () => {
    const rnd = seeded(1);
    const clock = { ...initialIdle(0, rnd), nextWait: 0 };
    for (let i = 0; i < 50; i++) expect(pickShot(WAIT_SHOTS, clock, ctx("idle", { serious: true }), rnd)).not.toBe("w_smile");
    expect(idleStep(clock, { type: "tick" }, 99_000, ctx("idle", { busy: true }), rnd).clip).toBeNull();
    expect(idleStep(clock, { type: "tick" }, 99_000, ctx("speaking"), rnd).clip).toBeNull();
    expect(idleStep(clock, { type: "tick" }, 99_000, ctx("hold"), rnd).clip).toBeNull();
  });

  it("rests at least 7 s after a move ends, so her rest loop (5.8 s) plays whole between two", () => {
    const rnd = seeded(5);
    let clock = { ...initialIdle(0, rnd), nextWait: 0 };
    let r = idleStep(clock, { type: "tick" }, 1000, ctx("idle"), rnd);
    expect(r.clip).not.toBeNull();
    clock = r.clock;
    // The move plays 3.9 s; the clock is looked at each second while it does.
    for (let t = 2000; t <= 5000; t += 1000) clock = idleStep(clock, { type: "tick" }, t, ctx("idle", { busy: true }), rnd).clock;
    for (let t = 6000; t < 12_000; t += 1000) {
      r = idleStep(clock, { type: "tick" }, t, ctx("idle"), rnd);
      expect(r.clip, `at ${t}`).toBeNull();
      clock = r.clock;
    }
    expect(clock.nextWait).toBeGreaterThanOrEqual(5000 + WAIT_GAP[0]);
  });

  it("with nothing bundled, only the moves that have a stand-in (writing, a shift)", () => {
    expect(WAIT_SHOTS.filter((c) => playable(c, [], BARE))).toEqual(["w_write", "w_shift"]);
    expect(LISTEN_SHOTS.filter((c) => playable(c, [], BARE))).toEqual(["l_lean", "l_jot", "l_look", "l_see"]);
    // A stand-in that will not load is no stand-in.
    expect(playable("w_write", ["check"], BARE)).toBe(false);
    expect(playable("l_see", ["nod"], BARE)).toBe(false);
  });
});

describe("findings 11-12: her reactions while she listens", () => {
  it("looks up when the floor opens, says 'I see' at a phrase, jots at a final, at least 3 s apart", () => {
    const moves = drive([
      [1000, { type: "floor" }, "look_up"],
      [2000, { type: "phrase" }, "look_up"], // too soon after looking up
      [5000, { type: "phrase" }, "listening_notes"],
      [9000, { type: "final" }, "listening_notes"],
      [13_000, { type: "final" }, "listening_notes"], // not two jots in a row
      [17_000, { type: "phrase" }, "listening_notes"],
    ]);
    expect(moves).toEqual([
      [1000, "l_look"],
      [5000, "l_see"],
      [9000, "l_jot"],
      [17_000, "l_see"],
    ]);
  });

  it("leans in to a long stretch of speech, once per stretch length; a 'hmm' once per long silence", () => {
    const ev: [number, IdleEvent, string][] = [[0, { type: "floor" }, "look_up"], [1000, { type: "speech", on: true }, "listening_notes"]];
    for (let t = 2000; t <= 14_000; t += 1000) ev.push([t, { type: "tick" }, "listening_notes"]);
    ev.push([14_500, { type: "speech", on: false }, "look_up"]);
    for (let t = 15_000; t <= 40_000; t += 1000) ev.push([t, { type: "tick" }, "look_up"]);
    const moves = drive(ev);
    expect(moves).toEqual([
      [0, "l_look"],
      [1000 + LEAN_AFTER, "l_lean"],
      [1000 + 2 * LEAN_AFTER, "l_lean"],
      [Math.ceil((14_500 + HMM_AFTER) / 1000) * 1000, "l_hmm"],
    ]);
    expect(LISTEN_GAP).toBeLessThan(LEAN_AFTER);
  });

  it("a silence counts only while she rests: her look up when the floor opens is not part of it", () => {
    const rnd = seeded(9);
    let c = idleStep(initialIdle(0, rnd), { type: "floor" }, 0, ctx("look_up"), rnd).clock;
    // Looking up takes about 3.9 s.
    for (let t = 1000; t <= 4000; t += 1000) c = idleStep(c, { type: "tick" }, t, ctx("look_up", { busy: true }), rnd).clock;
    let hmm: number | null = null;
    for (let t = 5000; t <= 15_000 && hmm === null; t += 1000) {
      const r = idleStep(c, { type: "tick" }, t, ctx("look_up"), rnd);
      c = r.clock;
      if (r.clip === "l_hmm") hmm = t;
    }
    expect(hmm).toBe(4000 + HMM_AFTER);
  });

  it("never over another reaction, and none while she waits or speaks", () => {
    const rnd = seeded(3);
    const c = initialIdle(0, rnd);
    expect(idleStep(c, { type: "floor" }, 10_000, ctx("look_up", { busy: true }), rnd).clip).toBeNull();
    expect(idleStep(c, { type: "phrase" }, 10_000, ctx("speaking"), rnd).clip).toBeNull();
    expect(idleStep(c, { type: "final" }, 10_000, ctx("idle"), rnd).clip).toBeNull();
  });
});

describe("findings 11-12 in the mascot", () => {
  const at = (playing: MascotState["playing"], over: Partial<MascotState> = {}): MascotState => ({ ...initialMascot, playing, want: playing, ...over });
  const react = (st: MascotState, clip: OptionalClip) => mascotReducer(st, { type: "react", clip, has: true });

  it("rests in her own loops where they are bundled, else the idle loop", () => {
    expect(frame(at("idle"), settings, FULL)).toMatchObject({ clip: "idle", src: "/stage/clips/rest-wait.mp4", loop: true, rate: 1 });
    expect(frame(at("look_up"), settings, FULL)).toMatchObject({ clip: "idle", src: "/stage/clips/rest-listen.mp4", loop: true });
    // No rest loop bundled (or it failed): her still pose (owner: no nod without an event); hotfix 1.0.0a: never a
    // drawn mouth over it.
    for (const f of [frame(at("idle"), settings, BARE), frame(at("idle", { failed: ["rest_wait"] }), settings, FULL)]) {
      expect(f).toMatchObject({ src: null, still: MANIFEST.still.host });
      expect(f.mouth).toBeUndefined();
    }
    // The serious loop still comes first after a red flag; the notes loop while the patient speaks.
    expect(frame(at("idle", { serious: true }), settings, FULL).src).toBe(MANIFEST.clips.serious!.file);
    expect(frame(at("listening_notes"), settings, FULL).src).toBe(MANIFEST.clips.notes.file);
  });

  it("plays her moves only where they belong", () => {
    expect(react(at("idle"), "w_tilt").reaction).toBe("w_tilt");
    expect(react(at("look_up"), "w_tilt").reaction).toBeNull();
    expect(react(at("look_up"), "l_jot").reaction).toBe("l_jot");
    expect(react(at("listening_notes"), "l_lean").reaction).toBe("l_lean");
    expect(react(at("idle"), "l_jot").reaction).toBeNull();
    expect(react(at("speaking"), "l_see").reaction).toBeNull();
  });

  it("after a red flag: no smile, no 'I see', no 'hmm'; the neutral moves stay", () => {
    const serious = { serious: true };
    expect(react(at("idle", serious), "w_smile").reaction).toBeNull();
    expect(react(at("look_up", serious), "l_see").reaction).toBeNull();
    expect(react(at("look_up", serious), "l_hmm").reaction).toBeNull();
    expect(react(at("idle", serious), "w_write").reaction).toBe("w_write");
    expect(react(at("look_up", serious), "l_look").reaction).toBe("l_look");
  });

  it("plays the bundled clip once, else its stand-in: a 2 s part of a pose, or the nod whole", () => {
    expect(frame(react(at("idle"), "w_tap"), settings, FULL)).toMatchObject({ src: "/stage/clips/w-tap.mp4", loop: false });
    const write = frame(react(at("idle"), "w_write"), settings, BARE);
    expect(write).toMatchObject({ src: MANIFEST.clips.check.file, loop: false });
    expect(write.to! - write.from).toBeCloseTo(2.2);
    const see = frame(react(at("look_up"), "l_see"), settings, BARE);
    expect(see).toMatchObject({ src: MANIFEST.clips.nod!.file, loop: false, from: MANIFEST.clips.nod!.from ?? 0, to: MANIFEST.clips.nod!.to });
    // The lean-in stands in with the hearing lean-in clip.
    expect(frame(react(at("look_up"), "l_lean"), settings, BARE).src).toBe(MANIFEST.clips.lean_in!.file);
    // One with no stand-in and no clip: she rests on.
    expect(frame(react(at("idle"), "w_smile"), settings, BARE)).toMatchObject({ src: null, still: MANIFEST.still.host });
    expect(frame(react(at("idle"), "w_smile"), settings, BARE).mouth).toBeUndefined();
    // It ends by itself.
    expect(mascotReducer(react(at("idle"), "w_tap"), { type: "ended" }).reaction).toBeNull();
  });
});
