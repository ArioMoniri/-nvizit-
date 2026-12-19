import manifestJson from "../../public/stage/clips/manifest.json";
import type { Phase } from "./turn";

/**
 * The host's body as a pure state machine, driven by the voice turn: she writes while the patient speaks,
 * looks up to ask, glances at her notes while she waits for the server, and turns toward her colleague's
 * voice and back (owner decisions 5, 10, 11, 14, 40, 53). No video element here: the view plays what
 * `frame()` names and reports back when a clip ended, wrapped or failed.
 */

export type MascotName = "idle" | "look_up" | "listening_notes" | "speaking" | "checking_notes" | "lookaway" | "hold" | "lookback";
export type ClipKey = "idle" | "speaking" | "notes" | "check" | "lookaway" | "hold" | "lookback" | "colleague_idle" | "colleague_speaking";

export interface ClipInfo {
  file: string;
  /** Seconds. */
  duration: number;
  /** Loop points in seconds, or null for a clip that plays once. */
  loop: [number, number] | null;
  /** Where a one-shot clip starts (seconds). */
  from?: number;
  /** Plays at the speaking rate (speech and head turns); loops of waiting and writing keep natural speed. */
  paced: boolean;
  /** The pen: the stretches (seconds) in which the hand writes. The sound exists only there. */
  sound?: { kind: "pen"; writing: [number, number][] };
}

export interface Manifest {
  version: number;
  still: { host: string; colleague: string };
  clips: Record<ClipKey, ClipInfo>;
}

export const MANIFEST = manifestJson as unknown as Manifest;

export interface MascotSettings {
  /** `mascot.clips_enabled`: false shows the still image only. */
  clips: boolean;
  penSound: boolean;
  /** 0..1 (`pen_sound.volume`). */
  penVolume: number;
  /** Speaking rate (`voice.rate_default`, or the patient's own pick). */
  rate: number;
}

export interface MascotState {
  /** What the turn asks of her. */
  want: MascotName;
  /** What she is doing; differs from `want` while she turns back first. */
  playing: MascotName;
  /** A lip-synced video for the line being said, when the server sent one. */
  lip: string | null;
  /** How often the writing loop has wrapped since she began to write. */
  pass: number;
  /** Clips (keys or lip urls) that would not load or play: the still stands in for them. */
  failed: string[];
}

export const initialMascot: MascotState = { want: "idle", playing: "idle", lip: null, pass: 0, failed: [] };

export type MascotEvent =
  | { type: "turn"; phase: Phase; lip?: string | null }
  /** The one-shot clip in progress ended. */
  | { type: "ended" }
  /** The loop in progress wrapped round. */
  | { type: "wrapped" }
  | { type: "failed"; clip: string };

const WANT: Record<Phase, MascotName> = {
  idle: "idle",
  checking: "checking_notes",
  speaking: "speaking",
  lookaway: "lookaway",
  colleague: "hold",
  lookback: "lookback",
  listening: "look_up",
  hearing: "listening_notes",
  thinking: "checking_notes",
};

const AWAY: ReadonlySet<MascotName> = new Set<MascotName>(["lookaway", "hold"]);

/** From where she is to what is wanted: never straight out of the off-frame look, she turns back first. */
function step(playing: MascotName, want: MascotName): MascotName {
  if (playing === want) return playing;
  if (want === "hold") return AWAY.has(playing) ? playing : "lookaway";
  if (AWAY.has(playing) && !AWAY.has(want)) return "lookback";
  return want;
}

export function mascotReducer(st: MascotState, e: MascotEvent): MascotState {
  switch (e.type) {
    case "turn": {
      const want = WANT[e.phase];
      const lip = want === "speaking" ? (e.lip ?? null) : null;
      if (want === st.want && lip === st.lip) return st;
      // A turn-back in progress is not cut short by what comes next: it finishes, then she goes on.
      const playing = st.playing === "lookback" && !AWAY.has(want) && want !== "lookback" ? "lookback" : step(st.playing, want);
      return { ...st, want, lip, playing, pass: playing === "listening_notes" && st.playing === "listening_notes" ? st.pass : 0 };
    }
    case "ended":
      switch (st.playing) {
        case "lookaway":
          return { ...st, playing: st.want === "hold" || st.want === "lookaway" ? "hold" : "lookback" };
        case "lookback":
          return { ...st, playing: st.want === "lookback" ? "look_up" : st.want, pass: 0 };
        case "checking_notes":
          return { ...st, playing: "look_up" };
        case "speaking":
          // The lip-synced clip is over and she still speaks: the generic loop takes over.
          return st.lip ? { ...st, lip: null } : st;
        default:
          return st;
      }
    case "wrapped":
      return st.playing === "listening_notes" ? { ...st, pass: st.pass + 1 } : st;
    case "failed":
      return st.failed.includes(e.clip) ? st : { ...st, failed: [...st.failed, e.clip], lip: st.lip === e.clip ? null : st.lip };
  }
}

