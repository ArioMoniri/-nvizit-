"use client";
import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState, type ReactNode } from "react";
import { Button, usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { speechAllowed } from "@/i18n/legal";
import type { ScreenProps } from "@/booth/types";
import { hostLines, type Presentation } from "@/lib/presentation";
import type { Question } from "@/lib/schemas";
import { configureSizes, stepTextLevel, useTextLevel } from "@/lib/textSize";
import { RATE_STEPS, configureSpeechRate, getRateStops, stepSpeechRate, useSpeechRate } from "@/lib/speechRate";
import { api } from "@/lib/api";
import { useStt } from "@/hooks/useStt";
import { usePublishPresence } from "@/components/presence";
import { Dialog } from "@/components/Dialog";
import { DepartmentPicker } from "@/components/DepartmentPicker";
import { bindLineTiming, lineShown, setLineItem } from "@/lib/lineTiming";
import { exampleChips, fold, intentOf, isStepper, isZeroToTen, replyYesNo, toldConfirm, valueLabel } from "@/chat/answer";
import { FactsCard } from "@/chat/ChatScreen";
import { EntryChips } from "@/chat/EntryChips";
import { ListReplyCard } from "@/chat/ListReplyCard";
import { forFixing, hasVague, listKind } from "@/chat/entries";
import { asksConfirm, deptName, type Ask, type Msg, type Phrases } from "@/chat/model";
import { useConversation, type ConversationIo } from "@/chat/useConversation";
import { useSpeech } from "@/chat/useSpeech";
import { voiceSounding } from "@/lib/voiceClock";
import { DatePick, OnsetStrip, PageCounts, ScaleRow, Stepper, isOnset } from "@/chat/widgets";
import { pageAnswers, type PageAnswer } from "@/stage/pageCounts";
import { Key, Listening, MicMark, MicReasonTip, Options, TypeTray, YesNo, useMicReason, type Option } from "./Dock";
import { BodyMap } from "./BodyMap";
import { CelebrationLayer } from "./Celebration";
import { Glass } from "./Glass";
import { sentFromField, type HeardDraft } from "./heardDraft";
import { heardCodes, micOpen, routeHeard, stillCurrent, type Heard, type ShownChoice } from "./inputMode";
import type { SttWord } from "@/lib/schemas";
import { PARTICLE_GAP_MS, answerKind, minutesShown, reward, ringFill, type Gate, type Reward } from "./celebrate";
import { keyAction } from "./keyboardFirst";
import { Mascot } from "./Mascot";
import { ReportLine } from "./ReportLine";
import { MicNotice } from "./MicNotice";
import { boothErrorSigned } from "./tcErrors";
import { ReportIssueButton } from "./ReportIssueButton";
import { HistoryBody, Journey, Sheet, SheetHead, SizeBody, SummaryBody, type Note } from "./Panels";
import { Notepad } from "./Notepad";
import { TurnPad } from "./TurnPad";
import { turnScene } from "./turnPad";
import { LIFT_RATE, LOWER_RATE, type PadMode } from "./notepad";
import { NOTEPAD_WORDS } from "./notepadWords";
import { sceneClip } from "./scene";
import { NoteNotch } from "./Notch";
import { SpeakerCard } from "./Voice";
import { castOf, introduced, openingLines, speakerOf } from "./cast";
import { noteSound, useTabletTaps } from "./tablet";
import { StageRoot, Words, lowPower } from "./StageRoot";
import { Ico } from "./icons";
import { iconSrc } from "./optionIcons";
import { idleStep, initialIdle, playable, seedOf, seeded, type IdleClock, type IdleEvent } from "./idleMotion";
import { COLLEAGUE_CLIPS, HOST_CLIPS, MANIFEST, colleagueFrame, frame, initialMascot, mascotReducer, type ClipInfo, type Frame, type MascotSettings } from "./mascot";
import { markQuiet, markRecorded, markStageIntro, markVelaMet, stageIntroSeen, toldQuiet, velaMet } from "./session";
import { tcIntroSaid } from "./useTcIntro";
import { BARGE_LEVEL, currentStep, heardVoice, initialTurn, isAsideEcho, overHer, phaseOf, shownStep, turnReducer, velaIntroAt, voiceOf, type Line, type Step, type TurnSettings, type Voice } from "./turn";
import { distanceHint, hearingLine, poorReason, type HearingKey, type HearingVerdict } from "./hearing";
import { countHearing } from "./hearingCount";
import { distanceOf, qualityOf } from "@/lib/vad";
import { lipsFallback, useLineVideos } from "./lineVideos";
import { isBodySiteItem } from "./bodymap/sites";
import { OPTIONS_AFTER_MS, optionsNow as revealNow, optionsShown as revealed, voiceAsking } from "./optionsReveal";
import { useSettledTaps } from "./settleGuard";
import { useStageLayout } from "./useStageLayout";
import { useEdgeGlow } from "./edgeGlow";
import { VoiceMound } from "./VoiceMound";
import { completingAnswer, historyOf, journeyOf, litWords, newlyComplete, padSheetOf, readingMs } from "./view";

/** Step lengths of the choreography (ms at natural speed): the glance at her notes, the turn away, the turn back. */
const STEP_MS = { check: 950, lookaway: 1300, lookback: 600 } as const;
/** A line with a voice is never on screen for less than this share of its reading time. */
const MIN_SHOWN = 0.6;
/** The section-complete moment: its motion is over by 1.2 s; it then stands still until this, or until the patient speaks or touches. */
const MOMENT_MS = 2600;
/** A wait for the server shorter than this shows nothing; past the second she says it took long. */
const THINK_MS = 600;
const THINK_LONG_MS = 12_000;
/** The kiosk has no hardware keys: at this width the typing sheet carries its own keyboard. */
const OSK_MIN_WIDTH = 700;
const INTRO_BASE = -1000;
/** The id of Vela's introduction said ahead of her first line in a visit whose opening did not say it (3f.2). */
const VELA_MEET_ID = -2000;
/** Ids of the lines she says about how she hears (spoken asides, never part of the conversation). */
const ASIDE_BASE = -500_000;
/** The booth heard a too-far or too-close voice and the relay gave no transcript within this long: she says so. */
const UNHEARD_MS = 2_000;
/** Findings 11-12: how often her idle clock is looked at (stage/idleMotion.ts). */
const IDLE_TICK_MS = 1_000;
/** At most one hearing line per question, and none within this long of the last. */
const HEARING_GAP_MS = 15_000;
/** A hearing line not said within this long of its verdict (her line went on, the answer was sent) is dropped. */
const HEARING_WAIT_MS = 8_000;
/** #472: how long after the keyboard opened the words of what was being said may still come into the field. */
const CARRY_MS = 6_000;

/** The size sample's letters, in the session's script (a sample of letters, not a word). */
/** The size sheet's sample card: a real answer of the packs ("Hap", medicine_form) with its picture. */
const SIZE_SAMPLE: Partial<Record<string, string>> = { tr: "Hap", en: "Tablets", ru: "Таблетки", ar: "حبوب" };
/** Voice P0 (kit 3f): her hearing lines in one visit at most (one per screen at most). */
const HEARING_MAX_PER_VISIT = 3;
/** Voice P0: a reading of a stretch that ended this soon after her own voice was sounding is her echo, not the patient. */
const HEARING_ECHO_MS = 2_500;

// #442: "tools" (the question page's reading speed and "Yoruldum, burada bitirelim") took the history button's place.
type Sheets = "summary" | "history" | "size" | "tools" | null;
/** #440: the sharp notepad clips, read once from the stage clip manifest (null without them). */
const TURN = turnScene();
interface DockSpec {
  kind: "cta" | "listen" | "yn" | "opts" | "type" | "card" | "keys" | "none";
  node: ReactNode;
  alt?: { label: string; onClick: () => void } | null;
  /** #429: the choice controls drawn (what a spoken answer may show pressed). */
  shown?: ShownChoice;
  /** The body map is up and holds the replay key in its own controls row (owner 2026-12-26: never under its chips). */
  replayInMap?: boolean;
}

/**
 * The stage: a call with the host. The same conversation as the chat view (one controller, the same API
 * calls and answer bodies), shown as her standing in the page, her words as large type lit in time with
 * her voice, and ONE glass shape that changes form for the answer. The microphone listens the whole time
 * and typing is always one tap away; the patient may cut in at any moment by voice or touch.
 */

/** The longest the finish's next question waits for the fatigue_ok line to be said (owner, bundle 2). */
export const FATIGUE_WAIT_MS = 12_000;

export default function StageScreen({
  sessionId,
  state,
  booth,
  act,
  refresh,
  busy,
  voiceAllowed,
  consents,
  presence,
  phrases,
  presentation,
  children,
  notice,
}: ScreenProps & { phrases: Phrases | null; presentation: Presentation; children?: ReactNode; /** The booth's error notice: it stands in her words' lane, under them, never over the keys. */ notice?: ReactNode }) {
  const { t, lang } = useI18n();
  const s = t.stage;
  const reduced = usePrefersReducedMotion();
  const io = useRef<ConversationIo>({ hush: () => undefined, cancelRecording: () => undefined, focus: () => undefined, tired: () => undefined });
  const convo = useConversation({ sessionId, state, booth, act, refresh, voiceAllowed, phrases }, io, 0);
  const { chat, dispatch, copy, holding } = convo;

  // The host's voice: in the cloud only with the AI / abroad consent (owner decision, G14); on the pod the voice
  // is the hospital's own and needs none (src/i18n/legal.ts).
  const maySpeak = speechAllowed(consents, booth.deployment);
  const speech = useSpeech(maySpeak, lang, false, { sessionId, screen: "question", source: "none" });
  const { say: speak, stop: hush, progress: voiceProgress } = speech;
  useEffect(() => configureSpeechRate(presentation.voice), [presentation.voice]);
  useEffect(() => configureSizes(presentation.stage), [presentation.stage]);
  const textLv = useTextLevel();
  const rate = useSpeechRate();

  // Lip-synced videos of the lines she says, where the pod has one (played with the voice clip, same rate).
  // The host's and the colleague's lines in the patient's language (owner decision 144).
  const lines = useMemo(() => hostLines(presentation, lang), [presentation, lang]);
  const spokenTexts = useMemo(
    () => [
      ...lines.intro_lines,
      lines.handover_line,
      lines.return_line,
      ...chat.msgs.flatMap((m) => (m.from === "assistant" ? [m.text] : [])),
    ],
    [lines, chat.msgs],
  );
  const lineVideos = useLineVideos(spokenTexts);
  const { videoFor } = lineVideos;
  const settings = useMemo<TurnSettings>(
    () => ({
      colleagueMode: presentation.colleague.mode,
      handoverLine: lines.handover_line,
      returnLine: lines.return_line,
      bargeIn: presentation.voice.barge_in,
      bargeLevel: presentation.voice.barge_level,
      handoverVideo: videoFor(lines.handover_line.trim()),
      returnVideo: videoFor(lines.return_line.trim()),
      // Owner hotfix 2026-12-24 (1.0.0a): with her figure on screen, no lip-synced video means Vela says the line.
      lipOnly: presentation.mascot.enabled && presentation.mascot.clips_enabled,
    }),
    [presentation, lines, videoFor],
  );
  const [turn, send] = useReducer(turnReducer, initialTurn);
  const [mascot, toMascot] = useReducer(mascotReducer, initialMascot);
  const [sheet, setSheet] = useState<Sheets>(null);
  /** RB-62: the summary is closing and she is lowering her notepad (it goes once she has). */
  const [padOut, setPadOut] = useState(false);
  if (padOut && sheet !== "summary") setPadOut(false);
  /** Her notepad clip did not come on screen in time: the still of the held pose stands in for this showing. */
  const [padStall, setPadStall] = useState(false);
  if (padStall && sheet !== "summary") setPadStall(false);
  const [weak] = useState(lowPower);
  const [kb, setKb] = useState(false);
  /** The typed answer was opened by a key from a physical keyboard (stage/keyboardFirst.ts): its keys are kept. */
  const keyedRef = useRef(false);
  useEffect(() => {
    if (!kb) keyedRef.current = false;
  }, [kb]);
  const [typed, setTyped] = useState("");
  // #472: the field's text where an effect or a handler made before the last render needs it.
  const typedRef = useRef("");
  /**
   * #472: words of the patient still on their way when the keyboard opened: until `until`, each final that
   * comes in is put in the field after `before` (what was typed), as long as the field still shows what we put
   * there (`shown`): a patient who edits or sends ends it.
   */
  const carrying = useRef<{ before: string; until: number; shown: string } | null>(null);
  useLayoutEffect(() => {
    typedRef.current = typed;
  });
  // What we heard (RB-67): the transcript waiting in the field for the patient to correct or send. It goes
  // with the field: closed any other way than by sending, the field's words are the patient's own.
  const [heardDraft, setHeardDraft] = useState<HeardDraft | null>(null);
  if (!kb && heardDraft) setHeardDraft(null);
  // Owner request 2026-12-24: what was heard is shown with «Düzenle»; the keyboard comes only on that tap.
  const [heldReview, setHeldReview] = useState(false);
  if (heldReview && !heardDraft) setHeldReview(false);
  /** #429: an option named by voice, shown pressed on the tiles until it is sent (or a tap replaces it). */
  const [heardPick, setHeardPick] = useState<(Heard & { codes: string[]; sttRunId: string | null; audio: Promise<Blob | null>; words: SttWord[] }) | null>(null);
  const [focusKey, setFocusKey] = useState(0);
  const [tired, setTired] = useState(false);
  /**
   * Owner bug (hotfix 1.0.0a): the tired offer showed the free-text field with what the microphone heard
   * («Efendim?») held in it, and the keyboard. Under the offer only its two answers count: the heard words
   * and the keyboard are dropped as it opens, and a spoken reply is only its yes («Evet, bitirelim») or its
   * no («Devam edelim»); anything else repeats the question, never goes to the field.
   */
  const tiredOpen = useRef(false);
  const openTired = useRef<() => void>(() => undefined);
  /** The fatigue_ok line being said before the finish's next question is shown (see confirmTired). */
  const finishAfter = useRef<{ text: string; done: () => void } | null>(null);
  const fatigueSeen = useRef(false);
  const confirmTired = useRef<() => void>(() => undefined);
  // RB-57: the "report a problem" sheet (with `reports.enabled`); the lines measured belong to this session.
  const [reporting, setReporting] = useState(false);
  const reportEntry = useRef<HTMLButtonElement | null>(null);
  /** What she says about how she hears the patient (`hearing.prompts`), spoken over the open question. */
  const [aside, setAside] = useState<{ id: number; text: string } | null>(null);
  const asideSeq = useRef(ASIDE_BASE);
  useEffect(() => {
    bindLineTiming(sessionId);
    return () => bindLineTiming(null);
  }, [sessionId]);
  const questionId = state.question?.item_id ?? null;
  useEffect(() => setLineItem(questionId), [questionId]);
  // #429: a reading kept for a question that is no longer on screen is dropped, never sent to the next one.
  if (heardPick && !stillCurrent(heardPick, questionId)) setHeardPick(null);
  if (heardDraft?.itemId != null && !stillCurrent({ itemId: heardDraft.itemId }, questionId)) {
    setHeardDraft(null);
    setTyped("");
    setKb(false);
  }
  // Pack revision 41 (owner decision 214): a page's counts given with its gate are the answers of the numbers that follow it; each is
  // sent as its own answer when the server puts it on screen (never shown again).
  const pageCounts = useRef(new Map<string, PageAnswer>());
  const [pageOpen, setPageOpen] = useState<string | null>(null);
  useEffect(() => {
    const q = state.question;
    if (!q || !pageCounts.current.has(q.item_id)) return;
    const n = pageCounts.current.get(q.item_id) as PageAnswer;
    pageCounts.current.delete(q.item_id);
    convo.pick(q, n, n === "unknown" ? valueLabel(q, n, t, lang) : String(n));
  }, [state.question, convo, t, lang]);
  const [size, setSize] = useState({ dh: 0, dkw: 0 });
  const [wide] = useState(() => typeof window !== "undefined" && window.innerWidth >= OSK_MIN_WIDTH);

  // ── the intro: she introduces herself (and her colleague) once per patient, from the settings ──
  // The line she already said on the T.C. screen (her name) is not said twice.
  const [saidOnTc] = useState(tcIntroSaid);
  const introLines = useMemo(() => lines.intro_lines.filter((l, i) => !(i === 0 && saidOnTc && l.trim() === saidOnTc)), [lines.intro_lines, saidOnTc]);
  // Owner addendum 2026-12-22 (items 6, 7): who the opening names, and Vela's own line in it (`vela_intro`,
  // signed, owner decision 162; an empty phrase would leave her unnamed).
  const castNames = useMemo(
    () => ({ vida: presentation.colleague.mode === "off" ? "" : presentation.colleague.name, vela: presentation.vela.name }),
    [presentation.colleague.mode, presentation.colleague.name, presentation.vela.name],
  );
  const velaIntro = copy?.p.vela_intro ?? "";
  const opening = useMemo(() => openingLines(introLines, velaIntro, castNames), [introLines, velaIntro, castNames]);
  const [introDone, setIntroDone] = useState(() => introLines.length === 0 || stageIntroSeen(sessionId));
  const inIntro = !introDone && introLines.length > 0;

  // ── the microphone: open for the whole conversation unless muted, typing or reading a sheet ──
  const stt = useStt(sessionId, { record: convo.recordIntake, hearing: voiceAllowed });
  // #429: one input at a time: the field, a sheet, the report or the mute key closes the microphone, and
  // what it was hearing goes with it (never sent later, never put in the field).
  const micWanted = micOpen({ voiceAllowed, muted: turn.muted, typing: kb, sheet: sheet !== null, reporting });
  const { start: sttStart, stop: sttStop, reset: sttReset, status: sttStatus } = stt;
  useEffect(() => {
    if (micWanted && sttStatus === "idle") {
      sttReset();
      void sttStart();
    } else if (!micWanted && (sttStatus === "listening" || sttStatus === "connecting")) {
      sttStop();
      // #472: the keyboard opened while the patient was speaking: the words still on their way (the pod's speech
      // service sends them once the patient stops) come into the field; the socket drains for them.
      if (!carrying.current) sttReset();
      send({ type: "drop" });
    }
  }, [micWanted, sttStatus, sttStart, sttStop, sttReset]);
  useEffect(() => {
    const c = carrying.current;
    if (!c) return;
    const words = stt.finalText.trim().replace(/\s+/g, " ");
    if (performance.now() > c.until || typedRef.current.trim() !== c.shown) {
      carrying.current = null;
      return;
    }
    if (!words) return;
    const next = c.before ? `${c.before} ${words}` : words;
    c.shown = next;
    setTyped(next);
    // Unedited and alone in the field, they are what was heard (RB-67): sent as the spoken reply.
    if (!c.before) setHeardDraft({ text: words, sttRunId: stt.sttRunId.current, audio: Promise.resolve(null), words: [...stt.words.current], itemId: questionId });
    setFocusKey((n) => n + 1);
  }, [stt.finalText]);
  if (heardPick && !micWanted) setHeardPick(null);
  /** #429: what was being heard (or shown pressed) is set aside: the patient answers another way. */
  /** Bumped whenever the patient answers another way (a tap, the keyboard): heard words on their way are void. */
  const [inputEpoch, setInputEpoch] = useState(0);
  const inputEpochRef = useRef(0);
  useLayoutEffect(() => {
    inputEpochRef.current = inputEpoch;
  });
  const dropHeard = () => {
    setInputEpoch((n) => n + 1);
    sttReset();
    send({ type: "drop" });
    setHeardPick(null);
  };
  useLayoutEffect(() => {
    tiredOpen.current = tired;
    openTired.current = () => {
      dropHeard();
      setKb(false);
      setTired(true);
    };
    confirmTired.current = () => {
      setTired(false);
      setSheet(null);
      setPadOut(false);
      // Owner (bundles 2, 4): after «Evet, bitirelim» Viva says the signed fatigue_ok line, only when important
      // questions are still due (the finish's answer brings one); with none due the visit just ends, unsaid. The
      // question it brings is shown once the line has been said, so the two never overlap.
      const line = phrases?.fatigue_ok?.trim();
      void act(async (a) => {
        const next = await a.finishEarly(sessionId, "tired");
        if (!line || next.screen !== "question" || !next.question) return next;
        dispatch({ type: "say", text: line });
        if (!maySpeak) return next;
        await new Promise<void>((done) => {
          finishAfter.current = { text: line, done };
          fatigueSeen.current = false;
          // Never said (no voice came for it): the question comes anyway.
          window.setTimeout(() => {
            if (finishAfter.current?.done === done) finishAfter.current = null;
            done();
          }, FATIGUE_WAIT_MS);
        });
        return next;
      });
    };
  });
  useEffect(() => {
    const wait = finishAfter.current;
    if (!wait) return;
    const i = turn.steps.findIndex((x) => x.kind === "say" && x.line.text === wait.text);
    if (i >= 0) fatigueSeen.current = true;
    // Its step was planned and is now done (the turn moved past it), or its turn was replaced after it was seen.
    if (!fatigueSeen.current || (i >= 0 && turn.at <= i)) return;
    finishAfter.current = null;
    wait.done();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- follows the turn only
  }, [turn.steps, turn.at]);
  /**
   * #472 (owner report, kit 3f): the patient goes from the microphone to the keyboard mid-answer. What the
   * microphone heard so far (its final and interim words) goes into the field after what is already typed,
   * the caret at its end, editable there; nothing is sent until the patient sends it. Then it is void as a
   * spoken answer (#429: one input at a time). Unchanged, it is sent as the spoken reply it was.
   */
  const carryHeard = () => {
    const heardNow = (turn.heard.trim() || stt.text.trim()).replace(/\s+/g, " ");
    const speakingNow = turn.voiced || stt.voice.speech;
    const draft: HeardDraft | null = heardNow ? { text: heardNow, sttRunId: stt.sttRunId.current, audio: Promise.resolve(null), words: [...stt.words.current], itemId: questionId } : null;
    const before = typedRef.current.trim();
    dropHeard();
    // The final words of what was being said replace these interim ones when they come (see `carrying`).
    if (draft || speakingNow) carrying.current = { before, until: performance.now() + CARRY_MS, shown: before ? `${before} ${draft?.text ?? ""}`.trim() : (draft?.text ?? "") };
    if (!draft) return;
    setTyped(before ? `${before} ${draft.text}` : draft.text);
    // Words typed before are the patient's own: the reply is then a mixed one, never "spoken".
    if (!before && !heardDraft) setHeardDraft(draft);
  };
  // #429: what the dock shows (set after each render), for the words heard next and the pick's timer.
  const shownRef = useRef<ShownChoice | null>(null);
  const dockKindRef = useRef<DockSpec["kind"]>("none");
  const liveRef = useRef({ questionId, open: false });
  const micLive = micWanted && sttStatus === "listening";

  useEffect(() => {
    io.current = {
      hush: () => {
        hush();
        send({ type: "tap", settings });
      },
      cancelRecording: () => sttReset(),
      focus: () => {
        carryHeard();
        setHeldReview(false);
        setKb(true);
        setFocusKey((n) => n + 1);
      },
      tired: () => openTired.current(),
    };
  });

  // ── what the conversation says becomes the script of the turn ──
  const planned = useRef(0);
  const introSent = useRef(false);
  /** Item ids asked from off screen, with the name of who asked (the history names her). */
  const [askedBy, setAskedBy] = useState<ReadonlyMap<string, string>>(new Map());
  // A question the model phrased: asked from off screen (by Vela, owner decisions 103, 104).
  const followup = state.utterance?.source === "followup";
  // Lines of the shared conversation the stage does not say: its opening (she has introduced herself), and
  // the notice that staff are on their way and the RED-core bridge that names them (pack revision 20; owner
  // decision 1: on the stage red is a database column only; no word, colour or icon tells the patient).
  const notSaid = useMemo(
    () =>
      new Set(
        copy
          ? [
              ...(introLines.length ? [copy.p.greeting, copy.p.how_it_works, copy.p.voice_or_type, copy.t.chat.typeOnly] : []),
              copy.t.redCore.banner,
              ...(copy.p.red_core_bridge?.trim() ? [copy.p.red_core_bridge.trim()] : []),
            ]
          : [],
      ),
    [copy, introLines.length],
  );
  useEffect(() => {
    if (!copy || holding || !lineVideos.ready) return;
    if (inIntro) {
      if (introSent.current || !lineVideos.keyed(introLines)) return;
      introSent.current = true;
      // The host says her signed lines; Vela says hers herself, live, voice only (her badge, never a face).
      send({
        type: "lines",
        settings,
        lines: opening.map((l, i) => (l.speaker === "vela" ? { id: INTRO_BASE - i, text: l.text, source: "side", speaker: "vela", video: null } : { id: INTRO_BASE - i, text: l.text, source: "signed", video: videoFor(l.text), intro: true })),
      });
      return;
    }
    if (chat.queue.length > 0) return;
    const fresh = chat.msgs.filter((m) => m.id > planned.current);
    if (fresh.length === 0 || !lineVideos.keyed(fresh.flatMap((m) => (m.from === "assistant" && m.by !== "vela" ? [m.text] : [])))) return;
    planned.current = chat.msgs.at(-1)?.id ?? planned.current;
    const lines: Line[] = fresh
      .filter((m): m is Extract<Msg, { from: "assistant" }> => m.from === "assistant" && !m.silent && !notSaid.has(m.text))
      .map((m) => {
        const asks = !!m.question && m.text === state.question?.text_tr;
        // Owner decision 105: the check of an earlier yes is Vela's question (voice only, never Vida).
        if (asks && state.utterance?.source === "side") return { id: m.id, text: m.text, clip: null, question: true, source: "side", speaker: state.utterance?.speaker ?? "vela", video: null };
        // Owner decisions 98, 99, 103: a side reply is Vela's, voice only (no lip-synced video, never Vida).
        if (m.by === "vela") return { id: m.id, text: m.text, clip: null, question: false, source: "side", speaker: "vela", video: null };
        // Who says it, as the api decided (owner decision 103); other lines are placed once spoken.
        const speaker = asks ? (followup ? (state.utterance?.speaker ?? undefined) : (state.question?.speaker ?? undefined)) : undefined;
        return { id: m.id, text: m.sub && !m.clip ? `${m.text} ${m.sub}` : m.text, clip: m.clip ?? null, question: !!m.question, source: asks && followup ? "followup" : "signed", ...(speaker ? { speaker } : {}), video: asks && followup ? null : (videoFor(m.text, m.clip) ?? (asks ? (state.utterance?.mascot?.video_url ?? lineVideos.lentFor(state.question?.video_key_tr)) : null)), ...(lineVideos.staleFor(m.text, m.clip) || (m.notes && !videoFor(m.text, m.clip)) ? { listen: true } : {}) };
      });
    if (lines.length === 0) return;
    // 3f.2 (owner, #271 item 3): Vela is never heard before her signed introduction in a visit. When the opening
    // did not say it (no opening lines on this booth, a resumed visit, the opening skipped), it is said, by her,
    // right before the first line known to be hers when the turn is planned (hers by the api, a side line). A host
    // line the api voices with Vela only at its TTS answer (no clip of the host's on that pod) is the clip
    // manifest's to fix (#487), not a reason to name Vela before a line the host may well say herself.
    // Owner hotfix 2026-12-24 (1.0.0a): a line of Viva's without a real lip-synced video is Vela's too (turn.plan).
    // The hand-over and return lines without their videos are hers too, so the introduction may come first of all.
    const meet = velaIntro.replace(/\{name\}/g, presentation.vela.name).trim();
    const first = meet && !velaMet(sessionId) ? velaIntroAt(lines, settings, turn.owesReturn) : -1;
    if (first >= 0) {
      lines.splice(first, 0, { id: VELA_MEET_ID, text: meet, source: "side", speaker: "vela", video: null, meet: true });
    }
    // #429: words heard and not yet sent when a new turn starts are dropped with their socket: a final still
    // on its way for them is never read as the answer to what she asks now. (Nothing heard: the same socket.)
    if ((sttStatus === "listening" || sttStatus === "connecting") && (stt.text.trim() || turn.heard.trim())) sttStop();
    sttReset();
    // Voice P0: her hearing aside yields to the new lines: a waiting one is dropped, a sounding one stops.
    pendingHear.current = null;
    if (aside && speech.speaking === aside.id) hush();
    setAside(null);
    send({ type: "lines", lines, settings });
    const asked = state.question?.item_id;
    const offscreen = lines.find((l) => l.question && voiceOf(l, settings) !== "host");
    if (asked && offscreen) {
      const name = heardVoice(voiceOf(offscreen, settings), offscreen.clip) === "vela" ? presentation.vela.name : presentation.colleague.name;
      if (name) setAskedBy((map) => new Map([...map, [asked, name]]));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the microphone's status only decides whether to stop it
  }, [chat.msgs, chat.queue.length, copy, holding, inIntro, introLines, opening, settings, notSaid, followup, state.question, state.utterance, sttReset, lineVideos, videoFor, presentation, velaIntro, sessionId]);

  // ── the step in progress: say it, or let the glance / the turn take its time ──
  const step = currentStep(turn);
  const stepAt = turn.at;
  const pace = (reduced ? 0.5 : 1) / rate;
  const [said, setSaid] = useState<{ at: number; f: number }>({ at: -1, f: 0 });
  /** When the line of the step in progress was shown (its reading time counts from then). */
  const shownAt = useRef<{ at: number; since: number }>({ at: -1, since: 0 });
  useEffect(() => {
    if (!step) return;
    const done = () => send({ type: "stepDone", at: stepAt });
    if (step.kind !== "say") {
      const id = window.setTimeout(done, STEP_MS[step.kind] * pace);
      return () => window.clearTimeout(id);
    }
    const { line } = step;
    // 3f.2 (#271 item 3): the introduction put ahead of her first line is passed over when the opening, queued
    // before it, has said it in the meantime: never twice.
    if (line.id === VELA_MEET_ID && velaMet(sessionId)) {
      done();
      return;
    }
    // She has met the patient once her introduction is actually said (a skipped opening has not said it, so
    // it comes before her first line).
    if (step.by === "vela" && velaIntro && line.text === velaIntro.replace(/\{name\}/g, presentation.vela.name).trim()) markVelaMet(sessionId);
    const read = readingMs(line.text) / rate;
    const t0 = performance.now();
    shownAt.current = { at: stepAt, since: t0 };
    // A line with no playable pre-rendered clip that is Vela's is asked of her voice (the on-prem one) by name.
    if (maySpeak) speak({ id: line.id, text: line.text, clip: line.clip ?? null, ...(heardVoice(step.by, line.clip) === "vela" || line.id === VELA_MEET_ID ? { speaker: "vela" as const } : {}) });
    // Words light in time with her voice; without a voice, at reading pace.
    const tick = window.setInterval(() => {
      const p = voiceProgress();
      const f = p ?? Math.min(1, (performance.now() - t0) / read);
      setSaid({ at: stepAt, f });
    }, 80);
    // Without a voice the line stays for its reading time; with one, this is only the safety net, and it waits
    // while her voice still sounds (a long line is never cut visually while it is heard).
    let cap = 0;
    const net = (ms: number) => {
      cap = window.setTimeout(() => (maySpeak && voiceSounding() ? net(1000) : done()), ms);
    };
    net(maySpeak ? read + 12_000 : read);
    return () => {
      window.clearInterval(tick);
      window.clearTimeout(cap);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one run per step
  }, [stepAt, step?.kind, step?.kind === "say" ? step.line.id : 0]);
  // The lines still to come in this turn load while this one is said: their clips and mouth envelopes, or their
  // live speech, so each starts with its voice and its mouth.
  const { preload } = speech;
  useEffect(() => {
    if (!maySpeak) return;
    for (const x of turn.steps.slice(turn.at, turn.at + 3)) {
      if (x.kind === "say") preload({ text: x.line.text, clip: x.line.clip ?? null, ...(heardVoice(x.by, x.line.clip) === "vela" ? { speaker: "vela" as const } : {}) });
    }
  }, [turn.steps, turn.at, maySpeak, preload]);
  // Her voice ended: the next step, but never before the line could be read.
  const voiced = useRef<{ id: number; since: number } | null>(null);
  useEffect(() => {
    if (step?.kind !== "say") {
      voiced.current = null;
      return;
    }
    const id = step.line.id;
    if (speech.speaking === id) {
      if (voiced.current?.id !== id) voiced.current = { id, since: performance.now() };
      return;
    }
    if (voiced.current?.id !== id) return;
    const left = (readingMs(step.line.text) / rate) * MIN_SHOWN - (performance.now() - voiced.current.since);
    voiced.current = null;
    const timer = window.setTimeout(() => send({ type: "stepDone", at: stepAt }), Math.max(0, left));
    return () => window.clearTimeout(timer);
  }, [speech.speaking, step, stepAt, rate]);

  // Her voice could not be heard for this line (``missed``: the clip or the live line failed, and its retry):
  // the line stays for its reading time from when it was shown, not for the voice's safety net (reading time
  // and 12 s), so a speech service that is down never holds each line for seconds.
  const missedId = speech.missed?.id;
  useEffect(() => {
    if (step?.kind !== "say" || missedId === undefined || missedId !== step.line.id) return;
    const since = shownAt.current.at === stepAt ? shownAt.current.since : performance.now();
    const left = readingMs(step.line.text) / rate - (performance.now() - since);
    const timer = window.setTimeout(() => send({ type: "stepDone", at: stepAt }), Math.max(0, left));
    return () => window.clearTimeout(timer);
  }, [missedId, step, stepAt, rate]);

  // ── barge-in: the patient's voice or touch stops her at once; the line is not replayed unless asked ──
  useEffect(() => {
    if (turn.interrupted) hush();
  }, [turn.interrupted, hush]);
  // Her own aside about how she hears (below) is not the patient's voice, unless it clears the barge-in bar.
  const asideVoiced = !!aside && speech.speaking === aside.id;
  const vadSpeech = stt.voice.speech && (!asideVoiced || stt.level > BARGE_LEVEL);
  useEffect(() => {
    if (micLive) send({ type: "level", level: stt.level, speech: vadSpeech, sustained: stt.voice.sustained, at: performance.now(), settings });
  }, [stt.level, vadSpeech, stt.voice.sustained, micLive, settings]);
  // #443 (owner decision 210): the patient starts speaking over any voice of hers that is sounding (a line of the
  // turn, a "Tekrar dinle", her hearing aside): it stops in this pass, not a render later. The turn's own barge-in
  // (above) drops the rest of the script and her speaking pose goes with the sound.
  // Sustained speech only (hooks/useStt.ts): a monitor's beep or a click is a frame or two, never a voice.
  const sustained = stt.voice.speech && stt.voice.sustained;
  // After a touched or typed answer, or a question said again after a cut with no words (`turn.wordsOnly`), a
  // sound stops none of her lines: only words (the turn) or a tap do.
  const patientOver = micLive && settings.bargeIn && (asideVoiced ? vadSpeech && sustained : !turn.wordsOnly && overHer(stt.level, sustained, settings));
  const sayingSomething = speech.sounding !== null || speech.speaking !== null;
  // v1.0.1 (owner): the edges glow while the patient talks (edgeGlow.ts): out within 150 ms of her line being asked for, and on no frame while one of her voices sounds
  const glowInput = { level: micLive ? Math.min(1, stt.level * 2.2) : 0, speech: vadSpeech, hush: sayingSomething, sounding: speech.sounding !== null, live: micLive };
  useEdgeGlow(glowInput);
  useEffect(() => {
    if (patientOver && sayingSomething) hush();
  }, [patientOver, sayingSomething, hush]);
  /**
   * #443: the patient touches or types in the answer dock (an option, a tick, a key, the field, "Geç"): her voice
   * stops at once, before the control even answers. With `voice.barge_in` off she finishes her line; an answer
   * itself still silences her (`tapAnswer`).
   */
  // A press the tap settle guard will void (settleGuard.ts): it is not an answer, so it does not cut her line
  // either. Otherwise her voice would stop and the cut would wait for an answer that never comes (C-BARGEIN).
  const voidedTap = useRef(false);
  const patientActs = (e?: { type?: string }) => {
    if (!settings.bargeIn) return;
    if (e?.type === "pointerdown" && voidedTap.current) return;
    hush();
    send({ type: "tap", settings });
  };
  // When her aside last stopped sounding: its words may still come back from the speech service a little later.
  const asideEnd = useRef<{ id: number; at: number } | null>(null);
  const asideOn = useRef<number | null>(null);
  useEffect(() => {
    if (asideVoiced) asideOn.current = aside.id;
    else if (asideOn.current !== null) {
      asideEnd.current = { id: asideOn.current, at: performance.now() };
      asideOn.current = null;
    }
  }, [asideVoiced, aside]);
  useEffect(() => {
    if (!micLive) return;
    // Her hearing aside (below) comes back through the microphone while it is open: those words are hers,
    // never the patient's answer, while she says it and for a moment after (turn.ts isAsideEcho). They are
    // dropped and the transcript starts afresh (as with the turn's lines); other words are the patient's.
    const since = aside && asideEnd.current?.id === aside.id ? performance.now() - asideEnd.current.at : null;
    if (aside && isAsideEcho(stt.text, aside.text, asideVoiced, since)) {
      sttReset();
      return;
    }
    send({ type: "heard", text: stt.text, at: performance.now(), settings });
  }, [stt.text, micLive, settings, aside, asideVoiced, sttReset]);
  const story = chat.ask?.kind === "narrative";
  const hearing = turn.heard !== "";
  // `voice.answer_max_s`: the safety net's length cap (stage/turn.ts), so no sound holds an answer open.
  const answerMaxMs = presentation.voice.answer_max_s * 1000;
  // #443: a voice cut her line and no words came: the turn's tick says her question after all (turn.ts RESUME_MS).
  const cutPending = turn.cutAt != null;
  useEffect(() => {
    if (!hearing && !cutPending) return;
    const id = window.setInterval(() => send({ type: "tick", at: performance.now(), story, maxMs: answerMaxMs }), 200);
    return () => window.clearInterval(id);
  }, [hearing, cutPending, story, answerMaxMs]);
  // The first time the patient speaks, the session is a voice session (as in the chat view).
  const { onRecording } = convo;
  const spoke = turn.voiced || hearing;
  useEffect(() => {
    if (spoke) onRecording(true);
  }, [spoke, onRecording]);

  const expects = inIntro || (!!chat.ask && !chat.waiting);
  useEffect(() => send({ type: "expect", on: expects }), [expects]);
  // The server answered (or nothing was asked of it): the floor is free again.
  useEffect(() => {
    if (!turn.waiting || chat.waiting) return;
    const id = window.setTimeout(() => send({ type: "settled" }), 600);
    return () => window.clearTimeout(id);
  }, [turn.waiting, chat.waiting]);

  const begin = useCallback(() => {
    hush();
    markStageIntro(sessionId);
    setIntroDone(true);
  }, [hush, sessionId]);

  /** What we heard (RB-67): the transcript in the field, the keyboard open, nothing sent yet. */
  const holdInField = (draft: HeardDraft) => {
    setHeardDraft(draft);
    // Keys typed from a physical keyboard while her listening ended are kept after what was heard; #472: what the
    // patient typed before going to the microphone stays, and the new words follow it.
    const keyed = keyedRef.current;
    const before = typedRef.current.trim();
    setTyped((v) => (keyed && v ? [draft.text.trim(), v].filter(Boolean).join(" ") : before && before !== draft.text.trim() ? `${before} ${draft.text}` : draft.text));
    // Shown, not opened for editing (owner request 2026-12-24): keys already typed on a keyboard keep the field.
    setHeldReview(!keyed);
    setKb(true);
    setFocusKey((n) => n + 1);
  };
  // ── the patient's spoken words, sent after a pause or on "Bitirdim" (or held in the field, RB-67) ──
  const { onSend } = convo;
  const outbox = turn.outbox;
  useEffect(() => {
    if (outbox === null) return;
    const r = sttStop();
    const words = [...stt.words.current];
    const text = r.text.trim() || outbox;
    sttReset();
    send({ type: "sent" });
    if (tiredOpen.current) {
      // The tired offer: yes or no, nothing else (owner bug, hotfix 1.0.0a).
      send({ type: "settled" });
      const said = fold(text, lang);
      const stay = fold(t.common.tiredConfirmNo, lang).split(" ")[0] ?? "";
      const pick = replyYesNo(text, t, lang) ?? (said === fold(t.common.tiredConfirmYes, lang) ? "yes" : stay && said.startsWith(stay) ? "no" : null);
      window.setTimeout(() => {
        if (pick === "yes") confirmTired.current();
        else if (pick === "no") setTired(false);
        else if (maySpeak) speech.replay({ id: Date.now(), text: t.common.tiredConfirmTitle, clip: null });
      }, 0);
      return;
    }
    if (inIntro) {
      // Before the first question there is nothing to answer: a spoken yes begins, anything else waits.
      const yes = replyYesNo(text, t, lang) === "yes";
      send({ type: "settled" });
      // Outside the effect's own pass: beginning changes what this effect depends on.
      if (yes) window.setTimeout(begin, 0);
      return;
    }
    // #429: where the words go is decided by what is on screen: a named option is shown pressed on its
    // tiles (a multi-choice tick waits for "İleri"); the field never opens over the options.
    const a = chat.ask;
    // Owner (bundle 3): with "what we heard" on, a heard stop phrase (the existing stop intent, «yoruldum»…) is never
    // held in the field to confirm: it opens the tired offer at once, as it does with the setting off.
    if (presentation.voice.confirm_heard && a?.kind === "question" && state.can_finish_early && !(state.screen === "red_core" || !!state.red) && intentOf(text, t, lang) === "stop") {
      send({ type: "settled" });
      window.setTimeout(() => openTired.current(), 0);
      return;
    }
    const itemId = a?.kind === "question" ? a.q.item_id : questionId;
    const shown = shownRef.current;
    const codes = a?.kind === "question" && shown && itemId ? heardCodes(a.q, shown, { itemId, text, words }, t, lang) : [];
    const route = routeHeard({ dock: dockKindRef.current, shown, codes, confirmHeard: presentation.voice.confirm_heard, offer: a?.kind === "question" && !!a.offer });
    if (route.to === "pick" && itemId) {
      send({ type: "settled" });
      setHeardPick({ itemId, text, words, codes: route.codes, sttRunId: r.sttRunId, audio: r.audio });
      return;
    }
    if (route.to === "tick" && a?.kind === "question") {
      send({ type: "settled" });
      for (const code of route.codes) if (!a.picked.includes(code)) dispatch({ type: "toggle", code });
      return;
    }
    // A voice recording kept for research was made in this visit (the finish thanks for it, only then).
    if (convo.recordIntake) markRecorded(sessionId);
    // What we heard (RB-67): with the setting on, the transcript stands in the field, not sent yet.
    // #472: words typed before the patient went back to the microphone are never lost: the speech joins them in
    // the field, to be sent together.
    if (route.to === "field" || (route.to === "send" && typedRef.current.trim())) {
      const draft: HeardDraft = { text, sttRunId: r.sttRunId, audio: r.audio, words, itemId, withOptions: route.to === "field" ? route.withOptions : false, codes: route.to === "field" ? route.codes : [] };
      send({ type: "settled" });
      // Outside the effect's own pass, as `begin` above: the field opens with the words in it.
      // A tap or the keyboard in the meantime voids these words: they never reappear in a field opened since.
      const epoch = inputEpochRef.current;
      window.setTimeout(() => {
        if (epoch === inputEpochRef.current) holdInField(draft);
      }, 0);
      return;
    }
    void onSend({ text, via: "voice", sttRunId: r.sttRunId, audio: [r.audio], words });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one send per outbox
  }, [outbox]);

  // #429: the option heard stays pressed for a moment, then goes as the spoken answer (read as it was
  // shown); a tap, the keyboard, a sheet or the next question in the meantime drops it.
  const onSendRef = useRef(onSend);
  useLayoutEffect(() => {
    onSendRef.current = onSend;
  });
  useEffect(() => {
    if (!heardPick) return;
    const pick = heardPick;
    const id = window.setTimeout(() => {
      setHeardPick(null);
      if (!stillCurrent(pick, liveRef.current.questionId) || !liveRef.current.open) return;
      if (convo.recordIntake) markRecorded(sessionId);
      send({ type: "sent" });
      void onSendRef.current({ text: pick.text, via: "voice", sttRunId: pick.sttRunId, audio: [pick.audio], words: pick.words });
    }, presentation.voice.heard_pick_ms);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one send per pick
  }, [heardPick]);
  /** A tapped answer: it replaces whatever was being said or heard, and is the patient's turn. */
  const tapAnswer = (label: string, run: () => void, reply = false) => {
    hush();
    setInputEpoch((n) => n + 1);
    // A tap is the answer: the listening segment ends with it, so a final still on its way for words said
    // before the tap (a non-streaming STT sends no partial first) is dropped, never read for the next question.
    if (sttStatus === "listening" || sttStatus === "connecting") sttStop();
    sttReset();
    setHeardPick(null);
    // A tap is the answer: a field held open beside the options goes with it.
    if (kb) {
      setKb(false);
      setTyped("");
      setHeardDraft(null);
    }
    send({ type: "sent", tapped: true });
    dispatch({ type: "patient", text: label, via: "chip", reply });
    run();
  };
  const sendTyped = () => {
    const text = typed.trim();
    if (!text || busy || chat.waiting) return;
    hush();
    setTyped("");
    setKb(false);
    send({ type: "sent", tapped: true });
    setHeardDraft(null);
    void onSend(sentFromField(text, heardDraft));
  };
  /** Back to the microphone: a transcript waiting in the field is dropped, the patient says it again. */
  const dropDraftToSpeak = () => {
    carrying.current = null;
    // #472: what is in the field stays (typed or carried over); what is said next is added after it.
    setHeardDraft(null);
    setKb(false);
  };
  const openKb = () => {
    hush();
    carryHeard();
    send({ type: "tap", settings });
    setHeldReview(false);
    setKb(true);
    setFocusKey((n) => n + 1);
  };

  // ── her body follows the turn ──
  // Owner decisions 103, 104: a line planned as hers that the api had Vela speak (no clip of her own voice)
  // is Vela's: Viva listens and takes notes, turned toward the voice, and never lip-syncs it.
  // Vida only through his own cached clips: his line without one is Vela's (RB-55).
  const voiceAt = (x: Step | null): Voice | null => (x?.kind !== "say" ? null : heardVoice(x.by, x.line.clip, speech.speakerOf(x.line.text)));
  const scripted = phaseOf(turn);
  // #425 ("she acts as if speaking, but there is no sound"): her mouth follows her voice actually sounding (its
  // audio fired "playing" and has not paused or ended), never the script. Until the line's audio starts, and
  // when it could not be heard at all, she is not shown speaking: the words stay, with a "Dinle".
  const sounding = !maySpeak || speech.sounding !== null;
  const phased = scripted === "speaking" && !sounding ? "idle" : scripted;
  // Owner decision 110: a line whose lip-sync video no longer matches its regenerated voice is never lip-synced
  // with the generic loop either: she takes the listening pose while it plays.
  const listens = step?.kind === "say" && step.by === "host" && !!step.line.listen;
  // Owner decision 202: a host-planned line the api had Vida say live (a told confirmation) is his: she listens.
  const phase = phased === "speaking" && (voiceAt(step) === "vela" || voiceAt(step) === "colleague" || listens) ? "colleague" : phased;
  const shown = shownStep(turn);
  const shownBy = voiceAt(shown);
  const video = settings.colleagueMode === "video";
  // The colleague is seen on video; Vela never is.
  const vidaTurn = turn.steps.some((x) => voiceAt(x) === "colleague");
  const velaTurn = shownBy === "vela" || voiceAt(step) === "vela";
  const withHim = video && vidaTurn && (phase === "lookaway" || phase === "colleague" || (phase === "lookback" && !turn.interrupted));
  // Owner addendum 2026-12-22, item 6: the colleague is on screen while the opening line that names her is
  // said: on video her figure beside the host (the hand-over's layout), by voice her card with her tablet.
  const meets = inIntro && (shown?.by === "host" || shown?.line.hostLine) ? introduced(shown.line.text, castNames) : [];
  const meetVida = meets.includes("vida");
  // A host line that names Vela shows her badge too: she is never named without it (item 7).
  const meetVela = meets.includes("vela");
  const meetFigure = meetVida && video && presentation.mascot.enabled;
  const showCol = withHim || meetFigure;
  const lip = step?.kind === "say" && voiceAt(step) === "host" ? (step.line.video ?? null) : null;
  // The turn's line videos load while the lines before them are said, so each starts with its voice.
  const turnVideos = turn.steps.flatMap((x) => (x.kind === "say" && x.line.video ? [x.line.video] : [])).join("\n");
  const hostPreload = useMemo(() => [...HOST_CLIPS, ...(turnVideos ? turnVideos.split("\n") : [])], [turnVideos]);
  // Owner 2026-12-24: a host line said without its own lip-synced video is logged once, with why.
  const sayHost = step?.kind === "say" && voiceAt(step) === "host" ? step : null;
  useEffect(() => {
    if (phase !== "speaking" || !sayHost || lip) return;
    const key = sayHost.line.clip ?? "";
    lipsFallback(lineVideos.ready ? (key ? "no line video for this clip key" : "line has no clip key (live speech)") : "line video index not loaded", key || sayHost.line.text.slice(0, 40));
  }, [phase, sayHost, lip, lineVideos.ready]);
  // Owner hotfix 2026-12-24 (1.0.0a): while Vela speaks (her own lines and every line of Viva's without a real
  // lip-synced video), Viva stays on her listening video, facing the patient: no turn away, no drawn mouth.
  const velaNow = phase === "colleague" && voiceAt(step) === "vela";
  useEffect(() => {
    // On video the colleague is seen, so she does not look off-frame: she waits in the corner.
    toMascot({ type: "turn", phase: velaNow ? "listening" : withHim || (video && vidaTurn && phase === "lookback") ? "idle" : phase, lip });
  }, [phase, lip, video, vidaTurn, withHim, velaNow]);
  // RB-54: while the patient answers Vida he notes on his tablet: no pen, a soft tap now and then.
  const tablet = noteSound(vidaTurn) === "tablet";
  const mascotSettings: MascotSettings = { clips: presentation.mascot.clips_enabled, penSound: presentation.pen_sound.enabled && !tablet, penVolume: presentation.pen_sound.volume, rate };
  useTabletTaps(tablet && phase === "hearing" && presentation.pen_sound.enabled, presentation.pen_sound.volume);
  const [colFailed, setColFailed] = useState<string[]>([]);

  usePublishPresence(presence, (phase === "speaking" || phase === "colleague") && sounding ? "speaking" : phase === "thinking" ? "thinking" : micLive ? "listening" : "idle", micLive ? stt.level : 0);

  // ── how she hears the patient (the hearing service, lib/vad.ts): the meter, the distance hint, her line ──
  const prompts = presentation.hearing.prompts && voiceAllowed;
  const server = stt.hearing;
  const own = stt.voice.heard;
  const ownVerdict: HearingVerdict | null = own ? { quality: qualityOf(own), distance: distanceOf(own) } : null;
  // The newer reading wins: the server's verdict on an utterance, else the booth's own on its last stretch of speech.
  const latest: HearingVerdict | null = server && (!ownVerdict || server.at >= stt.voice.heardAt) ? server.verdict : ownVerdict;
  const hint = prompts && micLive ? distanceHint(latest) : null;
  const lastAside = useRef<{ item: string | null; at: number }>({ item: null, at: -Infinity });
  // Voice P0 (kit 3f): how many hearing lines she said this visit, when her own voice last sounded (her voice
  // back from the speaker is never read as the patient being far), and whether the microphone's level was ever
  // measured (no level, no hearing lines).
  const hearingSaid = useRef(0);
  const herVoiceAt = useRef(-Infinity);
  // Each start and end of her sounding (the end is what an echo follows).
  useEffect(() => {
    herVoiceAt.current = performance.now();
  }, [sayingSomething]);
  const levelSeen = useRef(false);
  useEffect(() => {
    if (micLive && stt.level > 0.005) levelSeen.current = true;
  }, [micLive, stt.level]);
  // One hearing line per screen: the question on screen, else what the screen asks (the story, a list, the end check).
  const screenKey = questionId ?? (chat.ask ? `ask:${chat.ask.kind}` : "none");
  /** A hearing line asked for and not said yet: it waits (briefly) for the floor to be the patient's. */
  const pendingHear = useRef<{ key: HearingKey; at: number; screen: string } | null>(null);
  /** A poor verdict: when she will say so, what was heard so poorly is dropped at once (never sent, never held). */
  const askHear = useRef<(key: HearingKey) => void>(() => undefined);
  const hear = useRef<() => void>(() => undefined);
  useEffect(() => {
    askHear.current = (key) => {
      const now = performance.now();
      if (!prompts || !micLive || kb || turn.outbox !== null || turn.waiting) return;
      // Voice P0: at most once per screen and HEARING_MAX_PER_VISIT per visit; never while a line of hers plays or
      // on what was heard just after it (her own voice back from the speaker); never without a measured level.
      if (!levelSeen.current || hearingSaid.current >= HEARING_MAX_PER_VISIT || sayingSomething || now - herVoiceAt.current < HEARING_ECHO_MS) return;
      if (lastAside.current.item === screenKey || now - lastAside.current.at < HEARING_GAP_MS) return;
      lastAside.current = { item: screenKey, at: now };
      sttReset();
      send({ type: "drop" });
      pendingHear.current = { key, at: now, screen: screenKey };
    };
    hear.current = () => {
      const want = pendingHear.current;
      if (!want) return;
      // Voice P0: a line asked for on another screen (the answer went, the next question came) is dropped: her
      // hearing line never takes the place of the next question's own clip.
      if (performance.now() - want.at > HEARING_WAIT_MS || !prompts || !micLive || kb || want.screen !== screenKey) {
        pendingHear.current = null;
        return;
      }
      // Never ahead of a line of the script: only once every scripted line is said and nothing of hers sounds.
      // (An empty script is one not planned yet: her opening and the question are still to come.)
      if (turn.steps.length === 0 || turn.at < turn.steps.length || sayingSomething) return;
      // She is still saying her line, or the question is not on screen yet: the next render.
      if (!chat.ask || turn.waiting || (phase !== "listening" && phase !== "hearing")) return;
      pendingHear.current = null;
      hearingSaid.current += 1;
      const text = (copy?.p ?? t.chat.phrases)[want.key];
      const id = asideSeq.current--;
      setAside({ id, text });
      toMascot({ type: "react", clip: "lean_in", has: true });
      if (maySpeak) speak({ id, text, clip: null });
      // Counted for the panel's İzleme ("Duyma uyarıları"): the kind only, never audio or words.
      void countHearing(sessionId, want.key);
    };
  });
  const serverAt = server?.at ?? 0;
  useEffect(() => {
    if (!server) return;
    const key = hearingLine(server.verdict);
    if (key) askHear.current(key);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per verdict
  }, [serverAt]);
  // Each time the floor may have changed hands, a waiting line is tried again.
  useEffect(() => hear.current(), [serverAt, phase, kb, turn.waiting, micLive, chat.ask]);
  // The booth heard a voice too far or too close and the relay gave nothing back for it: she says so herself.
  const serverRef = useRef(serverAt);
  const textRef = useRef(stt.text);
  useEffect(() => {
    serverRef.current = serverAt;
    textRef.current = stt.text;
  });
  const ownAt = stt.voice.heardAt;
  useEffect(() => {
    if (!ownAt || !ownVerdict || ownVerdict.distance === "good") return;
    const before = textRef.current;
    const far = ownVerdict.distance === "far";
    const id = window.setTimeout(() => {
      if (serverRef.current >= ownAt || textRef.current !== before) return;
      askHear.current(far ? "hearing_far" : "hearing_close");
      hear.current();
    }, UNHEARD_MS);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per stretch of speech
  }, [ownAt]);
  // The patient speaks over her aside: she stops at once, as with any line.
  useEffect(() => {
    if (asideVoiced && turn.voiced) hush();
  }, [asideVoiced, turn.voiced, hush]);

  // ── notes, moments, the journey ──
  // ── the motivation layer: every moving reward goes through ONE gate (stage/celebrate.ts) ──
  const quietRef = useRef(false);
  const [quiet, setQuiet] = useState(() => toldQuiet(sessionId));
  // In the RED core or after RED (and after any red-flag answer) nothing celebrates for the rest of the visit.
  const red = state.screen === "red_core" || !!state.red;
  useEffect(() => {
    if (!red || quietRef.current) return;
    quietRef.current = true;
    markQuiet(sessionId);
    setQuiet(true);
  }, [red, sessionId]);
  const hushRewards = () => {
    markQuiet(sessionId);
    setQuiet(true);
  };
  // No smile and no nod from then on: the serious loop where that clip is bundled.
  useEffect(() => {
    if (quiet) toMascot({ type: "serious" });
  }, [quiet]);
  // The RED core ends by the api's clock: one second after its limit the state is read again.
  const coreLeft = state.screen === "red_core" ? (state.red_core?.time_left_s ?? null) : null;
  useEffect(() => {
    if (coreLeft === null) return;
    const id = window.setTimeout(() => void refresh(), (coreLeft + 1) * 1000);
    return () => window.clearTimeout(id);
  }, [coreLeft, refresh, state]);

  // RB-47: in child mode the server decides this session's level (docs/design/child-mode.md); else the site's.
  const level = state.presentation?.celebration_level ?? presentation.celebrations.level;
  const gate: Gate = { level, quiet, still: reduced };
  const unknownLabels = useMemo(() => [t.chat.unknown, t.chat.dontRemember], [t]);
  const [note, setNote] = useState<Note | null>(null);
  const [bump, setBump] = useState(0);
  const [previous, setPrevious] = useState<ReadonlyMap<number, string>>(new Map());
  /** Receipts already handled, by message. */
  const [noteSeen, setNoteSeen] = useState<ReadonlyMap<number, string>>(new Map());
  {
    const seen = new Map(noteSeen);
    let show: Note | null = null;
    let bumps = false;
    for (const m of chat.msgs) {
      if (m.from !== "patient" || m.noted == null) continue;
      const key = `${m.noted}|${m.card?.corrected ? "c" : ""}`;
      if (seen.get(m.id) === key) continue;
      const first = !seen.has(m.id);
      seen.set(m.id, key);
      const label = m.card?.q?.label_tr?.trim() ?? "";
      if (m.card?.corrected) {
        const r = reward("corrected", gate);
        show = { id: m.id * 2 + 1, title: s.corrected, label, mode: r.card === "fly" ? "fly" : "stay", ms: r.ms };
        bumps = bumps || r.bump;
        continue;
      }
      if (!first) continue;
      // A passed question (no value) or "I do not know": acknowledged in place, never rewarded.
      const passed = !m.card && m.text === t.chat.skip;
      if (!m.card && !passed) continue;
      const kind = passed ? "skipped" : answerKind(m.noted, m.card?.value, unknownLabels);
      const r = reward(kind === "given" ? "itemSettled" : "itemSkipped", gate);
      if (r.skipChip) show = { id: m.id * 2, title: s.skipped, label: "", mode: "skip", ms: r.ms };
      else if (r.card !== "none") show = { id: m.id * 2, title: s.noted, label, mode: r.card, ms: r.ms };
      bumps = bumps || r.bump;
    }
    if (seen.size !== noteSeen.size || [...seen].some(([k, v]) => noteSeen.get(k) !== v)) {
      setNoteSeen(seen);
      if (show) setNote(show);
      if (bumps) setBump((n) => n + 1);
    }
  }
  // A small nod, where that clip is bundled (never a moved or scaled video): only at a pause in the
  // patient's own speech after a phrase, as the voice activity detector heard it (lib/vad.ts Backchannel),
  // at most once every few seconds. Never on a timer, never on what the page shows (a tap, a settled item).
  const nods = stt.voice.nods;
  // Owner findings 11-12 (stage/idleMotion.ts): her own small moves while she waits, and her reactions while
  // she listens: looking up when the floor opens, "I see" (the nod) at a pause after a phrase, jotting at a
  // finished phrase, leaning in to a long stretch of speech, a thoughtful "hmm" at a long silence.
  const idleRnd = useMemo(() => seeded(seedOf(sessionId)), [sessionId]);
  const idleClock = useRef<IdleClock | null>(null);
  const mascotNow = useRef(mascot);
  const idleFeed = useRef<(e: IdleEvent) => void>(() => {});
  useLayoutEffect(() => {
    mascotNow.current = mascot;
    idleFeed.current = (e) => {
      const now = performance.now();
      const m = mascotNow.current;
      const r = idleStep(idleClock.current ?? initialIdle(now, idleRnd), e, now, { playing: m.playing, busy: !!m.reaction, serious: m.serious, failed: m.failed }, idleRnd);
      idleClock.current = r.clock;
      // Reduced motion: she rests and nods, but makes no moves of her own.
      if (!r.clip || !presentation.mascot.clips_enabled || (reduced && r.clip !== "l_see")) return;
      toMascot({ type: "react", clip: r.clip, has: true });
    };
  });
  useEffect(() => {
    const id = window.setInterval(() => idleFeed.current({ type: "tick" }), IDLE_TICK_MS);
    return () => window.clearInterval(id);
  }, []);
  const lookingUp = mascot.playing === "look_up";
  useEffect(() => {
    if (lookingUp) idleFeed.current({ type: "floor" });
  }, [lookingUp]);
  const patientSpeaks = micLive && stt.voice.speech;
  useEffect(() => idleFeed.current({ type: "speech", on: patientSpeaks }), [patientSpeaks]);
  const finalNow = stt.finalText.trim();
  useEffect(() => {
    if (finalNow && micLive) idleFeed.current({ type: "final" });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per finished phrase
  }, [finalNow]);
  // Her "I see" where it is bundled (its stand-in is that nod).
  useEffect(() => {
    if (nods === 0 || !micLive) return;
    if (playable("l_see", mascotNow.current.failed)) idleFeed.current({ type: "phrase" });
    else toMascot({ type: "react", clip: "nod", has: !!MANIFEST.clips.nod });
  }, [nods, micLive]);

  const collected = state.collected ?? null;
  /** The notepad's page, once per state of the visit (not a new object on every render of the stage). */
  const padSheet = useMemo(() => padSheetOf(collected), [collected]);
  const [was, setWas] = useState(collected);
  const [moment, setMoment] = useState<{ title: string; ids: string[]; reward: Reward; n: number } | null>(null);
  /** The ring as shown per section: it never moves backwards when an answer opens follow-ups. */
  const [ring, setRing] = useState<Readonly<Record<string, number>>>({});
  if (collected !== was) {
    const done = newlyComplete(was, collected);
    setWas(collected);
    const next = { ...ring };
    for (const sec of collected?.sections ?? []) next[sec.section_id] = ringFill(sec.progress.done, sec.progress.total, ring[sec.section_id] ?? 0);
    setRing(next);
    const last = done.at(-1);
    // A section closed by a non-answer, or after a red flag, is only named; its station still ticks.
    if (last) setMoment({ title: last.title_tr, ids: done.map((d) => d.section_id), reward: reward("sectionDone", { ...gate, completedBy: completingAnswer(was, last, unknownLabels) }), n: (moment?.n ?? 0) + 1 });
  }
  useEffect(() => {
    if (!moment) return;
    const id = window.setTimeout(() => setMoment(null), MOMENT_MS);
    return () => window.clearTimeout(id);
  }, [moment]);
  // The patient speaks, types or touches: the moment ends at once and is not replayed.
  const [ended, setEnded] = useState(0);
  const busyPatient = turn.voiced || hearing || kb;
  if (moment && busyPatient && ended !== moment.n) setEnded(moment.n);
  const shownMoment = moment && ended !== moment.n ? moment : null;
  // One particle effect per section, and none within 20 s of the last.
  const motesAt = useRef<number | null>(null);
  const [motes, setMotes] = useState<{ n: number; count: number }>({ n: 0, count: 0 });
  const momentN = moment?.n ?? 0;
  const wantMotes = moment?.reward.motes ?? 0;
  useEffect(() => {
    if (!momentN || !wantMotes) return;
    const now = performance.now();
    if (motesAt.current !== null && now - motesAt.current < PARTICLE_GAP_MS) return;
    motesAt.current = now;
    const id = window.setTimeout(() => setMotes({ n: momentN, count: wantMotes }), 0);
    return () => window.clearTimeout(id);
  }, [momentN, wantMotes]);
  const stations = useMemo(() => journeyOf(collected).map((st) => (st.state === "cur" ? { ...st, fill: Math.max(ring[st.id] ?? 0, 0) } : st)), [collected, ring]);
  const fresh = useMemo(() => new Set(moment?.ids ?? []), [moment]);
  const rewarded = !!shownMoment && shownMoment.reward.disc === "green";
  // Steps the patient really finished before the first question: the terms, and the appointment once confirmed.
  const headStart = 1 + (state.department && state.screen !== "department" ? 1 : 0);
  // Minutes left: whole minutes, and the figure only ever falls.
  const [mins, setMins] = useState<number | null>(null);
  const nextMins = minutesShown(mins, state.time_left_s);
  if (nextMins !== mins) setMins(nextMins);
  // "Past half way" and "almost there" (the conversation's own signed lines): the coming stations pulse, once each.
  const [pulse, setPulse] = useState<{ n: number; said: readonly string[] }>({ n: 0, said: [] });
  const cheer = shown && (shown.line.text === t.chat.cheer.half || shown.line.text === t.chat.cheer.almost) ? shown.line.text : null;
  if (cheer && !pulse.said.includes(cheer)) setPulse({ n: quiet || level === "off" ? pulse.n : pulse.n + 1, said: [...pulse.said, cheer] });
  // While the next question is on its way she reads her notes; a quiet line, never a spinner.
  const [thinking, setThinking] = useState<"" | "short" | "long">("");
  const waitingNow = phase === "thinking";
  useEffect(() => {
    if (!waitingNow) return;
    const a = window.setTimeout(() => setThinking("short"), THINK_MS);
    const b = window.setTimeout(() => setThinking("long"), THINK_LONG_MS);
    return () => {
      window.clearTimeout(a);
      window.clearTimeout(b);
      setThinking("");
    };
  }, [waitingNow]);

  // ── sheets ──
  const reopenAfter = useRef<Sheets>(null);
  const fixing = chat.fixing;
  const wasFixing = useRef(false);
  useEffect(() => {
    if (fixing) {
      wasFixing.current = true;
      return;
    }
    if (!wasFixing.current) return;
    wasFixing.current = false;
    // The correction is saved or dropped: the sheet it was opened from comes back, with old → new.
    if (reopenAfter.current) setSheet(reopenAfter.current);
    reopenAfter.current = null;
    setKb(false);
    setTyped("");
  }, [fixing]);
  const editFrom = (from: Sheets, run: () => void, old?: { id: number; value: string }) => {
    reopenAfter.current = from;
    if (old) setPrevious((p) => new Map(p).set(old.id, p.get(old.id) ?? old.value));
    setSheet(null);
    setPadOut(false);
    hush();
    run();
  };
  // A correction by typing starts from the old words (the caret at their end), not from an empty field.
  const [fixSeen, setFixSeen] = useState<number | null>(null);
  if ((fixing?.id ?? null) !== fixSeen) {
    setFixSeen(fixing?.id ?? null);
    const before = fixing ? chat.msgs.find((m) => m.id === fixing.id) : null;
    if (before?.from === "patient") setTyped(before.via === "chip" ? (before.card?.value ?? before.text) : before.text);
  }
  const turnsHistory = useMemo(() => historyOf(chat.msgs, collected, previous, askedBy), [chat.msgs, collected, previous, askedBy]);
  // RB-62: the summary is on her notepad while she is on the stage (a plain sheet without her).
  // #440 (decision 210): the sharp clips (her turn, then the full-page still) when the manifest has them, else
  // her lift (`notepad_show`, the page grown to the whole page once arrived).
  const padClip = sceneClip("notepad_show");
  const padPage = padClip?.page ?? null;
  const turnOn = sheet === "summary" && presentation.mascot.enabled && !!TURN;
  const padOn = turnOn || (sheet === "summary" && presentation.mascot.enabled && !!padPage);
  const padBroken = !padClip || mascot.failed.includes(padClip.file) || mascot.failed.includes("notepad_show");
  const padMode: PadMode | null = !padOn || turnOn ? null : reduced || weak || padBroken || !presentation.mascot.clips_enabled || padStall ? "still" : padOut ? "hide" : "show";
  const padModeRef = useRef(padMode);
  useEffect(() => {
    padModeRef.current = padMode;
  });
  // Closing the notepad: she lowers it first; without the motion it simply goes.
  const closeSheet = useCallback(() => {
    if (padModeRef.current === "show") setPadOut(true);
    else setSheet(null);
  }, []);
  const padHidden = useCallback(() => {
    setSheet(null);
    setPadOut(false);
  }, []);

  // ── the dock: one shape, its form by what is asked ──
  const ask = chat.ask;
  /** One answer dock per question: a new question gets new keys, so their entrance plays every time. */
  const dockKey = ask ? `${ask.kind}:${"q" in ask ? ask.q.item_id : ""}` : "none";
  const scriptDone = turn.at >= turn.steps.length;
  // The answer control comes with the question: not before the colleague has asked, never while waiting.
  const asked = scriptDone || !turn.steps.slice(turn.at).some((x) => x.kind === "lookaway" || (x.kind === "say" && x.role === "handover"));
  const canAnswer = !!copy && !!ask && !chat.waiting && !turn.waiting && chat.queue.length === 0 && asked && !inIntro;
  // Owner 2026-12-24: a question's answer options come once she has finished asking it (its voice and video
  // over: the turn's script is done; a barge-in ends the script at once). Once shown for a question they stay
  // (a replay does not hide them). The booth never stalls: when no voice sounds for the question (no clip, it
  // failed, speech off or muted), they come 600 ms after its words are shown.
  const optionsFor = ask?.kind === "question" ? ask.q.item_id : null;
  const [optionsShownFor, setOptionsShownFor] = useState<string | null>(null);
  const optionsNow = !!optionsFor && revealNow({ scriptDone, maySpeak, muted: turn.muted, typing: kb });
  useEffect(() => {
    if (!optionsFor || optionsShownFor === optionsFor) return;
    // Marks this question's options as shown once revealed (a one-way latch per question, kept as an effect so
    // the reveal timing stays exactly as signed for v1.0.0).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (optionsNow) return setOptionsShownFor(optionsFor);
    if (voiceAsking(phase)) return;
    const id = window.setTimeout(() => setOptionsShownFor(optionsFor), OPTIONS_AFTER_MS);
    return () => window.clearTimeout(id);
  }, [optionsFor, optionsShownFor, optionsNow, phase]);
  const optionsShown = revealed(optionsFor, optionsShownFor, optionsNow);
  const micLost = voiceAllowed && (sttStatus === "denied" || sttStatus === "error");
  const quality = latest?.quality ?? null;
  // Why the «!» shows (owner request 2026-12-24): too loud, too quiet or too noisy, from the same verdict.
  const poorWhy = poorReason(latest);
  const micReason = micLive && poorWhy ? s.micReason[poorWhy] : null;
  // v1.0.1 (owner, demo bundle 12): the reason has its own lane, the island's under the top row: it opens only
  // while the island is in (never over it, the controls or her words) and at most once a minute on its own.
  const reasonTip = useMicReason(micReason, !note && !shownMoment);
  const listening = (
    <Listening
      label={turn.muted || micLost ? s.muted : phase === "thinking" ? s.waiting : hint ? s.hearing[hint] : s.listening}
      live={micLive}
      meter={{ level: stt.level, speech: stt.voice.speech, quality, label: s.hearing.meter, qualityLabel: quality === "good" ? s.hearing.qualityGood : (micReason ?? s.hearing.qualityPoor) }}
    />
  );
  // On-site spec D3 (voice stays primary): while an answer is asked and no field has the focus, any printable
  // key opens the typed answer with that character already in it; the microphone and her listening pose
  // pause while typing (`micWanted` above). Enter sends through the same path as speech; Escape closes the
  // field and goes back to voice (or to the answer keys) from where it left off. With Ctrl/⌘/Alt held, or a
  // key inside another field, nothing is taken.
  const keyState = useRef({ kb, canAnswer, typeKey: (ch: string) => void ch, toVoice: () => undefined as void });
  useEffect(() => {
    keyState.current = {
      kb,
      canAnswer,
      typeKey: (ch: string) => {
        hush();
        send({ type: "tap", settings });
        setTyped((v) => v + ch);
        setHeldReview(false);
        setKb(true);
        setFocusKey((n) => n + 1);
      },
      // Escape leaves the field: what was typed and not sent goes, the conversation goes on by voice.
      toVoice: () => {
        setTyped("");
        dropDraftToSpeak();
      },
    };
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || e.isComposing) return;
      const k = keyState.current;
      if (e.key === "Escape" && k.kb) {
        e.preventDefault();
        k.toVoice();
        return;
      }
      const el = e.target as HTMLElement | null;
      if (el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))) return;
      if (e.key.length !== 1 || e.key === " " || k.kb || !k.canAnswer) return;
      e.preventDefault();
      k.typeKey(e.key);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const kbKey = (n: number) => (
    <Key kind="quiet" n={n} sq aria-label={s.typeAnswer} onClick={() => openKb()}>
      <Ico name="kbd" />
    </Key>
  );
  const typeDock = (extra?: ReactNode): DockSpec => ({
    kind: "type",
    node: (
      <>
        {extra}
        {heardDraft ? <p className="sg-heardnote">{s.heardCheck}</p> : null}
        <TypeTray
          value={typed}
          onChange={setTyped}
          onSend={sendTyped}
          onVoice={voiceAllowed ? dropDraftToSpeak : undefined}
          osk={wide}
          lang={lang}
          busy={busy}
          focusKey={focusKey}
          sendLabel={heardDraft ? s.heardSend : undefined}
          voiceLabel={heardDraft ? s.heardAgain : undefined}
          review={heardDraft && heldReview ? { label: s.heardEdit, onEdit: () => (setHeldReview(false), setFocusKey((n) => n + 1)) } : undefined}
        />
      </>
    ),
  });
  // Without the microphone the patient's own words are typed: the field is there at once.
  const listenDock = (extra?: ReactNode): DockSpec => voiceAllowed ? ({
    kind: "listen",
    node: (
      <>
        {extra}
        <div className="sg-row">
          {kbKey(0)}
          {listening}
          <Key kind="pri" n={2} disabled={!turn.heard.trim()} onClick={() => send({ type: "finish" })}>
            {s.finished}
          </Key>
        </div>
      </>
    ),
  }) : typeDock(extra);
  const card = (node: ReactNode): DockSpec => ({ kind: "card", node: <div className="sg-card">{node}</div> });
  const keys = (list: { label: string; primary?: boolean; onClick: () => void }[]): DockSpec => {
    const key = (k: (typeof list)[number], n: number, grow = false) => (
      <Key key={k.label} kind={k.primary ? "pri" : undefined} n={n} grow={grow} wrap onClick={k.onClick}>
        {k.label}
      </Key>
    );
    // Two answers ("Evet, anlatayım" / "Bu kadar, başka yok"): equal keys side by side on one grid, the
    // keyboard key on their row (owner screenshot: never a row of its own beside empty space); with the
    // microphone it sits in the listening bar below. A narrow tray stacks them (stage.css, container query).
    if (list.length === 2 && list.every((k) => !k.primary))
      return {
        kind: "keys",
        node: (
          <>
            <div className={voiceAllowed ? "sg-pair" : "sg-pair sg-pair--kb"}>
              {list.map((k, n) => key(k, n))}
              {voiceAllowed ? null : kbKey(2)}
            </div>
            {voiceAllowed ? (
              <div className="sg-row">
                {kbKey(2)}
                {listening}
              </div>
            ) : null}
          </>
        ),
      };
    // Without the listening bar the keyboard key shares the last row with a plain key (or the only key),
    // never a row alone; a primary key among others keeps its whole row.
    const tail = !voiceAllowed && list.length > 0 && (list.length === 1 || !list.at(-1)!.primary) ? list.at(-1)! : null;
    return {
      kind: "keys",
      node: (
        <>
          {/* 3f.2 (owner, #271 item 4a): the choices share the tray's width, side by side when they fit */}
          {(() => {
            const shown = tail ? list.slice(0, -1) : list;
            return shown.length > 1 && shown.length <= 3 ? <div className="sg-keys">{shown.map((k, n) => key(k, n))}</div> : shown.map((k, n) => key(k, n));
          })()}
          <div className="sg-row">
            {tail ? key(tail, list.length - 1, true) : null}
            {kbKey(list.length)}
            {voiceAllowed ? listening : null}
          </div>
        </>
      ),
    };
  };

  const heardPressed = (codes: readonly string[] | null): "yes" | "no" | null => (codes?.[0] === "yes" ? "yes" : codes?.[0] === "no" ? "no" : null);
  /** RB-67 beside the options (#429): the words in the field, the keys to send them or say them again. */
  const draftTray = () => (
    <>
      <p className="sg-heardnote">{s.heardCheck}</p>
      <TypeTray
        value={typed}
        onChange={setTyped}
        onSend={sendTyped}
        onVoice={voiceAllowed ? dropDraftToSpeak : undefined}
        osk={false}
        lang={lang}
        busy={busy}
        autoFocus={false}
        onFieldTap={() => {
          setHeardDraft((d) => (d ? { ...d, withOptions: false } : d));
          setFocusKey((n) => n + 1);
        }}
        sendLabel={s.heardSend}
        voiceLabel={s.heardAgain}
      />
    </>
  );
  /** `tray`: what we heard, in the field under the options (RB-67 on a choice question, #429). */
  /** #425's replay key (her voice could not be heard) while the body map is up: it stands in the map's controls row,
   *  beside the chips, so it never lies under them (owner 2026-12-26: «Dinle» under «Diğer» when the audio failed). */
  function mapReplay(): ReactNode {
    const sayLine = shownStep(turn)?.line ?? null;
    const missed = sayLine && !holding && speech.missed && speech.missed.id === sayLine.id ? speech.missed : null;
    if (!missed) return null;
    return (
      <button type="button" className="sg-alt sg-alt--inline sg-listen" onClick={() => speech.replay(missed)}>
        {t.intro.listen}
      </button>
    );
  }
  function questionDock(a: Extract<Ask, { kind: "question" }>, tray?: ReactNode): DockSpec {
    const q: Question = a.q;
    // The option heard: pressed while it waits to be sent, or while the field still holds the words that named it.
    const drafted = heardDraft?.withOptions && heardDraft.itemId === q.item_id && heardDraft.codes?.length && typed.trim() === heardDraft.text.trim() ? heardDraft.codes : null;
    const heardHere = heardPick && heardPick.itemId === q.item_id ? heardPick.codes : drafted;
    const fixingThis = fixing?.q.item_id === q.item_id;
    const before = fixingThis ? chat.msgs.find((m) => m.id === fixing?.id) : null;
    const old = before?.from === "patient" ? (before.card?.value ?? "") : "";
    const cancel = fixingThis ? { label: t.chat.fixCancel, onClick: () => tapAnswer(t.chat.fixCancel, () => copy && dispatch({ type: "fixCancel", copy })) } : null;
    const check = asksConfirm(a, q) ? toldConfirm(q) : null;
    const { chips } = exampleChips(q, t, lang, true);
    const unknown = chips.find((c) => c.quiet && c.value === "unknown");
    const skip = convo.skippable && convo.skippable.item_id === q.item_id ? convo.skippable : null;
    const quietRow = (n: number, keyboard = true) => (
      <div className="sg-row">
        {unknown ? (
          <Key kind="quiet" grow n={n} onClick={() => tapAnswer(unknown.label, () => convo.pick(q, unknown.value, unknown.label))}>
            {unknown.label}
          </Key>
        ) : skip ? (
          <Key kind="quiet" grow n={n} onClick={() => tapAnswer(t.chat.skip, () => void convo.submit(skip, null, t.chat.skip, "typed", true))}>
            {t.chat.skip}
          </Key>
        ) : (
          <span className="sg-grow" />
        )}
        {keyboard ? kbKey(n + 1) : null}
      </div>
    );
    if (check) {
      const shown: ShownChoice = { itemId: q.item_id, kind: "yn", codes: ["yes", "no"], multi: false, check: { absent: q.kind === "yes_no" && check.value === "no" } };
      return {
        kind: "yn", shown,
        alt: cancel,
        node: (
          <>
            <YesNo yes={t.chat.yes} no={t.chat.no} pressed={heardPressed(heardHere)} onPick={(v) => (v === "yes" ? tapAnswer(check.label, () => convo.pick(q, check.value, check.label)) : tapAnswer(t.chat.no, () => dispatch({ type: "confirmNo", q })))} />
            {quietRow(2, !tray)}
            {tray}
          </>
        ),
      };
    }
    if (q.kind === "yes_no" && q.page && pageOpen === q.item_id) {
      const page = q.page;
      return {
        ...card(
          <PageCounts
            page={page}
            onDone={(counts) => {
              for (const [item, n] of Object.entries(pageAnswers(counts))) pageCounts.current.set(item, n);
              setPageOpen(null);
              tapAnswer(t.chat.yes, () => convo.pick(q, "yes", t.chat.yes));
            }}
          />,
        ),
        alt: cancel,
      };
    }
    if (q.kind === "yes_no" && !q.examples?.length) {
      const shown: ShownChoice = { itemId: q.item_id, kind: "yn", codes: ["yes", "no"], multi: false };
      const pressed = heardPressed(heardHere) ?? (fixingThis ? (old === t.chat.yes ? "yes" : old === t.chat.no ? "no" : null) : null);
      return {
        kind: "yn", shown,
        alt: cancel,
        node: (
          <>
            <YesNo
              yes={t.chat.yes}
              no={t.chat.no}
              pressed={pressed}
              onPick={(v) => {
                // A red-flag fact told: from here on nothing celebrates.
                if (v === "yes" && q.red_flag) hushRewards();
                // Pack revision 41: "Evet" to a page's gate shows its counts on the same screen; "Hayır" leaves them.
                if (v === "yes" && q.page) return setPageOpen(q.item_id);
                tapAnswer(v === "yes" ? t.chat.yes : t.chat.no, () => convo.pick(q, v, v === "yes" ? t.chat.yes : t.chat.no));
              }}
            />
            {quietRow(2, !tray)}
            {tray}
          </>
        ),
      };
    }
    const answer = (value: unknown) => {
      const label = valueLabel(q, value, t, lang);
      tapAnswer(label, () => convo.pick(q, value, label));
    };
    if (isOnset(q)) return { ...card(<OnsetStrip q={q} onPick={(code, label) => tapAnswer(label, () => convo.pick(q, code, label))} />), alt: cancel };
    if (isZeroToTen(q)) return { ...card(<ScaleRow label={s.field} onPick={answer} />), alt: cancel };
    if (isStepper(q)) return { ...card(<Stepper q={q} onDone={answer} />), alt: cancel };
    if (q.kind === "date") return { ...card(<DatePick onDone={answer} />), alt: cancel };
    const main = chips.filter((c) => !c.quiet);
    if (main.length >= 2) {
      const multi = q.kind === "multi_choice";
      const options: Option[] = main.map((c) => ({ code: String(c.value ?? c.key), label: c.label }));
      const exclusive: Option[] = chips.filter((c) => c.quiet).map((c) => ({ code: String(c.value ?? c.key), label: c.label }));
      const picked = multi ? a.picked : (heardHere ?? (fixingThis ? main.filter((c) => c.label === old).map((c) => String(c.value ?? c.key)) : []));
      const shown: ShownChoice = { itemId: q.item_id, kind: "opts", codes: [...options, ...exclusive].map((o) => o.code), exclusive: exclusive.map((o) => o.code), multi };
      const labels = main.filter((c) => a.picked.includes(String(c.value))).map((c) => c.label).join(", ");
      const pickOne = (o: Option) => {
        const c = chips.find((x) => String(x.value ?? x.key) === o.code);
        if (!c) return;
        if (multi && !c.quiet) return dispatch({ type: "toggle", code: o.code });
        tapAnswer(c.label, () => (c.value === undefined ? void convo.interpret(q, c.label, "typed") : convo.pick(q, c.value, c.label)));
      };
      // A pack's body-place question (pain_sites, skin_sites) opens the body map: the pack's own codes and labels
      // are its regions (bodymap/sites.ts), the controls in the overlay's signed words (`q.body_map.ui`).
      if (multi && q.body_map && isBodySiteItem(q.item_id)) {
        const regions = options.map((o) => ({ code: o.code, label: o.label, view: "front", side: "" }));
        return {
          kind: "opts", shown, replayInMap: true,
          alt: cancel,
          node: (
            <>
              <BodyMap
                regions={regions}
                view="front"
                picked={a.picked}
                ui={q.body_map.ui}
                item={q.item_id}
                child={!!state.answerer && state.answerer.age_band !== "teen"}
                proxy={state.answerer?.value === "parent"}
                onSet={(codes) => dispatch({ type: "placeSet", codes })}
                lead={mapReplay()}
              />
              <div className="sg-row">
                {exclusive.map((o, n) => (
                  <Key key={o.code} kind="quiet" grow n={n} wrap onClick={() => pickOne(o)}>
                    {o.label}
                  </Key>
                ))}
                {kbKey(exclusive.length)}
              </div>
              <Key kind="pri" n={exclusive.length + 1} disabled={a.picked.length === 0} onClick={() => tapAnswer(labels, () => void convo.submit(q, a.picked, labels, "typed"))}>
                <Ico name="check" />
                {s.next}
              </Key>
              {tray}
            </>
          ),
        };
      }
      return {
        kind: "opts", shown,
        alt: cancel,
        node: (
          <>
            {/* every answer one card of the grid, "I do not know" included; the keyboard fills a hole of the last
                row, else it stands below with Devam (many-choice) or the listening bar */}
            <Options
              options={options}
              exclusive={exclusive}
              picked={picked}
              label={q.text_tr}
              onPick={pickOne}
              animate={presentation.stage.icon_animations}
              multi={multi}
              item={q.item_id}
              typing={tray ? undefined : { label: s.typeAnswer, onClick: () => openKb() }}
              trailing={
                multi ? (
                  <Key kind="pri" grow n={options.length + exclusive.length + 1} disabled={a.picked.length === 0} onClick={() => tapAnswer(labels, () => void convo.submit(q, a.picked, labels, "typed"))}>
                    {s.next}
                  </Key>
                ) : voiceAllowed && !tray ? (
                  listening
                ) : undefined
              }
            />
            {tray}
          </>
        ),
      };
    }
    // The patient's own words: voice with the tray listening, or typing (a correction starts from the old words).
    const spec = listenDock(unknown || skip ? quietRow(3, false) : undefined);
    return { ...spec, alt: cancel };
  }

  /** `under`: the dock as drawn without the field (the field held under it, #429). */
  function dockFor(under = false): DockSpec {
    if (inIntro)
      return {
        kind: "cta",
        node: (
          <Key kind="pri" onClick={begin}>
            {s.ready}
          </Key>
        ),
      };
    if (!canAnswer || !ask || !copy) return { kind: "none", node: null };
    if (!optionsShown) return { kind: "none", node: null };
    // Sim review r25 U1: after a second unread reply the answer buttons are offered, also while typing.
    // #429: what was heard for a choice question stands in the field under its options (they stay in view);
    // the full keyboard comes once the patient touches the field.
    // Owner decision 127 kept on every other control (a scale, a date, the facts, the department, keys): the
    // words wait in the field under it, nothing is sent until the patient sends them or answers on it.
    if (kb && !under && heardDraft?.withOptions && (ask.kind !== "question" || heardDraft.itemId === ask.q.item_id)) {
      const tray = draftTray();
      const spec = ask.kind === "question" ? questionDock(ask, tray) : dockFor(true);
      if (spec.kind === "yn" || spec.kind === "opts") return ask.kind === "question" ? spec : { ...spec, node: <>{spec.node}{tray}</> };
      if (spec.kind === "card" || spec.kind === "keys") return { ...spec, node: <>{spec.node}{tray}</> };
    }
    if (kb && !under && !(ask.kind === "question" && ask.offer)) {
      const cancel = fixing ? { label: t.chat.fixCancel, onClick: () => tapAnswer(t.chat.fixCancel, () => dispatch({ type: "fixCancel", copy })) } : null;
      return { ...typeDock(), alt: cancel };
    }
    const c = t.chat;
    const b2 = t.booth2;
    switch (ask.kind) {
      case "question":
        return questionDock(ask);
      case "narrative":
        return listenDock();
      case "narrativeMore":
        return keys([
          { label: b2.narrativeMoreYes, onClick: () => tapAnswer(b2.narrativeMoreYes, () => dispatch({ type: "narrativeMore", more: true, copy }), true) },
          // Equal weight (owner screenshot): stopping is never the emphasised answer.
          { label: b2.narrativeMoreNo, onClick: () => tapAnswer(b2.narrativeMoreNo, convo.finishNarrative, true) },
        ]);
      case "department": {
        const booked = convo.booked;
        if (!ask.choosing && booked)
          return keys([
            // A pair is two equal answers; alone, "Evet, buraya geldim" is the one way on.
            { label: c.deptYes, primary: convo.others.length === 0, onClick: () => tapAnswer(c.deptYes, () => convo.chooseDept(booked)) },
            ...(convo.others.length ? [{ label: c.deptOther, onClick: () => tapAnswer(c.deptOther, () => dispatch({ type: "deptChoose", copy })) }] : []),
          ]);
        return card(
          <DepartmentPicker
            departments={booth.departments}
            lang={lang}
            value={null}
            suggested={booked?.code ?? null}
            copy={{ list: c.deptList, search: c.deptSearch, none: c.deptNone, clear: c.deptClear, count: c.deptCount, suggested: c.deptBookedTag }}
            onPick={(d) => tapAnswer(deptName(d, lang), () => convo.chooseDept(d))}
          />,
        );
      }
      case "facts":
      case "factEdit": {
        const facts = chat.facts;
        if (!facts) return { kind: "none", node: null };
        if (ask.kind === "factEdit") return { ...listenDock(), alt: { label: c.fixCancel, onClick: () => dispatch({ type: "factsEditCancel" }) } };
        const changed = facts.rejected.length > 0 || Object.keys(facts.edits).length > 0;
        return card(
          <FactsCard
            facts={facts}
            editing={null}
            onToggle={(id) => dispatch({ type: "factsToggle", id })}
            onEdit={(id) => {
              hush();
              dispatch({ type: "factsEdit", id, copy });
            }}
            onCancelEdit={() => dispatch({ type: "factsEditCancel" })}
            onYes={() => tapAnswer(changed ? b2.factsSave : b2.factsAllYes, () => convo.confirmFacts(facts), true)}
          />,
        );
      }
      case "entries":
        return card(
          <EntryChips
            key={`${ask.q.item_id}:${ask.said}`}
            entries={ask.entries}
            settled={ask.settled}
            kind={listKind(ask.q.item_id) ?? "medicines"}
            voice={ask.voice}
            onDone={(drafts) => {
              send({ type: "sent", tapped: true });
              convo.submitEntries(ask, drafts);
            }}
            clarify={(entry, mode, history) => api.clarify(sessionId, ask.q.item_id, { entry, mode, history })}
            lean={!!booth.features.lean_confirm}
          />,
        );
      case "listReply":
        return card(
          ask.fixing || hasVague(ask.reply.entries, ask.reply.kind) ? (
            <EntryChips
              key={`fix:${ask.q.item_id}:${ask.said}`}
              entries={ask.fixing ? forFixing(ask.reply.entries) : ask.reply.entries}
              kind={ask.reply.kind}
              voice={false}
              onDone={(drafts) => {
                send({ type: "sent", tapped: true });
                convo.listYes(ask, drafts.filter((d) => d.decision !== "dont_know"));
              }}
            />
          ) : (
            <ListReplyCard
              entries={ask.reply.entries}
              onYes={(drafts) => {
                send({ type: "sent", tapped: true });
                convo.listYes(ask, drafts);
              }}
              onFix={() => dispatch({ type: "listFix" })}
            />
          ),
        );
      case "choose": {
        const [offered] = ask.candidates;
        if (ask.check && offered) {
          return {
            kind: "yn",
            node: (
              <>
                <YesNo
                  yes={ask.heard ? t.meds.yes : t.chat.yes}
                  no={t.chat.no}
                  onPick={(v) =>
                    v === "yes"
                      ? tapAnswer(ask.heard ? t.meds.yes : c.factYes, () => convo.pick(ask.q, offered.value, offered.label), true)
                      : tapAnswer(c.confirmNo, () => dispatch({ type: ask.heard ? "typeAnswer" : "retry", q: ask.q, copy }), true)
                  }
                />
                <div className="sg-row">
                  <span className="sg-grow" />
                  {kbKey(2)}
                </div>
              </>
            ),
          };
        }
        return keys([
          ...ask.candidates.map((cand) => ({ label: cand.label, onClick: () => tapAnswer(cand.label, () => convo.pick(ask.q, cand.value, cand.label), true) })),
          { label: c.confirmNo, onClick: () => tapAnswer(c.confirmNo, () => dispatch({ type: "retry", q: ask.q, copy }), true) },
        ]);
      }
      case "place": {
        // RB-58/59/60: the place question. Its words are the server's (signed overlay); spoken or typed answers
        // still work (useConversation, `place`).
        const pl = ask.place;
        if (pl.kind === "question") {
          const answer = (value: "yes" | "no" | "unknown", label: string) => tapAnswer(label, () => void convo.answerPlace({ area: null, question_id: pl.question_id, value }), true);
          return {
            kind: "yn",
            node: (
              <>
                <YesNo yes={c.yes} no={c.no} onPick={(v) => answer(v, v === "yes" ? c.yes : c.no)} />
                <div className="sg-row">
                  <Key kind="quiet" grow n={2} onClick={() => answer("unknown", c.unknown)}>
                    {c.unknown}
                  </Key>
                  {kbKey(3)}
                </div>
              </>
            ),
          };
        }
        const names = new Map(pl.regions.map((r) => [r.code, r.label]));
        const chosen = ask.picked.map((k) => names.get(k) ?? k).join(", ");
        const done = (
          <>
            <div className="sg-row">
              <Key kind="quiet" grow n={0} wrap onClick={() => tapAnswer(pl.ui.not_sure ?? c.unknown, () => void convo.answerPlace({ area: pl.area, question_id: null, not_sure: true }))}>
                {pl.ui.not_sure ?? c.unknown}
              </Key>
              {kbKey(1)}
            </div>
            <Key kind="pri" n={2} disabled={ask.picked.length === 0} onClick={() => tapAnswer(chosen, () => void convo.answerPlace({ area: pl.area, question_id: null, codes: ask.picked }))}>
              <Ico name="check" />
              {pl.ui.confirm ?? c.done}
            </Key>
          </>
        );
        if (pl.map)
          return {
            kind: "opts",
            replayInMap: true,
            node: (
              <>
                <BodyMap
                  regions={pl.regions}
                  view={pl.view}
                  picked={ask.picked}
                  ui={pl.ui}
                  fine={pl.fine}
                  child={!!state.answerer && state.answerer.age_band !== "teen"}
                  proxy={state.answerer?.value === "parent"}
                  onSet={(codes) => dispatch({ type: "placeSet", codes })}
                  lead={mapReplay()}
                />
                {done}
              </>
            ),
          };
        const options: Option[] = pl.regions.map((r) => ({ code: r.code, label: r.label, glyph: "body" }));
        return {
          kind: "opts",
          node: (
            <>
              <Options options={options} picked={ask.picked} label={pl.text} onPick={(o) => dispatch({ type: "placeToggle", code: o.code })} />
              {done}
            </>
          ),
        };
      }
      case "site": {
        const q = t.siteAsk.questions[ask.site.ask as keyof typeof t.siteAsk.questions];
        if (!q) return { kind: "none", node: null };
        const label = (k: string) => (q.options as Record<string, string>)[k] ?? k;
        const options: Option[] = ask.site.options.map((k) => ({ code: k, label: label(k), glyph: "body" }));
        return {
          kind: "opts",
          node: (
            <>
              <Options
                options={options}
                picked={ask.picked}
                label={q.text}
                onPick={(o) => (ask.site.multiple ? dispatch({ type: "siteToggle", key: o.code }) : tapAnswer(o.label, () => void convo.answerSite(ask.site.ask, [o.code])))}
                trailing={
                  ask.site.multiple ? (
                    <Key kind="pri" grow n={options.length} disabled={ask.picked.length === 0} onClick={() => tapAnswer(ask.picked.map(label).join(", "), () => void convo.answerSite(ask.site.ask, ask.picked))}>
                      {t.siteAsk.done}
                    </Key>
                  ) : undefined
                }
              />
            </>
          ),
        };
      }
    }
  }
  const dock = dockFor();
  const shownNow: ShownChoice | null = dock.kind === "yn" || dock.kind === "opts" ? (dock.shown ?? null) : null;
  useLayoutEffect(() => {
    shownRef.current = shownNow;
    dockKindRef.current = dock.kind;
    liveRef.current = { questionId, open: canAnswer };
  });

  // The patient's own sizes (RB-68 round 10): ONE size control (the text and the answer pictures together) and
  // the speech rate, each with its value shown: steps that grow toward +, the rate also by its signed name. They
  // have a round key of their own in the top band ("Yazı ve resim boyutu") and stay in the summary sheet as well.
  const stops = getRateStops();
  const rateAt = Math.max(0, stops.indexOf(rate));
  // the signed names belong to the five RB-31 rates; a stop between them (the booth's own step) shows its steps only
  const named = RATE_STEPS.findIndex((x) => Math.abs(x - rate) < 0.005);
  const rateName = named >= 0 ? (t.speechRate.names[named] ?? null) : null;
  const steps = (total: number, at: number) => (
    <span className="sg-size__steps" aria-hidden="true">
      {Array.from({ length: total }, (_, n) => (
        <i key={n} style={{ height: `${Math.round(38 + (62 * n) / Math.max(1, total - 1))}%` }} data-on={n <= at ? "" : undefined} />
      ))}
    </span>
  );
  const sizeTools = (
    <>
      {/* ONE size control: the text and the answer pictures together, three stops (textSize.ts; this session only),
          named with the owner-signed words of decision 129 ("Yazı ve resim boyutu", textSize.both). */}
      <div className="sg-row sg-size" role="group" aria-label={t.textSize.both.group} data-size="text" data-level={textLv}>
        <Key kind="quiet" sq aria-label={t.textSize.both.smaller} disabled={textLv === 0} onClick={() => stepTextLevel(-1)}>
          <Ico name="minus" />
        </Key>
        <span className="sg-live sg-grow sg-size__name">
          <span>{t.textSize.both.group}</span>
          {steps(3, textLv)}
          {/* the current step by name, under the bars, as the speech rate names its stop */}
          <span className="sg-size__value" role="status">
            {t.textSize.both.names[textLv]}
          </span>
        </span>
        <Key kind="quiet" sq aria-label={t.textSize.both.larger} disabled={textLv === 2} onClick={() => stepTextLevel(1)}>
          <Ico name="plus" />
        </Key>
      </div>
      {/* a live sample: one answer card at the current step, so the patient sees what the control changes */}
      <div className="sg-size__preview" aria-hidden="true">
        <span className="sg-size__card">
          {/* eslint-disable-next-line @next/next/no-img-element -- a bundled icon, decorative */}
          <img src={iconSrc("tablets")} alt="" width={128} height={128} draggable={false} decoding="async" />
          <b lang={lang}>{SIZE_SAMPLE[lang] ?? "Aa"}</b>
        </span>
      </div>
      {maySpeak ? (
        <div className="sg-row sg-size" role="group" aria-label={t.speechRate.group} data-size="rate" data-level={rateAt}>
          <Key kind="quiet" sq aria-label={t.speechRate.slower} disabled={rateAt === 0} onClick={() => stepSpeechRate(-1)}>
            <Ico name="minus" />
          </Key>
          <span className="sg-live sg-grow sg-size__name">
            <span>{t.speechRate.group}</span>
            {steps(stops.length, rateAt)}
            {rateName ? (
              <span className="sg-size__value" role="status">
                {rateName}
              </span>
            ) : null}
          </span>
          <Key kind="quiet" sq aria-label={t.speechRate.faster} disabled={rateAt === stops.length - 1} onClick={() => stepSpeechRate(1)}>
            <Ico name="plus" />
          </Key>
        </div>
      ) : null}
    </>
  );

  // ── what is on screen ──
  const line = shown?.line ?? null;
  // RB-57: the line on screen is the one "Sorun bildir" quotes (said aloud or not).
  const lineText = line?.text ?? null;
  const lineClip = line?.clip ?? null;
  useEffect(() => {
    if (lineText) lineShown(lineText, lineClip);
  }, [lineText, lineClip]);
  const count = line ? line.text.split(/\s+/).filter(Boolean).length : 0;
  const speakingNow = step?.kind === "say" && step.line.id === line?.id;
  const lit = line ? (speakingNow ? litWords(count, said.at === stepAt ? said.f : 0) : count) : 0;
  // Lead-in lines of the same turn stay above the question (her explanation, said first). Plain derivation:
  // the React Compiler memoizes it (a manual memo on `shown` could not be preserved).
  const leadBefore = shown?.line.question ? turn.steps.slice(0, turn.steps.indexOf(shown)) : [];
  const lead = leadBefore
    .filter((x): x is Extract<typeof x, { kind: "say" }> => x.kind === "say" && (x.by === "host" || !!x.line.hostLine) && x.role === "line")
    .slice(-2)
    .map((x) => x.line);
  // The speaker label drives what is on screen (owner addendum 2026-12-22, item 7): Viva her figure, Vida her
  // card (and her figure on video), Vela her sound-wave badge, never a face.
  const shownCast = shownBy ? castOf(speakerOf(shownBy), settings.colleagueMode) : null;
  const byCol = !!shownCast && shownCast.speaker !== "viva";
  // The caption over an off-screen voice: the colleague's name, or "Vela soruyor" (signed phrase).
  // In the opening Vela introduces herself: her name alone, not "Vela soruyor".
  // 3f.2 (owner, #271 item 2): "Vela soruyor" only over a question she asks; over any other line of hers (the
  // safety line, a lead-in the api had her voice because the host has no clip of it on this pod) her name alone.
  const velaAsks = !inIntro && !!shown?.line.question;
  const offName = shownBy === "vela" ? (velaAsks ? (copy?.p.offscreen_asks ?? t.chat.phrases.offscreen_asks).replace("{name}", presentation.vela.name) : presentation.vela.name) : presentation.colleague.name;
  // The tile over her torso: the patient's words as they are heard, or why they cannot be heard.
  // The distance hint stands in the listening bar where the dock has one, else in this tile (no words yet).
  // Why she cannot hear is no longer this tile's line: it is its own notice (MicNotice, below).
  const barHint = dock.kind === "listen" || dock.kind === "keys";
  // #472: the patient's own words in the tile (not a notice about the microphone), which a tap opens for editing.
  const heardWords = turn.heard || (micLive && turn.voiced ? stt.text : "");
  const heard = heardWords || (hint && !barHint ? s.hearing[hint] : "");
  // Why she cannot hear: one state per fault (MicNotice), typing always offered; none while muted or typing.
  // A notice is shown only once its line is signed (the no-speech notice: owner decision 166).
  const micFault = voiceAllowed && !turn.muted && stt.fault && (micLost || (micLive && stt.fault.fault === "no_speech" && boothErrorSigned("mic.noSpeech"))) && dock.kind !== "type" ? stt.fault : null;
  // One thing at a time over her: a tall control (tiles, a card, the field) stands alone, without the tile.
  const heardPlace = dock.kind !== "type" && dock.kind !== "opts" && dock.kind !== "card";
  // v1.0.1 option (voice.mound, off until the owner picks): the mound under the heard words, fed by the same voice as the
  // edge glow; the tile stands while they speak, before the first word (its words land into it as they are heard)
  const mound = presentation.voice.mound !== "off" && heardPlace ? presentation.voice.mound : null;
  const heardShown = heardPlace && (!!heard || (!!mound && micLive && (vadSpeech || !!heardWords)));
  const long = !!line && line.text.length + lead.reduce((n, l) => n + l.text.length, 0) > 120;
  // Walkthrough item 10: what the patient typed or said, once sent, stays quietly on screen (an echo of what
  // was recorded) until their next answer. A tapped key needs none: the key itself showed the answer.
  const echo = useMemo(() => {
    const m = [...chat.msgs].reverse().find((x) => x.from === "patient");
    return m && m.from === "patient" && m.via !== "chip" && m.text.trim() ? { id: m.id, text: m.text.trim() } : null;
  }, [chat.msgs]);
  const heardRef = useRef<HTMLDivElement>(null);
  const dockRef = useRef<HTMLDivElement>(null);
  // Safety (C-MED, v1.0.0): a tap on an answer tile is ignored while the tiles are still moving into place.
  useSettledTaps(dockRef, voidedTap);
  const barRef = useRef<HTMLDivElement>(null);
  const allDone = stations.length > 0 && stations.every((x) => x.state === "done");

  // Keyboard-first input (stage/keyboardFirst.ts): a physical keyboard gives every answer; voice stays primary.
  const keysLive = useRef({ kb, voiceAllowed, alt: dock.alt, kind: dock.kind, sheet, reporting, typeLabel: s.typeAnswer, openKb, dropDraftToSpeak });
  useEffect(() => {
    keysLive.current = { kb, voiceAllowed, alt: dock.alt, kind: dock.kind, sheet, reporting, typeLabel: s.typeAnswer, openKb, dropDraftToSpeak };
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const k = keysLive.current;
      const tray = dockRef.current;
      if (e.defaultPrevented || !tray || k.sheet !== null || k.reporting) return;
      const target = e.target instanceof Element ? e.target : null;
      const keys = [...tray.querySelectorAll<HTMLElement>("button:not(:disabled), [role='checkbox'], [role='button']")].filter((el) => el.offsetParent !== null && !el.closest(".sg-osk"));
      const tiles = [...tray.querySelectorAll<HTMLButtonElement>(".sg-opt:not(:disabled)")].filter((el) => el.offsetParent !== null);
      const offersTyping = k.kind === "type" || !!tray.querySelector(`[aria-label="${CSS.escape(k.typeLabel)}"]`);
      const action = keyAction(e, target, {
        typing: k.kb,
        canType: offersTyping,
        voice: k.voiceAllowed,
        back: !!k.alt,
        tiles: tiles.length,
        keys: keys.length,
        rtl: getComputedStyle(tray).direction === "rtl",
      });
      if (!action) return;
      e.preventDefault();
      switch (action.do) {
        case "type":
          // The first character is kept: it is in the field when it opens, the caret after it.
          keyedRef.current = true;
          setTyped((v) => v + action.ch);
          if (k.kb) setFocusKey((n) => n + 1);
          else k.openKb();
          break;
        case "tile":
          tiles[action.n - 1]?.click();
          break;
        case "confirm": {
          const primary = [...tray.querySelectorAll<HTMLButtonElement>(".sg-key--pri:not(:disabled), .sg-card .ov-btn--primary:not(:disabled)")].filter((el) => el.offsetParent !== null);
          if (primary.length === 1) primary[0]!.click();
          break;
        }
        case "voice":
          k.dropDraftToSpeak();
          break;
        case "back":
          k.alt?.onClick();
          break;
        case "move": {
          const at = keys.indexOf(document.activeElement as HTMLElement);
          const next = keys[at < 0 ? (action.by > 0 ? 0 : keys.length - 1) : Math.min(keys.length - 1, Math.max(0, at + action.by))];
          next?.focus();
          break;
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // The kiosk's keyboard sheet is up (a phone types on its own keyboard, in the ordinary tray).
  const osk = dock.kind === "type" && wide;
  const rootRef = useStageLayout(showCol ? "colleague" : "host", [dock.kind, padOn ? "" : (sheet ?? ""), size.dh, size.dkw, heardShown ? 1 : 0, echo?.id ?? 0, line?.id ?? 0, lead.length, moment?.title ?? "", showCol ? 1 : 0].join("|"));

  // the summary sheet: the one size control (with the speech rate) and the way to finish early
  const summaryTools = (
    <>
      {sizeTools}
      {state.can_finish_early ? (
        <Key kind="quiet" disabled={busy} onClick={() => openTired.current()}>
          {s.summary.tired}
        </Key>
      ) : null}
    </>
  );
  // under her notepad (RB-62): only the reading speed and the way to finish early, so the page keeps its room (the
  // size control has its own key in the top band)
  const padTools = (
    <>
      {maySpeak ? (
        <div className="sg-row" role="group" aria-label={t.speechRate.group}>
          <Key kind="quiet" sq aria-label={t.speechRate.slower} onClick={() => stepSpeechRate(-1)}>
            <Ico name="minus" />
          </Key>
          {/* 3f.1: the sheet's title already says "Konuşma hızı": the stepper shows the speed itself (its signed
              name for the five RB-31 rates, else the rate) */}
          <span className="sg-live sg-grow" style={{ justifyContent: "center" }} aria-live="polite" data-testid="rate-now">
            {rateName ?? `${new Intl.NumberFormat(lang, { maximumFractionDigits: 1 }).format(rate)}×`}
          </span>
          <Key kind="quiet" sq aria-label={t.speechRate.faster} onClick={() => stepSpeechRate(1)}>
            <Ico name="plus" />
          </Key>
        </div>
      ) : null}
      {state.can_finish_early ? (
        <Key kind="quiet" disabled={busy} onClick={() => openTired.current()}>
          {s.summary.tired}
        </Key>
      ) : null}
    </>
  );
  const hasPadTools = maySpeak || !!state.can_finish_early;
  const summaryBody =
    sheet === "summary" ? (
      <SummaryBody
        sheet={padSheet}
        words={presentation.notepad.new_words ? NOTEPAD_WORDS[lang] : null}
        proxy={state.answerer?.value === "parent" || state.presentation?.audience === "parent" ? "child" : state.informant === "proxy" ? "other" : null}
        sub={allDone ? s.summary.allDone : mins != null ? s.summary.left(Math.max(1, mins)) : null}
        fixFor={convo.fixFor}
        onFix={(run) => editFrom("summary", run)}
        onClose={closeSheet}
        tools={!padOn && !collected ? summaryTools : undefined}
      />
    ) : null;

  return (
    <StageRoot
      rootRef={rootRef}
      stage={showCol ? "hv" : "call"}
      m="call"
      by={byCol ? "col" : null}
      sheet={padOn ? null : sheet}
      kb={osk}
      alt={!!dock.alt && !osk}
      col={(withHim && phase !== "lookaway") || meetFigure}
      level={micLive ? Math.min(1, stt.level * 2.2) : 0}
      vars={{ "--dh": `${dock.kind === "none" ? 0 : size.dh}px`, "--dkw": `${size.dkw}px` }}
      label={s.call}
      flags={{ quiet: quiet ? "" : undefined, level, thinking: thinking ? "" : undefined, icons: presentation.options.icons ? undefined : "off", notepad: padMode ?? (turnOn ? "turn" : undefined) }}
    >
      {({ lens, still }) => (
        <>
          {!still && motes.count > 0 ? <CelebrationLayer count={motes.count} ms={1500} id={motes.n} origin="say" paused={busyPatient || quiet} /> : null}
          {presentation.mascot.enabled ? (
            <Mascot
              className="sg-viva"
              preload={hostPreload}
              warm={presentation.mascot.clips_enabled}
              frame={padMode && padClip ? padFrame(frame(mascot, mascotSettings), padMode, padClip) : frame(mascot, mascotSettings)}
              onEnded={() => toMascot({ type: "ended" })}
              onWrapped={() => toMascot({ type: "wrapped" })}
              onFailed={(clip) => {
                lipsFallback("video failed to load or decode", clip);
                toMascot({ type: "failed", clip });
              }}
              onLate={(clip) => {
                lipsFallback("video could not follow its voice in time", clip);
                toMascot({ type: "late", clip });
              }}
              onHeld={(clip, on) => {
                if (on) lipsFallback("voice stalled under the video", clip);
                toMascot({ type: "held", clip, on });
              }}
            />
          ) : null}
          {/* The colleague is seen only on video; by voice he is a caption with his name, never an avatar. */}
          {/* Vela is never seen: while she speaks the colleague's figure is not on the stage either. */}
          {/* Hotfix 1.0.0a: an opening line of Viva's that Vela says still shows him while it names him. */}
          {video && (!velaTurn || meetFigure) && presentation.mascot.enabled ? (
            <Mascot
              className="sg-col"
              // Owner 2026-12-24: while the host introduces him, his own character video (loaded ahead through the opening).
              frame={colleagueFrame(phase === "colleague" && voiceAt(step) === "colleague" && sounding, mascotSettings, colFailed, MANIFEST, undefined, meetFigure)}
              preload={inIntro ? COLLEAGUE_CLIPS : []}
              warm={inIntro && presentation.mascot.clips_enabled}
              onFailed={(clip) => setColFailed((f) => [...f, clip])}
            />
          ) : null}

          <main className="sg-say" onPointerDownCapture={(e) => (e.target as Element).closest?.(".sg-listen") || send({ type: "tap", settings })}>
            {/* The patient's own words, as recorded: shown, not announced (they just said or typed them). */}
            {echo ? (
              <p className="sg-echo" key={`echo-${echo.id}`}>
                <span className="sg-echo__who">{s.field}</span>
                <span className="sg-echo__t" dir="auto">
                  “{echo.text}”
                </span>
              </p>
            ) : null}
            <div className="sg-say__live" aria-live="polite">
            {/* The section's moment is the notch's fuller form (stage/Notch.tsx): one confirmation, never a second line here. */}
            {holding ? (
              <div className="sg-say__turn">
                <p className="sg-pre">{t.chatx.hold.body}</p>
                <h1 className="sg-line">{t.chatx.hold.title}</h1>
              </div>
            ) : line ? (
              <div className={long ? "sg-say__turn is-long" : "sg-say__turn"} key={line.id} tabIndex={long || speech.missed?.id === line.id ? 0 : undefined}>
                {byCol ? (
                  <SpeakerCard speaker={shownCast?.mark === "wave" ? "vela" : "vida"} name={offName} live={(phase === "colleague" || (shownBy === "vela" && speech.speaking === line.id)) && sounding} level={speech.level} lens={lens} />
                ) : null}
                {/* Hotfix 1.0.0a: an opening line of Viva's said by Vela still shows who it names (Vela's badge once). */}
                {meetVida ? <SpeakerCard speaker="vida" name={presentation.colleague.name} live={false} level={speech.level} lens={lens} intro /> : null}
                {meetVela && !(byCol && shownCast?.mark === "wave") ? <SpeakerCard speaker="vela" name={presentation.vela.name} live={false} level={speech.level} lens={lens} intro /> : null}
                {aside && !byCol ? (
                  <p className="sg-pre sg-aside" role="status">
                    {aside.text}
                  </p>
                ) : null}
                {!byCol ? lead.map((l) => (
                  <p className="sg-pre" key={l.id}>
                    {l.text}
                  </p>
                )) : null}
                <h1 className="sg-line" data-line={shown?.role}>
                  <Words text={line.text} lit={lit} className="" />
                </h1>
              </div>
            ) : null}
            {/* #425: her voice could not be heard for this line (the retry included): one touch plays it. Under
                her words' scrolling region, never inside it: always in sight, and counted in her placement. */}
            {line && !holding && !dock.replayInMap && speech.missed && speech.missed.id === line.id ? (
              <button type="button" className="sg-alt sg-alt--inline sg-listen" onClick={() => speech.missed && speech.replay(speech.missed)}>
                {t.intro.listen}
              </button>
            ) : null}
            {thinking && !holding ? (
              <p className="sg-think" role="status">
                {thinking === "long" ? s.thinkingLong : s.thinking}
              </p>
            ) : null}
            {micFault ? <MicNotice info={micFault} onType={openKb} onRetry={stt.retry} /> : null}
            {/* Owner bug (bundle 4): a failed request's notice in the words' lane, like the microphone's: never over
                the answer keys, the dock, her words or the island. */}
            {notice ? <div className="sg-notice">{notice}</div> : null}
            </div>
            {/* Beside the keyboard sheet the way out stands under her words, not under the keys. */}
            {dock.alt && osk ? (
              <button type="button" className="sg-alt sg-alt--inline" onClick={dock.alt.onClick}>
                {dock.alt.label}
              </button>
            ) : null}
          </main>

          {/* The top band: the journey, then the round controls; they share one row, so a wider capsule moves them. */}
          <div ref={barRef} className="sg-top">
            <Journey stations={stations} fresh={fresh} bump={bump} pulse={pulse.n} headStart={headStart} fallback={t.chat.sections[state.screen === "question" ? "questions" : "story"]} lens={lens} expanded={sheet === "summary"} onOpen={() => (sheet === "summary" ? closeSheet() : setSheet("summary"))} />
          {/* #442: one round slot. With the answer list (`collected`) the journey bar is the one way to the answers (her
              notepad, with "Düzelt") and the slot holds the question page's tools (#440: never on the summary page); an
              older api keeps the history there (and the tools with the summary, as before). */}
          {!collected ? (
            <Glass lens={lens} className="sg-hist">
              <button type="button" aria-label={s.historyOpen} aria-expanded={sheet === "history"} onClick={() => setSheet((x) => (x === "history" ? null : "history"))}>
                <Ico name="history" />
              </button>
            </Glass>
          ) : hasPadTools && !padOn ? (
            <Glass lens={lens} className="sg-hist sg-pace">
              <button type="button" aria-label={maySpeak ? t.speechRate.group : s.summary.tired} aria-haspopup="dialog" aria-expanded={sheet === "tools"} onClick={() => setSheet((x) => (x === "tools" ? null : "tools"))}>
                <Ico name="pace" />
              </button>
            </Glass>
          ) : null}
          <Glass lens={lens} className="sg-hist sg-sizekey">
            <button type="button" aria-label={t.textSize.both.group} aria-expanded={sheet === "size"} onClick={() => setSheet((x) => (x === "size" ? null : "size"))}>
              <Ico name="size" />
            </button>
          </Glass>
          {voiceAllowed ? (
            <Glass lens={lens} className="sg-hist sg-mic">
              <button type="button" aria-label={micReason ? `${turn.muted ? s.micOn : s.micOff}. ${micReason}` : turn.muted ? s.micOn : s.micOff} aria-pressed={!turn.muted} onClick={() => send({ type: "mute", on: !turn.muted })}>
                <Ico name={turn.muted ? "micOff" : "mic"} />
              </button>
              {/* How the last answer was heard, on every dock (the listening bar is not on all of them); the «!»
                  always with its reason (owner request 2026-12-24). */}
              {micLive && quality ? <MicMark className="sg-qmark--badge" q={quality} goodLabel={s.hearing.qualityGood} reason={micReason} tip={reasonTip} /> : null}
            </Glass>
          ) : null}
          {presentation.reports.enabled && state.screen !== "red" ? (
            <Glass lens={lens} className="rp-slot">
              <ReportIssueButton ref={reportEntry} open={reporting} onOpen={() => setReporting(true)} />
            </Glass>
          ) : null}
          </div>
          {/* #441, hotfix 1.0.0a: the note's Dynamic Island, a black pill centred under this row (notch.css): never over a control. */}
          <MicReasonTip reason={micLive ? micReason : null} open={reasonTip.open} />
          <NoteNotch note={note} moment={shownMoment ? { n: shownMoment.n, text: s.sectionDone(shownMoment.title), rewarded, ripple: shownMoment.reward.ripple, ms: MOMENT_MS } : null} />

          <div ref={heardRef}>
            <Glass lens={lens} className={mound ? "sg-heard has-vm" : "sg-heard"} gone={!heardShown} aria-label={s.heard}>
              {/* #472: the words being heard are edited in place: a tap opens them in the field, the caret at their end.
                  Only where the patient answers in their own words (the listening dock): on an option or yes/no screen
                  the words are a spoken pick (decision 208), and a touch on them never turns it into typed text. */}
              <p {...(heardWords && dock.kind === "listen" ? { role: "button", tabIndex: 0, "data-edit": "", onClick: openKb, onKeyDown: (e: React.KeyboardEvent) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), openKb()) } : {})}>
                <Ico name="mic" />
                {mound ? <VoiceMound variant={mound} input={glowInput} text={heardWords} dir={lang === "ar" ? "rtl" : "ltr"} placeholder={heardWords ? undefined : heard} /> : <span className="t">{heard}</span>}
              </p>
            </Glass>
          </div>

          <div ref={dockRef} onPointerDownCapture={patientActs} onKeyDownCapture={patientActs}>
            <Glass
              fit
              lens={lens}
              variant="tray"
              gone={dock.kind === "none"}
              className={`sg-dock${dock.kind === "type" && wide ? " is-kb" : ""}`}
              data-d={dock.kind}
              style={{ "--glow": micLive && turn.voiced ? Math.min(1, stt.level * 2.2).toFixed(2) : 0 } as React.CSSProperties}
              onSize={(z) => setSize((p) => (p.dh === z.h && p.dkw === z.w ? p : { ...p, dh: z.h, dkw: z.w }))}
            >
              {/* Keyed by the question (kit 3f.2, owner: "the answer options appear plain"): two questions in a
                  row with the same answers (yes/no, or the same codes) reused the same buttons, so their
                  designed entrance (sg-keyin, staggered by --i) ran only once per run of such questions. */}
              <Fragment key={dockKey}>{dock.node}</Fragment>
            </Glass>
          </div>
          {dock.alt && !osk ? (
            <button type="button" className="sg-alt" onPointerDownCapture={patientActs} onClick={dock.alt.onClick}>
              {dock.alt.label}
            </button>
          ) : null}

          {turnOn && TURN ? (
            <TurnPad scene={TURN} still={reduced || weak || !presentation.mascot.clips_enabled} rootRef={rootRef} labelledBy="sg-sheet-title" onDone={padHidden}>
              {summaryBody}
            </TurnPad>
          ) : null}
          {padMode && padClip && padPage ? (
            <Notepad
              mode={padMode}
              page={padPage}
              clip={padClip.file}
              from={padClip.from ?? 0}
              hold={padClip.to ?? padPage.back[0] - 0.3}
              rate={{ show: LIFT_RATE, hide: LOWER_RATE }}
              rootRef={rootRef}
              labelledBy="sg-sheet-title"
              onClose={closeSheet}
              onHidden={padHidden}
              onStall={() => setPadStall(true)}
              tools={!collected && hasPadTools ? padTools : undefined}
            >
              {summaryBody}
            </Notepad>
          ) : null}
          <Sheet open={sheet !== null && !padOn} lens={lens} onClose={closeSheet}>
            {sheet === "summary" && !padOn ? (
              summaryBody
            ) : sheet === "size" ? (
              <SizeBody title={t.textSize.both.group} onClose={closeSheet}>
                {sizeTools}
              </SizeBody>
            ) : sheet === "tools" ? (
              <>
                <SheetHead title={maySpeak ? t.speechRate.group : s.summary.tired} onClose={closeSheet} />
                <div className="sg-tools-sheet">{padTools}</div>
              </>
            ) : sheet === "history" ? (
              <HistoryBody
                turns={turnsHistory}
                busy={chat.waiting || !!chat.fixing || !copy}
                onClose={closeSheet}
                onEdit={(id) => {
                  const m = chat.msgs.find((x) => x.id === id);
                  if (!copy || m?.from !== "patient" || !m.card) return;
                  editFrom("history", () => dispatch({ type: "reopen", id, copy }), { id, value: m.card.value });
                }}
              />
            ) : null}
          </Sheet>

          <p className="sg-sr" role="status">
            {note ? `${note.title}${note.label ? `: ${note.label}` : ""}` : ""}
          </p>
          {children}
          <ReportLine
            open={reporting}
            onClose={() => setReporting(false)}
            // Sent: back to the question (its answer controls); cancelled: back to "Sorun bildir".
            focusAfter={(how) => (how === "sent" ? dockRef.current?.querySelector<HTMLElement>("button:not([disabled]), input, textarea") : null) ?? reportEntry.current}
            speaker={state.question?.speaker ?? null}
            screen={state.screen}
            itemId={questionId}
            onReplay={maySpeak ? (l) => speech.replay({ id: Date.now(), text: l.text, clip: l.clipUrl }) : undefined}
          />
          <Dialog open={tired} title={t.common.tiredConfirmTitle} onClose={() => setTired(false)}>
            <p className="pw-lead">{t.common.tiredConfirmBody}</p>
            <div className="ov-btnpair">
              <Button variant="quiet" size="lg" onClick={() => setTired(false)}>
                {t.common.tiredConfirmNo}
              </Button>
              <Button variant="primary" size="lg" loading={busy} onClick={() => confirmTired.current()}>
                {t.common.tiredConfirmYes}
              </Button>
            </div>
          </Dialog>
        </>
      )}
    </StageRoot>
  );
}

/** RB-62: while the summary is on her notepad she plays her notepad clip (the lift, or the way down), or holds its still. */
function padFrame(f: Frame, mode: PadMode, clip: ClipInfo): Frame {
  // One fixed state while the notepad is up: what the turn asks of her meanwhile never restarts the clip.
  const base = { ...f, state: "idle" as const, fit: undefined, volume: 0, detail: clip.page?.detail, mouth: undefined, talking: undefined };
  if (mode === "still") return { ...base, clip: null, src: null, loop: false, from: 0, to: undefined, rate: 1, still: clip.page?.still ?? f.still };
  if (mode === "hide") return { ...base, src: clip.file, loop: false, from: clip.page?.back[0] ?? 0, to: undefined, rate: LOWER_RATE };
  return { ...base, src: clip.file, loop: false, from: clip.from ?? 0, to: clip.to, rate: LIFT_RATE };
}
