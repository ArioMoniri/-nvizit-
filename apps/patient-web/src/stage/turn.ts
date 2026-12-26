/**
 * The voice turn of the stage view as a pure state machine: what the host (and her colleague) say, in
 * which order, when the patient has the floor, and when the patient's words are sent. No timers, no
 * audio, no DOM: the view feeds it events (a line finished, a level reading, words heard, a tap) and
 * reads what to play and what to send. Always listening, always typable, never push-to-talk
 * (owner decisions 10, 22, 40, 53).
 */

/**
 * `signed`: pack or phrase text; `followup`: phrased live by the model, so it is asked off screen; `side`: the
 * reply to a side question or the check of an earlier yes (owner decisions 98, 99, 103, 105): said by Vela, the
 * off-screen voice (never Vida), voice only, while Viva listens; no hand-over, no return line.
 */
export type LineSource = "signed" | "followup" | "side";
/**
 * Who says a line, as the api decided (owner decisions 103, 104): `viva` (the host, on screen), `vida` (her
 * colleague) or `vela` (off screen, the on-prem voice, never lip-synced). Absent: the host.
 */
export type LineSpeaker = "viva" | "vida" | "vela";
/** Who a step is said by on the stage: the host on screen, the colleague, or Vela off screen. */
export type Voice = "host" | "colleague" | "vela";
export type ColleagueMode = "voice_only" | "video" | "off";

/** One thing to say, as the conversation gives it. */
export interface Line {
  id: number;
  text: string;
  /** A stored voice clip for exactly this text, when the server has one. */
  clip?: string | null;
  source?: LineSource;
  /** The line that asks (the answer control belongs to it). */
  question?: boolean;
  /** A lip-synced video for exactly this line, when the server has one. */
  video?: string | null;
  /** Its video was made from a voice since regenerated: the host listens while it plays (owner decision 110). */
  listen?: boolean;
  speaker?: LineSpeaker;
  /** 3f.2: Vela's signed introduction, said before anything else of hers in the turn (the return line too). */
  meet?: boolean;
  /** Hotfix 1.0.0a: a line of Viva's that Vela says, as it has no lip-synced video (still Viva's line). */
  hostLine?: boolean;
  /** One of Viva's own opening lines, where she introduces herself (owner, 1.0.0a): with no video of it, her
   *  own voice over her listening video, never Vela's. */
  intro?: boolean;
}

export type Step =
  | { kind: "say"; by: Voice; role: "line" | "handover" | "return"; line: Line }
  /** She glances at her notes before she asks. */
  | { kind: "check" }
  /** She turns toward the off-screen voice (the colleague's or Vela's) / back to the patient. */
  | { kind: "lookaway" }
  | { kind: "lookback" };

export type Phase =
  /** Nothing is said and nothing is expected. */
  | "idle"
  | "checking"
  | "speaking"
  | "lookaway"
  | "colleague"
  | "lookback"
  /** The patient has the floor and is silent. */
  | "listening"
  /** The patient is speaking. */
  | "hearing"
  /** The patient's words are with the server. */
  | "thinking";

export interface TurnSettings {
  colleagueMode: ColleagueMode;
  handoverLine: string;
  returnLine: string;
  bargeIn: boolean;
  /**
   * #443 (owner decision 210, `voice.barge_level`): while she speaks, the microphone level (0..1) the patient's
   * detected speech must clear to stop her. Absent: `BARGE_SPEECH_LEVEL`.
   */
  bargeLevel?: number;
  /** Lip-synced videos of the hand-over and return lines, where the pod has them. */
  handoverVideo?: string | null;
  returnVideo?: string | null;
  /**
   * Owner hotfix 2026-12-24 (1.0.0a): Viva is on screen (her figure and clips on), so she speaks only in a real
   * lip-synced video; a line of hers without one is Vela's. Off (no figure): her lines keep her voice.
   */
  lipOnly?: boolean;
}

