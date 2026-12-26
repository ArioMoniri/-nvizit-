import manifestJson from "../../public/stage/clips/manifest.json";
import mouthJson from "../../public/stage/clips/mouth/mouth.json";
import type { Anchors } from "./place";
import type { EyesClip, EyesName } from "./eyes";
import type { Phase } from "./turn";

/**
 * The host's body as a pure state machine, driven by the voice turn: she writes while the patient speaks,
 * looks up to ask, glances at her notes while she waits for the server, and turns toward her colleague's
 * voice and back (owner decisions 5, 10, 11, 14, 40, 53). No video element here: the view plays what
 * `frame()` names and reports back when a clip ended, wrapped or failed.
 */

export type MascotName = "idle" | "look_up" | "listening_notes" | "speaking" | "checking_notes" | "lookaway" | "hold" | "lookback";
export type ClipKey = "idle" | "speaking" | "notes" | "check" | "lookaway" | "hold" | "lookback" | "colleague_idle" | "colleague_speaking";
/**
 * Clips that are wired but may not be bundled yet (owner decision 80): a small nod after a settled answer,
 * closing the notepad at the end, a calm serious loop after a red-flag answer, and a clap for the child
 * tier only. Each has a fallback to a clip above, so the booth never waits for one.
 */
export type OptionalClip = "nod" | "close_proud" | "serious" | "clap" | "lean_in" | "cup_ear" | RestClip | IdleShot;
/**
 * Owner findings 11 and 12 (3f.2, stage/idleMotion.ts): her two rest loops (waiting; listening), and the small
 * one-shots she plays over them. Each may be missing from the bundle: the rest loops fall back to her still pose,
 * the one-shots to a stand-in below, or are not played at all.
 */
export type RestClip = "rest_wait" | "rest_listen";
export type IdleShot = "w_write" | "w_shift" | "w_smile" | "w_tilt" | "w_tap" | "l_lean" | "l_hmm" | "l_jot" | "l_look" | "l_see";
/**
 * The hearing reactions (she could not hear the patient well): `lean_in.mp4` and `cup_ear.mp4` (filmed
 * 2026-12-23, docs/speech-adapters.md, "Hearing"). Where one is missing or fails to load she plays her turn
 * back toward the patient (`lookback`) instead, an existing pose that reads as leaning in to listen.
 */
export const REACTION_STANDIN: Partial<Record<OptionalClip, ClipKey | OptionalClip>> = {
  lean_in: "lookback",
  cup_ear: "lookback",
  // Findings 11-12 until their clips are bundled: a part of an existing pose that reads the same. Writing and
  // jotting: her glance at the notes; a shift, and looking up to the patient: her turn back; leaning in: the
  // hearing lean-in; "I see": the nod. The smile, the head tilt, the pen tap and the "hmm" have none.
  w_write: "check",
  w_shift: "lookback",
  l_jot: "check",
  l_look: "lookback",
  l_lean: "lean_in",
  l_see: "nod",
};
/** Where she rests instead of the idle loop, when that loop is bundled: waiting, and listening with the floor open. */
const REST: Partial<Record<MascotName, RestClip>> = { idle: "rest_wait", look_up: "rest_listen" };
const WAIT_SHOT: ReadonlySet<OptionalClip> = new Set(["w_write", "w_shift", "w_smile", "w_tilt", "w_tap"]);
const LISTEN_SHOT: ReadonlySet<OptionalClip> = new Set(["l_lean", "l_hmm", "l_jot", "l_look", "l_see"]);
/** After a red flag: no smile and no nod ("I see" is one), nor a curious "hmm"; the neutral moves stay. */
const NOT_SERIOUS: ReadonlySet<OptionalClip> = new Set(["w_smile", "l_see", "l_hmm"]);
const STANDIN_S = 2.2;