const CLIP: Record<MascotName, ClipKey> = {
  idle: "idle",
  look_up: "idle",
  listening_notes: "notes",
  speaking: "speaking",
  checking_notes: "check",
  lookaway: "lookaway",
  hold: "hold",
  lookback: "lookback",
};

/**
 * Level of each pass of the writing loop, then the last two repeat: a long answer does not get the same
 * scratch again and again.
 */
export const PEN_THIN = [1, 0, 0.7] as const;

export function penPassLevel(pass: number): number {
  const t = PEN_THIN;
  return pass < t.length ? t[pass]! : t[1 + ((pass - 1) % (t.length - 1))]!;
}

/** The pen is heard only while the hand moves: 1 inside a writing stretch of the clip, else 0. */
export function penGate(info: ClipInfo, time: number): number {
  const w = info.sound?.writing ?? [];
  return w.some(([a, b]) => time >= a && time <= b) ? 1 : 0;
}

export interface Frame {
  state: MascotName;
  /** The clip to play, or null for the still image. */
  clip: ClipKey | null;
  /** Its address: a bundled clip, or the server's lip-synced video. */
  src: string | null;
  loop: boolean;
  from: number;
  rate: number;
  /** 0..1 at the loudest; the view multiplies by `penGate` as the clip plays. Speech clips are silent. */
  volume: number;
  still: string;
}

/** What to show for a state: the clip with its rate and sound, or the still when clips are off or broken. */
export function frame(st: MascotState, settings: MascotSettings, manifest: Manifest = MANIFEST): Frame {
  const key = CLIP[st.playing];
  const info = manifest.clips[key];
  const still = manifest.still.host;
  const base = { state: st.playing, still };
  if (!settings.clips) return { ...base, clip: null, src: null, loop: false, from: 0, rate: 1, volume: 0 };
  const lip = st.playing === "speaking" && st.lip && !st.failed.includes(st.lip) ? st.lip : null;
  if (lip) return { ...base, clip: "speaking", src: lip, loop: false, from: 0, rate: settings.rate, volume: 0 };
  if (st.failed.includes(key)) return { ...base, clip: null, src: null, loop: false, from: 0, rate: 1, volume: 0 };
  const pen = info.sound?.kind === "pen" && settings.penSound ? Math.min(1, Math.max(0, settings.penVolume)) * penPassLevel(st.pass) : 0;
  return { ...base, clip: key, src: info.file, loop: info.loop !== null, from: info.from ?? 0, rate: info.paced ? settings.rate : 1, volume: pen };
}

/** The colleague on video (`colleague.mode: video` only): his own two loops, or his still. */
export function colleagueFrame(speaking: boolean, settings: MascotSettings, failed: readonly string[], manifest: Manifest = MANIFEST): Frame {
  const key: ClipKey = speaking ? "colleague_speaking" : "colleague_idle";
  const info = manifest.clips[key];
  const base = { state: speaking ? ("speaking" as const) : ("idle" as const), still: manifest.still.colleague };
  if (!settings.clips || failed.includes(key)) return { ...base, clip: null, src: null, loop: false, from: 0, rate: 1, volume: 0 };
  return { ...base, clip: key, src: info.file, loop: true, from: 0, rate: info.paced ? settings.rate : 1, volume: 0 };
}

/** The host's own clips, to load ahead of their first use. */
export const HOST_CLIPS: readonly string[] = (["idle", "speaking", "notes", "check", "lookaway", "hold", "lookback"] as const).map((k) => MANIFEST.clips[k].file);