export interface TurnState {
  steps: Step[];
  /** Index of the step in progress; `steps.length` once all are done. */
  at: number;
  /** The patient may answer in words now (an open question is on screen). */
  expects: boolean;
  /** The microphone is closed for privacy. */
  muted: boolean;
  /** Words of the patient heard since the last send. */
  heard: string;
  /** Consecutive loud level readings (barge-in and "is speaking"). */
  loud: number;
  /** The patient is speaking right now. */
  voiced: boolean;
  /** When the patient was last heard (ms), for the end-of-speech pause. */
  lastVoiceAt: number | null;
  /** When this answer began (ms: its first voice or words since the last send): the answer's length cap. */
  answerAt: number | null;
  /** The answer is with the server. */
  waiting: boolean;
  /** The line in progress was cut by the patient; it is not replayed unless asked. */
  interrupted: boolean;
  /** The last question was asked by the colleague: the host says the return line before she goes on. */
  owesReturn: boolean;
  /** Words ready to be sent as the patient's turn; the view sends them and reports `sent`. */
  outbox: string | null;
  /** Negative ids for the lines the stage adds itself (hand-over, return). */
  own: number;
  /**
   * #443: the step the patient's voice cut (no words yet, no touch). If no words come within `RESUME_MS`
   * of the voice ending (a cough, a door, a sound taken for a voice), her script goes on from the first
   * question at or after it, so the question is always said.
   */
  cutAt?: number | null;
  /** When that voice cut her line (the tick's clock): her question is said by `RESUME_MAX_MS` after it at the latest. */
  cutTime?: number | null;
  /**
   * Only words stop her (a tap always does): set by a touched or typed answer (the patient answers by touch, so
   * the lines that answer it are never cut by a sound) and by a question said again after a cut with no words.
   * A sound that brought no words (a beep, a steady noise, a door) then never cuts her line; the next spoken
   * answer clears it.
   */
  wordsOnly?: boolean;
  /**
   * v1.0.1 (owner, C-MED): a press that cut her line but is not an answer (the dock's or the stage's empty space,
   * a finger that slid off, a tap the settle guard voided). The step it cut: if nothing follows for
   * `RESUME_MAX_MS`, her question is said again, once per batch of lines. Cleared by an answer, words, the
   * patient's voice, the keyboard, typing or a control the press used.
   */
  pressAt?: number | null;
  /** When the tick first saw that press (the tick's clock). */
  pressTime?: number | null;
  /** Her question was already said again after a stray press in this batch of lines. */
  reasked?: boolean;
}

export const initialTurn: TurnState = {
  steps: [],
  at: 0,
  expects: false,
  muted: false,
  heard: "",
  loud: 0,
  voiced: false,
  lastVoiceAt: null,
  answerAt: null,
  waiting: false,
  interrupted: false,
  owesReturn: false,
  outbox: null,
  own: -1,
};

/** Mic level (0..1) that counts as speech while nobody else speaks, and the higher bar while the host does. */
export const VOICE_LEVEL = 0.18;
export const BARGE_LEVEL = 0.3;
/**
 * #443: with the voice activity detector, the patient's speech stops her at this level (0..1; about -28 dBFS):
 * a patient speaking normally at the booth. Her own voice is taken out of the microphone by the browser's echo
 * cancelling, and what is left is never the detector's speech at this level. `BARGE_LEVEL` stays the bar of
 * the level alone (no detector), which cannot tell a voice from a loud room.
 */
export const BARGE_SPEECH_LEVEL = 0.12;
/** #443: after the patient's voice cut her and stopped, how long words may still come before her question is said again. */
export const RESUME_MS = 4000;
/**
 * The longest the question waits after a cut that brought no words, even while the sound goes on (a steady
 * noise never "ends"): then it is said, and only words or a tap stop it.
 */
export const RESUME_MAX_MS = 4000;

/**
 * #443: whether a microphone reading is the patient taking the floor over her voice: the detector's speech at
 * the barge-in level, or (no detector) a level over `BARGE_LEVEL`.
 */