export interface ClipInfo {
  file: string;
  /** The file's sha256, when the media pack records it (a scene render names its own; see stage/scene.ts sceneClip). */
  sha256?: string;
  /** Seconds. */
  duration: number;
  /** Loop points in seconds, or null for a clip that plays once. */
  loop: [number, number] | null;
  /** Where a one-shot clip starts (seconds), and where it stops when that is before its end. */
  from?: number;
  to?: number;
  /** A clip framed differently from the others: scale and offset (fractions of the frame) that bring the figure to the common framing. */
  fit?: [number, number, number];
  /** A clip of one tier only (the child mode's clap): never played for adults. */
  tier?: "child";
  /** Plays at the speaking rate (speech and head turns); loops of waiting and writing keep natural speed. */
  paced: boolean;
  /** A scene clip played faster than it was rendered, to fit its phase (RB-61: the walk to the printer). */
  rate?: number;
  /** The pen: the stretches (seconds) in which the hand writes. The sound exists only there. */
  sound?: { kind: "pen"; writing: [number, number][] };
  /** Where the notepad is in the frame (x, y as fractions): the note card lands there on its way. */
  notepad?: [number, number];
  /** RB-62, the notepad clip only: where its page is, so the summary can be laid onto it (stage/notepad.ts). */
  page?: PageTrack;
}

/**
 * The page of her notepad in the RB-62 clip, as fractions of the square frame. She lifts the notepad and
 * turns it to the screen; from `shown` the page faces the screen and `track` follows it (seconds, then
 * x, y, width, height), from `flat` it holds still at `rect`. `back` is the stretch at the end of the file
 * that plays the lift backwards (she lowers it again when the summary closes). `inset`: the share of the
 * page width her fingers cover at the left and right edges (nothing is written there). `still`: the same
 * pose as an image (reduced motion, clips off, the clip broken). `detail`: a sharper picture of the held
 * pose around the page (twice the clip's resolution, `box` its place in the frame), laid over her figure
 * while she holds it still, so the close-up on a large screen is not a blurred enlargement of the video.
 */
export interface PageTrack {
  shown: number;
  flat: number;
  rect: [number, number, number, number];
  track: [number, number, number, number, number][];
  back: [number, number];
  inset: [number, number];
  still: string;
  detail?: { src: string; box: [number, number, number, number] };
}

/** The scene clips the manifest may list (stage/scene.ts). */
/** `notepad_turn` / `notepad_full` (#440): the sharp full-frame notepad clips, read by stage/turnPad.ts. */
export type SceneClipKey = "walk_to_printer" | "at_printer" | "printer" | "notepad_show" | "notepad_turn" | "notepad_full";

export interface Manifest {
  version: number;
  /** `covered`: Viva holding her hand over her eyes (the T.C. screen's privacy gesture, stage/eyes.ts), once rendered. */
  still: { host: string; colleague: string; covered?: string };
  /** Each character's own proportions inside its square frame; placement is computed from these. */
  characters: { host: Anchors; colleague: Anchors };
  clips: Record<ClipKey, ClipInfo> & Partial<Record<OptionalClip | EyesClip, ClipInfo>>;
  /**
   * RB-61/62 scene clips (Viva walking to the printer, Viva at the printer while it prints, the printer
   * itself, Viva turning her notepad to the screen): optional; absent, the scenes run on CSS/SVG motion
   * (stage/scene.ts).
   */
  scenes?: Partial<Record<SceneClipKey, ClipInfo>>;
}

export const MANIFEST = manifestJson as unknown as Manifest;

/**
 * The mouth of a character's idle loop, for the lines she says with no lip-synced video (stage/MouthLayer.tsx,
 * made by scripts/media/mouth_sprites.py from her own clips): her open mouths, where they go in the loop's first
 * frame (`box`, fractions of the frame), and the head's motion over the loop (`track[i]`: the affine map from
 * the first frame to frame i, `[a, b, c, d, tx, ty]`, translation in fractions of the frame).
 */
export interface MouthTrack {
  box: [number, number, number, number];
  sprites: string[];
  fps: number;
  track: number[][];
}
export type Mouths = Partial<Record<ClipKey, MouthTrack>>;
export const MOUTHS: Mouths = (mouthJson as unknown as { clips: Mouths }).clips;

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
  /** After a red-flag answer and in RED: no smile; the serious loop where she would idle or look up. */
  serious: boolean;
  /** A one-shot reaction in progress (a nod), over whatever she was doing; it ends by itself. */
  reaction: OptionalClip | null;
  /** The line video taken off while its voice is stalled (no frozen mouth): her idle face, mouth closed. */
  held: string | null;
}

export const initialMascot: MascotState = { want: "idle", playing: "idle", lip: null, pass: 0, failed: [], serious: false, reaction: null, held: null };

export type MascotEvent =
  | { type: "turn"; phase: Phase; lip?: string | null }
  /** The one-shot clip in progress ended. */
  | { type: "ended" }
  /** The loop in progress wrapped round. */
  | { type: "wrapped" }
  | { type: "failed"; clip: string }
  /** The line video could not follow its voice in time: this line gets the voice-driven mouth. */
  | { type: "late"; clip: string }
  /** The line video's voice stalled (`on`) or plays again: the video is taken off meanwhile. */
  | { type: "held"; clip: string; on: boolean }
  /** The visit turned serious (a red-flag fact was told), for good. */
  | { type: "serious" }
  /** A small reaction to a settled answer; ignored when the clip is not there or she is busy. */
  | { type: "react"; clip: OptionalClip; has: boolean };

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
      return { ...st, want, lip, playing, reaction: null, held: null, pass: playing === "listening_notes" && st.playing === "listening_notes" ? st.pass : 0 };
    }
    case "serious":
      return st.serious ? st : { ...st, serious: true, reaction: null };
    case "react": {
      // Only from rest (or, for the nod, while she takes notes of what the patient says), only when the
      // clip or its stand-in exists, never after a red flag (no smile, no nod; leaning in to hear still is).
      const hearingReaction = e.clip === "lean_in" || e.clip === "cup_ear";
      // Findings 11-12: her own moves only while she waits, her listening reactions only while she listens.
      const idleShot = WAIT_SHOT.has(e.clip) || LISTEN_SHOT.has(e.clip);
      const rest = WAIT_SHOT.has(e.clip)
        ? st.playing === "idle"
        : LISTEN_SHOT.has(e.clip)
          ? st.playing === "look_up" || st.playing === "listening_notes"
          : st.playing === "idle" || st.playing === "look_up" || ((e.clip === "nod" || hearingReaction) && st.playing === "listening_notes");
      const calm = idleShot ? !NOT_SERIOUS.has(e.clip) : hearingReaction;
      if (!e.has || (st.serious && !calm) || st.reaction || !rest || st.failed.includes(e.clip)) return st;
      return { ...st, reaction: e.clip };
    }
    case "ended":
      if (st.reaction) return { ...st, reaction: null };
      switch (st.playing) {
        case "lookaway":
          return { ...st, playing: st.want === "hold" || st.want === "lookaway" ? "hold" : "lookback" };
        case "lookback":
          return { ...st, playing: st.want === "lookback" ? "look_up" : st.want, pass: 0 };
        case "checking_notes":
          return { ...st, playing: "look_up" };
        case "speaking":
          // The lip-synced clip is over: her idle face, the mouth following the voice (closed once it is over).
          return st.lip ? { ...st, lip: null, held: null } : st;
        default:
          return st;
      }
    case "wrapped":
      return st.playing === "listening_notes" ? { ...st, pass: st.pass + 1 } : st;
    case "late":
      return st.lip === e.clip ? { ...st, lip: null, held: null } : st;
    case "held":
      if (st.lip !== e.clip) return st.held === null ? st : { ...st, held: null };
      return (st.held === e.clip) === e.on ? st : { ...st, held: e.on ? e.clip : null };
    case "failed":
      return st.failed.includes(e.clip) ? st : { ...st, failed: [...st.failed, e.clip], lip: st.lip === e.clip ? null : st.lip, reaction: st.reaction === e.clip ? null : st.reaction };
  }
}