export function overHer(level: number, speech: boolean | undefined, settings: Pick<TurnSettings, "bargeLevel">): boolean {
  if (speech === undefined) return level > BARGE_LEVEL;
  return speech && level > (settings.bargeLevel ?? BARGE_SPEECH_LEVEL);
}
/** Level readings in a row before it counts (about 180 ms at the microphone's 60 ms cadence). */
export const VOICE_FRAMES = 3;
/** Silence after the last heard word before a spoken answer is sent on its own. */
export const COMMIT_PAUSE_MS = 1800;
/** The open story gets a longer pause: people stop to think while they tell it. */
export const STORY_PAUSE_MS = 3500;
/**
 * The safety net: an answer ends anyway once it has lasted `voice.answer_max_s` (the tick's `maxMs`, default
 * 20 s; the open story, where people speak at length, four times as long), whatever is heard. A sound that is
 * not a voice (a beep, an alarm, a hum: lib/vad.ts) never counts as speaking, so the usual pause ends the
 * answer; nothing ends it early while the patient is speaking.
 */
export const ANSWER_MAX_MS = 20_000;
export const STORY_MAX_FACTOR = 4;

export type TurnEvent =
  /** New lines from the conversation; they replace whatever was still to be said (latest wins). */
  | { type: "lines"; lines: Line[]; settings: TurnSettings }
  /** The step in progress finished (the voice ended, the clip ended, or its time ran out). */
  | { type: "stepDone"; at: number }
  /** Whether the question on screen takes words. */
  | { type: "expect"; on: boolean }
  /**
   * A microphone reading: its level and, from the booth's voice activity detector (lib/vad.ts), whether
   * it is speech. With `speech` the patient speaks only when the detector says so (a loud room, a door or
   * a cough is not the patient's turn); without it (an older caller) the level alone decides.
   */
  | { type: "level"; level: number; at: number; settings: TurnSettings; speech?: boolean; sustained?: boolean }
  /** The transcript so far (partial or final), whole. */
  | { type: "heard"; text: string; at: number; settings: TurnSettings }
  /**
   * A touch or a key anywhere in the conversation. `press`: a pointer press that is not yet known to answer (the
   * dock or the stage); without it (the keyboard, typing, the view's own hush) nothing is said again after it.
   */
  | { type: "tap"; settings: TurnSettings; press?: boolean }
  /** The press reached a control (a tick, a stepper, a menu): it was the patient's own act, nothing is said again. */
  | { type: "pressUsed" }
  /** Time passes; `story` picks the longer pause. */
  | { type: "tick"; at: number; story?: boolean; maxMs?: number }
  /** "Bitirdim": send what was heard now. */
  | { type: "finish" }
  /**
   * The view sent something (heard words, typed words or a tapped answer). `tapped`: by touch or the keyboard,
   * so the lines that answer it are stopped only by words or a tap (`wordsOnly`).
   */
  | { type: "sent"; tapped?: boolean }
  /**
   * #429: the patient took the keyboard (or the words were otherwise set aside): what was being heard is
   * dropped, nothing goes to the outbox, and the floor stays open (no wait for the server).
   */
  | { type: "drop" }
  /** The server answered or the request failed: the floor is free again. */
  | { type: "settled" }
  | { type: "mute"; on: boolean }
  /** What was heard is dropped unsent: it was heard too poorly (the patient is asked to say it again). */
  | { type: "drop" };