/** The required clips (her poses), as opposed to the optional reactions. */
const POSES: readonly ClipKey[] = ["idle", "speaking", "notes", "check", "lookaway", "hold", "lookback", "colleague_idle", "colleague_speaking"];
const isPose = (k: string): boolean => (POSES as readonly string[]).includes(k);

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
  state: MascotName | EyesName;
  /** The clip to play, or null for the still image. */
  clip: ClipKey | EyesClip | null;
  /** Its address: a bundled clip, or the server's lip-synced video. */
  src: string | null;
  loop: boolean;
  from: number;
  /** Where a one-shot clip stops (seconds); absent: its end. */
  to?: number;
  /** Framing correction for this clip (scale, x, y), or absent. */
  fit?: [number, number, number];
  rate: number;
  /** 0..1 at the loudest; the view multiplies by `penGate` as the clip plays. Speech clips are silent. */
  volume: number;
  still: string;
  /** RB-62: a sharper picture of part of the frame, laid over her figure while the view asks for it. */
  detail?: { src: string; box: [number, number, number, number] };
  /**
   * Her rest pose (owner: no nod without an event): her still (`src` null), breathing a little (stage.css), with
   * her mouth layer over it (stage/MouthLayer.tsx, placed by the track of this clip, whose first frame the still
   * is). Her idle loop is not played at rest: it dips her head and winks every 6.16 s.
   */
  mouth?: ClipKey;
  /** She talks with no lip-synced video: the mouth over her rest pose opens and closes with the voice. */
  talking?: boolean;
}

/** What to show for a state: the clip with its rate and sound, or the still when clips are off or broken. */
export function frame(st0: MascotState, settings: MascotSettings, manifest: Manifest = MANIFEST, mouths: Mouths = MOUTHS): Frame {
  void mouths; // kept for callers; 1.0.0a draws no mouth over her
  const lip = st0.playing === "speaking" && st0.lip && !st0.failed.includes(st0.lip) && st0.held !== st0.lip ? st0.lip : null;
  // Owner hotfix 2026-12-24 (1.0.0a): she is seen speaking only in a real lip-synced video of the line. Without
  // one (it is over, late, held or broken) she stays on her listening video: never a drawn mouth, never the
  // generic speaking loop (its mouth moves whatever the voice says).
  const st: MascotState = st0.playing === "speaking" && !lip ? { ...st0, playing: "look_up" } : st0;
  const key = CLIP[st.playing];
  const info = manifest.clips[key];
  const still = manifest.still.host;
  const base = { state: st0.playing, still };
  if (!settings.clips) return { ...base, clip: null, src: null, loop: false, from: 0, rate: 1, volume: 0 };
  if (lip) return { ...base, clip: "speaking", src: lip, loop: false, from: 0, rate: settings.rate, volume: 0 };
  // Her still pose, breathing (stage.css), where no clip of hers plays: no mouth over it.
  const rest = { ...base, clip: null, src: null, loop: false, from: 0, rate: 1, volume: 0 } as const;
  // A one-shot reaction, or the serious loop where she would idle: only when that clip is bundled and plays.
  const extra = st.reaction ?? (st.serious && (st.playing === "idle" || st.playing === "look_up") ? "serious" : null);
  const standin = extra ? REACTION_STANDIN[extra] : undefined;
  const stand = standin && !st.failed.includes(standin) ? manifest.clips[standin] : undefined;
  // A stand-in pose is a short part of it (about 2 s), not the whole turn; a stand-in reaction (the nod) plays whole.
  const part = stand && standin && isPose(standin) ? { ...stand, loop: null, to: (stand.from ?? 0) + STANDIN_S } : stand ? { ...stand, loop: null } : undefined;
  const opt = extra && !st.failed.includes(extra) ? (manifest.clips[extra] ?? part) : undefined;
  if (extra && opt && !opt.tier) return { ...base, clip: key, src: opt.file, loop: opt.loop !== null, from: opt.from ?? 0, to: opt.to, fit: opt.fit, rate: opt.paced ? settings.rate : 1, volume: 0 };
  if (st.failed.includes(key)) return { ...base, clip: null, src: null, loop: false, from: 0, rate: 1, volume: 0 };
  // Findings 11-12: her rest loop where she would idle or listen with the floor open, when it is bundled.
  const restKey = REST[st.playing];
  const restClip = restKey && !st.failed.includes(restKey) ? manifest.clips[restKey] : undefined;
  if (restClip) return { ...base, clip: key, src: restClip.file, loop: restClip.loop !== null, from: restClip.from ?? 0, rate: 1, volume: 0 };
  // No rest loop (missing or broken): her still pose, breathing; the nod only as a reaction (an event).
  if (key === "idle") return rest;
  const pen = info.sound?.kind === "pen" && settings.penSound ? Math.min(1, Math.max(0, settings.penVolume)) * penPassLevel(st.pass) : 0;
  return { ...base, clip: key, src: info.file, loop: info.loop !== null, from: info.from ?? 0, rate: info.paced ? settings.rate : 1, volume: pen };
}

/**
 * The colleague on video (`colleague.mode: video` only): his own two loops, or his still. `figure`: he is being
 * introduced (the opening line that names him): his own character video plays, not his still (owner
 * 2026-12-24), crossfaded in over his still once its first frame is painted (stage/Mascot.tsx).
 */
export function colleagueFrame(
  speaking: boolean,
  settings: MascotSettings,
  failed: readonly string[],
  manifest: Manifest = MANIFEST,
  mouths: Mouths = MOUTHS,
  figure = false,
): Frame {
  // At rest his still (his idle loop dips his head twice every 6 s), unless he is being introduced. Owner hotfix
  // 2026-12-24 (1.0.0a): never a drawn mouth over it; he speaks in his own speaking loop.
  if (!speaking && mouths.colleague_idle && settings.clips && !(figure && !failed.includes("colleague_idle")))
    return { state: "idle", still: manifest.still.colleague, clip: null, src: null, loop: false, from: 0, rate: 1, volume: 0 };
  const key: ClipKey = speaking ? "colleague_speaking" : "colleague_idle";
  const info = manifest.clips[key];
  const base = { state: speaking ? ("speaking" as const) : ("idle" as const), still: manifest.still.colleague };
  if (!settings.clips || failed.includes(key)) return { ...base, clip: null, src: null, loop: false, from: 0, rate: 1, volume: 0 };
  return { ...base, clip: key, src: info.file, loop: true, from: 0, rate: info.paced ? settings.rate : 1, volume: 0 };
}

/** The colleague's own character video, loaded ahead of the opening line that introduces him. */
export const COLLEAGUE_CLIPS: readonly string[] = (["colleague_idle", "colleague_speaking"] as const).map((k) => MANIFEST.clips[k].file);

/** The host's own clips, to load ahead of their first use. */
export const HOST_CLIPS: readonly string[] = [
  ...(["idle", "speaking", "notes", "check", "lookaway", "hold", "lookback"] as const).map((k) => MANIFEST.clips[k].file),
  // Findings 11-12: her rest loops replace the idle loop where they are bundled, so they are needed as early.
  ...(["rest_wait", "rest_listen"] as const).flatMap((k) => (MANIFEST.clips[k] ? [MANIFEST.clips[k].file] : [])),
  // RB-62: her notepad, shown on the first tap without waiting for the file.
  ...(MANIFEST.scenes?.notepad_show ? [MANIFEST.scenes.notepad_show.file] : []),
];

/** The clip she closes the visit with: closing her notepad when that clip is bundled, else her idle loop. */
export function finishFrame(settings: MascotSettings, failed: readonly string[], manifest: Manifest = MANIFEST): Frame {
  const close = manifest.clips.close_proud;
  const idle = frame(initialMascot, settings, manifest);
  if (!settings.clips || !close || failed.includes("close_proud")) return idle;
  return { ...idle, mouth: undefined, talking: undefined, src: close.file, loop: false, from: close.from ?? 0, to: close.to, fit: close.fit, rate: 1 };
}

/** Where the notepad is on screen for a figure drawn at `box`, from the clip's own anchor. */
export function notepadPoint(box: { left: number; top: number; width: number; height: number }, clip: ClipKey | null, manifest: Manifest = MANIFEST): { x: number; y: number } {
  const [ax, ay] = (clip ? manifest.clips[clip].notepad : undefined) ?? manifest.clips.idle.notepad ?? [0.5, 0.8];
  return { x: box.left + ax * box.width, y: box.top + ay * box.height };
}