/** Letters and digits only, lower case: enough to tell an echo of the host's own line from an answer. */
function bare(text: string): string {
  return text
    .toLocaleLowerCase("tr")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

/**
 * The microphone heard the booth's own voice: every heard word is a word of the line being said. Such
 * words are never an answer and never a barge-in (decision 22).
 */
export function isEcho(heard: string, speaking: string): boolean {
  const h = bare(heard);
  if (!h) return true;
  const line = ` ${bare(speaking)} `;
  if (line.includes(` ${h} `)) return true;
  const words = new Set(line.split(" ").filter(Boolean));
  return h.split(" ").every((w) => words.has(w));
}

/** After her aside (a line outside the turn) stops sounding, how long its words may still come back from the speech service. */
export const ECHO_TAIL_MS = 4000;

/**
 * The speech service gave back her own aside (her hearing line, said over the open question with the microphone
 * open): while it sounds, any text made only of its words; for `ECHO_TAIL_MS` after it stopped (`sinceEnd`), the
 * same but at least two of its words, so a patient's one-word answer that happens to be one of hers ("bir")
 * still counts. Anything else (other words, or later) is the patient's. Never sounded: never an echo.
 */
export function isAsideEcho(heard: string, said: string, sounding: boolean, sinceEnd: number | null): boolean {
  const h = bare(heard);
  if (!h || !isEcho(heard, said)) return false;
  if (sounding) return true;
  if (sinceEnd === null || sinceEnd > ECHO_TAIL_MS) return false;
  return h.split(" ").length >= Math.min(2, bare(said).split(" ").length);
}

/**
 * Who says a line on the stage (owner decisions 103, 104): Vela whenever the api says so (whatever the
 * colleague setting: the host never voices a line that is not hers); the colleague for her own lines and,
 * from an api that names no speaker, for a follow-up while she is switched on; else the host.
 */
export function voiceOf(line: Line, settings: TurnSettings): Voice {
  if (line.speaker === "vela") return "vela";
  const colleague = line.speaker === "vida" || (line.speaker === undefined && line.source === "followup");
  return colleague && settings.colleagueMode !== "off" ? "colleague" : "host";
}

/**
 * Who is really heard for a planned step (owner decisions 103, 104): Vida speaks only through one of his own
 * cached clips (he has them for a limited set of follow-up questions), so a colleague line without a clip is
 * Vela's; a host line without a clip that the api had Vela voice (`tts`) is Vela's too, and so is a line whose
 * own clip could not be played here and was said live by Vela instead (owner addendum 2026-12-22, item 7;
 * #318's fallback). The speaker card and the figures follow this, never the plan alone. Owner decision 202: a line the api
 * had Vida say live (`tts` "vida": the told confirmations, in his own on-prem voice) is his, whoever it was
 * planned for (Vela too: a line of Viva's with no video is planned for her under hotfix 1.0.0a).
 */
export function heardVoice(by: Voice, clip: string | null | undefined, tts?: LineSpeaker): Voice {
  // Decision 202 with hotfix 1.0.0a: a told confirmation with no video of Viva's is planned for Vela (`hostLine`),
  // but the api has Vida say it: his voice is heard, so his card and figure, never Vela's badge.
  if (tts === "vida" && !clip) return "colleague";
  if (by === "vela" || tts === "vela") return "vela";
  if (clip) return by;
  return by === "colleague" ? "vela" : "host";
}

/** A line asked from off screen: the host hands over, turns toward the voice, and back after it. */
function asksOffscreen(line: Line, settings: TurnSettings): boolean {
  return voiceOf(line, settings) !== "host" && (line.source === "followup" || !!line.question);
}

/**
 * 3f.2 (owner) with hotfix 1.0.0a: where Vela's introduction goes in a batch of lines (before the first thing
 * of hers the turn will say), or -1 when nothing of hers is said. Lines of Viva's without a real lip-synced video,
 * and the hand-over and return lines without theirs, are hers when `lipOnly` is on.
 */
export function velaIntroAt(lines: readonly Line[], settings: TurnSettings, owesReturn: boolean): number {
  const moved = (video: string | null | undefined) => !!settings.lipOnly && !video;
  const withColleague = settings.colleagueMode !== "off";
  if (owesReturn && withColleague && lines.length > 0 && settings.returnLine.trim() && moved(settings.returnVideo)) return 0;
  return lines.findIndex(
    (l) =>
      l.speaker === "vela" ||
      l.source === "side" ||
      (!!settings.lipOnly && !l.intro && voiceOf(l, settings) === "host" && (!l.video || !!l.listen)) ||
      (asksOffscreen(l, settings) && withColleague && !!settings.handoverLine.trim() && moved(settings.handoverVideo)),
  );
}

/** The steps for a batch of lines: who says what, with the hand-over around a question asked off screen. */
export function plan(lines: readonly Line[], settings: TurnSettings, owesReturn: boolean, own: number): { steps: Step[]; own: number } {
  const steps: Step[] = [];
  let next = own;
  const mine = (text: string, video?: string | null): Line => ({ id: next--, text, source: "signed", ...(video ? { video } : {}) });
  const withColleague = settings.colleagueMode !== "off";
  /**
   * Owner hotfix 2026-12-24 (1.0.0a): Viva speaks only in a real lip-synced video of the line. A line of hers
   * without one (none rendered, or stale against its regenerated voice) is said by Vela, voice only, live in her
   * voice (not Viva's clip), while Viva stays on her own idle or listening video: never a drawn mouth.
   */
  const hostSay = (role: "line" | "return" | "handover", line: Line): Step =>
    !settings.lipOnly || (line.video && !line.listen) || line.intro ? { kind: "say", by: "host", role, line } : { kind: "say", by: "vela", role, line: { ...line, video: null, clip: null, hostLine: true } };
  // 3f.2 with 1.0.0a: her introduction comes before a return line that is hers now (no video of Viva's for it).
  if (lines[0]?.meet) steps.push({ kind: "say", by: "vela", role: "line", line: { ...lines[0], video: null } });
  if (owesReturn && withColleague && lines.length > 0 && settings.returnLine.trim()) {
    steps.push(hostSay("return", mine(settings.returnLine.trim(), settings.returnVideo)));
  }
  lines.forEach((line, i) => {
    if (i === 0 && line.meet) return;
    if (line.source === "side") {
      // Owner decision 105: a side line is Vela's (its speaker comes from the api's single rule), voice only.
      steps.push({ kind: "say", by: "vela", role: "line", line: { ...line, video: null } });
      return;
    }
    const by = voiceOf(line, settings);
    // Never a lip-synced video for a voice that is not the host's.
    const said = by === "host" ? line : { ...line, video: null };
    if (asksOffscreen(line, settings)) {
      if (withColleague && settings.handoverLine.trim()) steps.push(hostSay("handover", mine(settings.handoverLine.trim(), settings.handoverVideo)));
      steps.push({ kind: "lookaway" });
      steps.push({ kind: "say", by, role: "line", line: said });
      steps.push({ kind: "lookback" });
      return;
    }
    if (by !== "host") {
      steps.push({ kind: "say", by, role: "line", line: said });
      return;
    }
    // She looks at her notes before the question she asks herself (not before every lead-in).
    const step = hostSay("line", line);
    if (step.kind === "say" && step.by === "host" && line.question && i === lines.findIndex((l) => l.question)) steps.push({ kind: "check" });
    steps.push(step);
  });
  return { steps, own: next };
}

export function currentStep(st: TurnState): Step | null {
  return st.steps[st.at] ?? null;
}

/** The line on screen: the one being said, else the last one said. */
export function shownStep(st: TurnState): Extract<Step, { kind: "say" }> | null {
  for (let i = Math.min(st.at, st.steps.length - 1); i >= 0; i -= 1) {
    const s = st.steps[i]!;
    if (s.kind === "say") return s;
  }
  // A look-away comes before the colleague's line: nothing new is shown until he speaks.
  return null;
}

export function phaseOf(st: TurnState): Phase {
  const step = currentStep(st);
  if (step) {
    if (step.kind === "check") return "checking";
    if (step.kind === "lookaway") return "lookaway";
    if (step.kind === "lookback") return st.voiced || st.heard ? "hearing" : "lookback";
    // An off-screen voice (the colleague's or Vela's): she turns toward it and takes notes; while Vela
    // answers a side question (no hand-over, no turn) she simply listens (owner decisions 103-105).
    if (step.by === "host") return "speaking";
    return step.by === "vela" && step.line.source === "side" ? "listening" : "colleague";
  }
  if (st.waiting) return "thinking";
  if (st.voiced || st.heard) return st.expects && !st.muted ? "hearing" : "idle";
  return st.expects && !st.muted ? "listening" : "idle";
}

/** The patient takes the floor: whatever was being said stops, the rest of the script is dropped. */
function bargeIn(st: TurnState): TurnState {
  if (st.at >= st.steps.length) return st;
  // A line of Viva's said by Vela (1.0.0a) asks nothing from off screen: no return line is owed for it.
  const asked = st.steps.some((s) => s.kind === "say" && s.by !== "host" && !s.line.hostLine && s.role === "line");
  return { ...st, at: st.steps.length, interrupted: true, owesReturn: st.owesReturn || asked };
}

function speakingText(st: TurnState): string | null {
  const step = currentStep(st);
  return step?.kind === "say" ? step.line.text : null;
}

export function turnReducer(st: TurnState, e: TurnEvent): TurnState {
  switch (e.type) {
    case "lines": {
      if (e.lines.length === 0) return st;
      const { steps, own } = plan(e.lines, e.settings, st.owesReturn, st.own);
      const followup = e.settings.colleagueMode !== "off" && e.lines.some((l) => asksOffscreen(l, e.settings));
      return { ...st, steps, own, at: 0, cutAt: null, cutTime: null, pressAt: null, pressTime: null, reasked: false, waiting: false, interrupted: false, owesReturn: followup, heard: "", loud: 0, voiced: false, lastVoiceAt: null, answerAt: null, outbox: null };
    }
    case "stepDone":
      return e.at === st.at && st.at < st.steps.length ? { ...st, at: st.at + 1 } : st;
    case "expect":
      return st.expects === e.on ? st : { ...st, expects: e.on };
    case "mute":
      return { ...st, muted: e.on, heard: e.on ? "" : st.heard, voiced: false, loud: 0, ...(e.on ? { answerAt: null } : {}) };
    case "level": {
      if (st.muted) return st;
      const speaking = speakingText(st) !== null;
      const bar = speaking ? BARGE_LEVEL : VOICE_LEVEL;
      // With the detector, speech is its decision (its own onset is already ~40 ms); while she speaks it
      // must also clear the barge-in level (`voice.barge_level`, #443), so what is left of her own voice in the
      // microphone never cuts her off, and a patient speaking normally does at once.
      // While she speaks, only sustained speech (`sustained`, hooks/useStt.ts) counts: a beep or a click the
      // detector takes for a voice for a frame or two never cuts her line.
      const over = e.speech === undefined ? undefined : e.speech && e.sustained !== false;
      const loud = e.speech === undefined ? (e.level > bar ? st.loud + 1 : 0) : speaking ? (overHer(e.level, over, e.settings) ? VOICE_FRAMES : 0) : e.speech ? VOICE_FRAMES : 0;
      const voiced = loud >= VOICE_FRAMES;
      // A voice that stopped before any words came is not an answer begun: the length cap's clock starts again
      // with the next voice (or words), never from a cough long before the patient answers.
      if (!voiced) return loud === st.loud && !st.voiced ? st : { ...st, loud, voiced: false, ...(st.heard ? {} : { answerAt: null }) };
      // While she still speaks and barge-in is off (or only words may stop her), a loud room is not the patient's turn.
      if (speaking && (!e.settings.bargeIn || st.wordsOnly)) return { ...st, loud };
      const s = speaking && e.settings.bargeIn ? { ...bargeIn(st), cutAt: st.at, cutTime: e.at } : st;
      // The patient's voice: an answer may be begun, so a stray press before it is never followed by her question.
      return { ...s, loud, voiced: true, lastVoiceAt: e.at, answerAt: s.answerAt ?? e.at, pressAt: null, pressTime: null };
    }
    case "heard": {
      if (st.muted || st.waiting) return st;
      const said = speakingText(st);
      if (said !== null) {
        if (isEcho(e.text, said) || !e.settings.bargeIn) return st;
        return { ...bargeIn(st), cutAt: null, cutTime: null, pressAt: null, pressTime: null, heard: e.text, lastVoiceAt: e.at, answerAt: st.answerAt ?? e.at };
      }
      if (e.text === st.heard) return st;
      const words = !!e.text.trim();
      return { ...st, cutAt: words ? null : st.cutAt, cutTime: words ? null : st.cutTime, ...(words ? { pressAt: null, pressTime: null } : {}), heard: e.text, lastVoiceAt: e.at, answerAt: st.answerAt ?? e.at };
    }
    case "tap": {
      const speaking = speakingText(st) !== null && e.settings.bargeIn;
      const cut = speaking ? bargeIn(st) : st;
      // A stray press that cut her line may be followed by her question (once); any other tap cancels that.
      const press = e.press && speaking && !st.reasked ? { pressAt: st.at, pressTime: null } : e.press && st.pressAt != null ? {} : { pressAt: null, pressTime: null };
      return { ...cut, ...(cut.cutAt != null ? { cutAt: null, cutTime: null } : {}), ...press };
    }
    case "pressUsed":
      return st.pressAt == null ? st : { ...st, pressAt: null, pressTime: null };
    case "tick": {
      // v1.0.1: a stray press cut her line and nothing followed: her question is said again, once in this batch.
      if (st.pressAt != null) {
        if (st.pressTime == null) return { ...st, pressTime: e.at };
        if (e.at - st.pressTime >= RESUME_MAX_MS && !st.heard.trim() && !st.voiced && st.outbox === null && !st.waiting) {
          const q = st.steps.findIndex((x, i) => i >= st.pressAt! && x.kind === "say" && x.line.question);
          return q < 0
            ? { ...st, pressAt: null, pressTime: null }
            : { ...st, at: q, pressAt: null, pressTime: null, reasked: true, cutAt: null, cutTime: null, wordsOnly: true, interrupted: false, voiced: false, loud: 0, lastVoiceAt: null, answerAt: null };
        }
      }
      // #443: her line was cut by a voice that brought no words: her question is said after all.
      // A sound that does not end (a steady noise) holds it back `RESUME_MAX_MS` at most; the question said
      // again is then stopped only by words or a tap, so the same sound cannot cut it once more.
      const ended = !st.voiced && st.lastVoiceAt !== null && e.at - st.lastVoiceAt >= RESUME_MS;
      const overdue = st.cutTime != null && e.at - st.cutTime >= RESUME_MAX_MS;
      if (st.cutAt != null && !st.heard.trim() && st.outbox === null && !st.waiting && (ended || overdue)) {
        const q = st.steps.findIndex((x, i) => i >= st.cutAt! && x.kind === "say" && x.line.question);
        return q < 0
          ? { ...st, cutAt: null, cutTime: null }
          : { ...st, at: q, cutAt: null, cutTime: null, wordsOnly: true, interrupted: false, voiced: false, loud: 0, lastVoiceAt: null, answerAt: null };
      }
      if (st.outbox || st.waiting || !st.heard.trim() || st.lastVoiceAt === null || st.at < st.steps.length) return st;
      const pause = e.story ? STORY_PAUSE_MS : COMMIT_PAUSE_MS;
      if (!st.voiced && e.at - st.lastVoiceAt >= pause) return { ...st, outbox: st.heard.trim() };
      // The safety net: no sound holds the answer open past its length cap.
      const max = (e.maxMs ?? ANSWER_MAX_MS) * (e.story ? STORY_MAX_FACTOR : 1);
      if (st.answerAt !== null && e.at - st.answerAt >= max) return { ...st, outbox: st.heard.trim() };
      return st;
    }
    case "finish":
      return st.heard.trim() && !st.waiting ? { ...st, outbox: st.heard.trim() } : st;
    case "sent":
      return { ...bargeIn(st), cutAt: null, cutTime: null, pressAt: null, pressTime: null, wordsOnly: !!e.tapped, interrupted: false, heard: "", outbox: null, voiced: false, loud: 0, lastVoiceAt: null, answerAt: null, waiting: true };
    case "drop":
      return st.heard || st.outbox !== null || st.voiced || st.loud || st.lastVoiceAt !== null ? { ...st, heard: "", outbox: null, voiced: false, loud: 0, lastVoiceAt: null, answerAt: null, pressAt: null, pressTime: null } : st.pressAt != null ? { ...st, pressAt: null, pressTime: null } : st;
    case "settled":
      return st.waiting ? { ...st, waiting: false } : st;
    case "drop":
      return st.heard || st.outbox || st.voiced ? { ...st, heard: "", outbox: null, voiced: false, loud: 0, lastVoiceAt: null, answerAt: null, pressAt: null, pressTime: null } : st.pressAt != null ? { ...st, pressAt: null, pressTime: null } : st;
  }
}
