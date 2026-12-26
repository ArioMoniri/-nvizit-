"use client";
import { MaterialLayer } from "@/stage/material";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { speechAllowed } from "@/i18n/legal";
import { api, ApiError } from "@/lib/api";
import type { ScreenProps } from "@/booth/types";
import type { Presentation } from "@/lib/presentation";
import type { StoryView } from "@/lib/schemas";
import { useSpeech } from "@/chat/useSpeech";
import { departmentName } from "@/lib/localize";
import { configureSizes } from "@/lib/textSize";
import { configureSpeechRate } from "@/lib/speechRate";
import { dropTakes, heldSentences, holdTake } from "@/lib/storyTakes";
import { usePcmRecorder } from "@/hooks/usePcmRecorder";
import { Key } from "./Dock";
import { Glass } from "./Glass";
import { Ico } from "./icons";
import { Mascot } from "./Mascot";
import { ApprovedStamp, PaperPlane, Printer } from "./ScenePieces";
import { lowPower, StageRoot } from "./StageRoot";
import { frame, initialMascot, type Frame } from "./mascot";
import { spread, wordAt } from "./readAlong";
import { FADE_MS, NO_WORD_TIMINGS, TIMELINES, sceneClip, sceneMs, sceneVars, wordsOf, wordsRead, type WordTiming, type WordTimingSource } from "./scene";
import { useScene } from "./useScene";
import { useStageLayout } from "./useStageLayout";

/** While the story is being written (`409 story_not_ready`), ask again after this long. */
const RETRY_MS = 1500;
/** How often the word lit during the read-back follows the voice. */
const READ_TICK_MS = 60;
/** Under reduced motion the stamp rests on the sheet this long after its fade, before the page moves on. */
const STILL_STAMP_MS = 650;
const ms = (scene: "plane" | "drift", phase: string) => TIMELINES[scene].find((s) => s.phase === phase)?.ms ?? 0;
/** v1.0.1 (owner, demo bundle 12): the fix box grows with its text (to a cap, then it scrolls), so every word of
 * the correction stays in view. `field-sizing: content` where the engine has it (stage.css); this for the rest. */
const grow = (el: HTMLTextAreaElement | null) => {
  if (!el) return;
  el.style.height = "auto";
  el.style.height = `${el.scrollHeight + 2}px`;
};

/**
 * The pod's read-back (onprem-v1 section 10.6, RB-30) as the last scene of the visit (RB-61): Viva gathers
 * her notes and walks to the printer, the stage camera following her, and the printer prints the
 * patient's own story onto a sheet, sentence by sentence, read aloud through the live speech path.
 * "Düzelt" on a sentence takes the patient's words for the first fact it states (`PUT /answers/{item_id}`);
 * the story is then written again and read back again, and the decision waits for the new one. The
 * decision posts the hash of exactly the story on screen (endpoints unchanged). Text nodes only; never the
 * doctor's note, a code or the red value (the api sends none of them here).
 *
 * Approved without research: the sheet folds into a paper plane and flies to the doctor, then the finish.
 * Approved with research (on in the panel, and the research line ticked at the start): the sheet drifts
 * down onto the table, the camera zooms in, and the patient may read the story aloud there, one sentence
 * a take (16 kHz mono WAV), the research screen standing by (`screen: research`) until they are done or
 * skip (`onRead`). The takes stay in this page's memory (lib/storyTakes) until the research answer: sent
 * with the withdrawal code when they join, dropped when they do not.
 *
 * The word being read is lit (RB-64b, stage/readAlong.ts): on the story screen the word the voice has
 * reached, by the clip's own position (so at the patient's voice speed); at the table the words the
 * reading guide (`words`) has reached while the patient records. Without either the sentence is marked whole.
 *
 * Every scene is skipped by a tap, lands in the same layout as without it, and under reduced motion or on
 * a weak device is a short fade. No new words: only the signed lines of the story, the research and the finish.
 */
export default function StageStory({
  sessionId,
  state,
  act,
  booth,
  consents,
  presentation,
  children,
  onRead,
  words = NO_WORD_TIMINGS,
}: ScreenProps & { presentation: Presentation; children?: ReactNode; onRead?: () => void; words?: WordTimingSource }) {
  const { t, lang } = useI18n();
  const s = t.stage.story;
  const p = t.research.passage;
  const [story, setStory] = useState<StoryView | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [fixing, setFixing] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [size, setSize] = useState({ h: 0, w: 0 });
  // The story is read aloud by the hospital's own voice on the pod: no AI consent needed there (src/i18n/legal.ts).
  const speech = useSpeech(speechAllowed(consents, booth.deployment), lang, false, { sessionId, screen: "story", source: "estimated" });
  const { say, stop, speaking, progress } = speech;
  const readAloud = presentation.research.enabled && consents.includes("research");
  // After the approval, with research: the table and the read-aloud, the research screen waiting.
  const table = readAloud && state.screen === "research";
  const rec = usePcmRecorder();
  useEffect(() => configureSpeechRate(presentation.voice), [presentation.voice]);
  useEffect(() => configureSizes(presentation.stage), [presentation.stage]);
  const reduced = usePrefersReducedMotion();
  const [weak] = useState(lowPower);
  const still = reduced || weak;
  const rtl = lang === "ar";
  const dept = state.booked_department ?? state.department ?? null;
  const today = new Intl.DateTimeFormat(lang === "ar" ? "ar-u-nu-latn" : lang, { dateStyle: "long" }).format(new Date());

  /** The story, waiting while it is written; null when it cannot be read. */
  const fetchStory = useCallback(async (): Promise<StoryView | null> => {
    for (;;) {
      try {
        return await api.story(sessionId);
      } catch (e) {
        if (!(e instanceof ApiError && e.code === "story_not_ready")) return null;
        await new Promise((r) => window.setTimeout(r, RETRY_MS));
      }
    }
  }, [sessionId]);
  const load = useCallback(async () => {
    const v = await fetchStory();
    if (v) setStory(v);
    else setNote(s.failed);
    return v;
  }, [fetchStory, s.failed]);

  const readBack = useCallback(
    (v: StoryView) => {
      stop();
      for (const sentence of v.sentences) say({ id: sentence.n, text: sentence.text, clip: null });
    },
    [say, stop],
  );

  // Read back only on the story screen itself: at the table the patient reads.
  const onStory = useRef(state.screen === "story");
  useEffect(() => {
    let live = true;
    void fetchStory().then((v) => {
      if (!live) return;
      if (!v) return setNote(s.failed);
      setStory(v);
      if (onStory.current) readBack(v);
    });
    return () => {
      live = false;
      stop();
    };
  }, [fetchStory, readBack, stop, s.failed]);

  const sha = story?.story_sha256 ?? null;
  const shaSeen = useRef<string | null>(null);
  useEffect(() => {
    // A corrected story drops the takes of the old one.
    if (sha && shaSeen.current && shaSeen.current !== sha) dropTakes(sessionId);
    if (sha) shaSeen.current = sha;
  }, [sha, sessionId]);

  // ── the scenes ──
  // The printing plays once, when the story screen opens (it waits, warming, for the story).
  const [intro, setIntro] = useState(state.screen === "story");
  // v1.0.1 (owner's reference): the sheet feeds out of a glass pill (`feed`); her walk to a printer (`print`) only
  // with her own rendered printer clips, which no pack ships now.
  const printScene = presentation.mascot.clips_enabled && sceneClip("walk_to_printer") ? "print" : "feed";
  const printing = useScene(intro ? printScene : null, { still, ready: !!story, onDone: () => setIntro(false) });
  const paper = useRef<HTMLDivElement>(null);
  /** Where the sheet was when the patient approved: the plane folds from there, the drift starts there. */
  const from = useRef<DOMRect | null>(null);
  const [plane, setPlane] = useState<DOMRect | null>(null);
  const [planeSkip, setPlaneSkip] = useState(0);
  /** The "sent" line comes once the plane is on its way, not while the sheet is still being signed and folded. */
  const [planeAway, setPlaneAway] = useState(false);
  const [ceiling, setCeiling] = useState(0);
  const planeDone = useRef<(() => void) | null>(null);
  const [drift, setDrift] = useState(false);
  const drifting = useScene(drift ? "drift" : null, { still, onDone: () => setDrift(false) });
  // #449: approved, the stamp lands on the sheet first (then the plane or the drift); it stays on the sheet.
  const [stamped, setStamped] = useState(false);
  const [stampOn, setStampOn] = useState(false);
  const [stampSkip, setStampSkip] = useState(0);
  const stampDone = useRef<(() => void) | null>(null);
  const stamping = useScene(stampOn ? "stamp" : null, { still, onDone: () => stampDone.current?.() });

  const playStamp = () =>
    new Promise<void>((resolve) => {
      let over = false;
      const finish = () => {
        if (over) return;
        over = true;
        stampDone.current = null;
        setStampOn(false);
        resolve();
      };
      stampDone.current = () => (still ? window.setTimeout(finish, STILL_STAMP_MS) : finish());
      // The seal lands on the sheet's head: the sheet is shown from its top.
      paper.current?.scrollTo?.({ top: 0 });
      setStamped(true);
      setStampOn(true);
      // Never held up by a stamp that cannot play.
      window.setTimeout(finish, (still ? FADE_MS + STILL_STAMP_MS : sceneMs("stamp")) + 800);
    });

  const flyPlane = (rect: DOMRect) =>
    new Promise<void>((resolve) => {
      let over = false;
      const finish = () => {
        if (over) return;
        over = true;
        planeDone.current = null;
        resolve();
      };
      planeDone.current = finish;
      setPlaneAway(false);
      // Owner (v1.0.1): the plane never crosses the heading. Room for the heading's longest line count
      // («…iletildi.» comes in as it flies), measured now.
      const head = document.querySelector<HTMLElement>(".stg .sg-line");
      if (head) {
        const r = head.getBoundingClientRect();
        const lh = parseFloat(getComputedStyle(head).lineHeight) || r.height;
        setCeiling(Math.max(r.bottom, r.top + lh * 3));
      } else setCeiling(0);
      setPlane(rect);
      window.setTimeout(() => setPlaneAway(true), ms("plane", "fold"));
      // Never held up by a plane that cannot fly (no Web Animations, a hidden page).
      window.setTimeout(finish, sceneMs("plane") + 600);
    });

  const fix = async () => {
    const sentence = story?.sentences.find((x) => x.n === fixing);
    const item = sentence?.fact_ids[0];
    if (!item || !text.trim() || busy) return;
    setBusy(true);
    setNote(null);
    try {
      await api.correctAnswer(sessionId, item, { value: text.trim(), mode: "typed", client_ts: new Date().toISOString() });
      setFixing(null);
      setText("");
      setStory(null);
      const v = await load();
      if (v) {
        setNote(s.changed);
        readBack(v);
      }
    } catch (e) {
      setNote(e instanceof ApiError && e.status === 422 ? s.unreadable : s.failed);
    } finally {
      setBusy(false);
    }
  };

  const decide = async (decision: "approved" | "not_approved") => {
    if (!story || busy) return;
    stop();
    rec.stop(); // a take not finished is not kept
    printing.skip();
    setBusy(true);
    from.current = paper.current?.getBoundingClientRect() ?? null;
    onStory.current = false;
    const ok = await act(async (a) => {
      const next = await a.storyDecision(sessionId, decision, story.story_sha256);
      // Approved: the stamp first, on the sheet where it is; then the plane or the drift from there.
      if (decision === "approved") {
        await playStamp();
        from.current = paper.current?.getBoundingClientRect() ?? from.current;
      }
      // Sent to the doctor: the plane, unless the table and the read-aloud come next.
      const toTable = readAloud && next.screen === "research";
      // Set with the new state, so the table never shows a frame before the sheet starts to drift.
      if (toTable && !still && from.current) setDrift(true);
      if (decision === "approved" && !toTable && !still && from.current) await flyPlane(from.current);
      return next;
    }).catch(() => false);
    setBusy(false);
    if (!ok) {
      setStamped(false);
      onStory.current = true;
      // The story changed under the patient (`story_changed`): read the new one back.
      const v = await load();
      if (v) readBack(v);
    }
  };

  // ── the read-aloud at the table ──
  const recording = rec.status === "recording";
  const done = story && sha ? heldSentences(sessionId, sha) : [];
  const next = story?.sentences.find((x) => !done.includes(x.n)) ?? null;
  const [heard, setHeard] = useState<{ n: number; events: WordTiming[] }>({ n: 0, events: [] });
  const nextN = next?.n ?? 0;
  const nextText = next?.text;
  useEffect(() => {
    if (!recording || !nextN) return;
    return words.subscribe({ sessionId, n: nextN, storySha256: sha ?? undefined, text: nextText }, (e) => setHeard((h) => (h.n === nextN ? { n: nextN, events: [...h.events, e] } : { n: nextN, events: [e] })));
  }, [recording, nextN, nextText, words, sessionId, sha]);
  // Read back to her: the word the voice has reached, by the clip's position (media time: the voice speed
  // is followed as it plays). No position (the clip not playing yet, no audio): the sentence is marked whole.
  const [said, setSaid] = useState<{ n: number; at: number } | null>(null);
  const spoken = !table && typeof speaking === "number" ? (story?.sentences.find((x) => x.n === speaking) ?? null) : null;
  const clipAt = useRef(progress);
  useEffect(() => {
    clipAt.current = progress;
  });
  useEffect(() => {
    if (!spoken) return;
    const timed = spread(wordsOf(spoken.text), 1000);
    const id = window.setInterval(() => {
      const p = clipAt.current();
      const at = p === null ? -1 : wordAt(timed, p * 1000);
      setSaid((was) => (was?.n === spoken.n && was.at === at ? was : { n: spoken.n, at }));
    }, READ_TICK_MS);
    return () => {
      window.clearInterval(id);
      setSaid(null);
    };
  }, [spoken]);
  // The sentence being read (or read aloud to her) is kept in view inside the sheet.
  const onN = table ? nextN : typeof speaking === "number" ? speaking : 0;
  // Scrolled inside the sheet only (never the page), with room above and below the line; on the first line
  // the sheet shows from its head (title, date, department), as a printed report is read from the top.
  const lastOn = useRef(0);
  useEffect(() => {
    const box = paper.current;
    const behavior: ScrollBehavior = still ? "auto" : "smooth";
    if (!box) return;
    // While it prints, the sheet comes out head first: it is not scrolled until it has settled.
    if (intro) {
      box.scrollTo?.({ top: 0 });
      lastOn.current = 0;
      return;
    }
    if (!onN) {
      // The read-back done: the sheet ends on what follows the story (the patient's questions for the doctor).
      if (lastOn.current && !table && box.querySelector("[data-testid=story-questions]")) box.scrollTo?.({ top: box.scrollHeight, behavior });
      lastOn.current = 0;
      return;
    }
    lastOn.current = onN;
    const li = box.querySelector<HTMLElement>("li[data-on]");
    if (!li) return;
    if (li === box.querySelector(".sg-story > li")) return void box.scrollTo?.({ top: 0, behavior });
    const pad = 16;
    const r = li.getBoundingClientRect();
    const at = r.top - box.getBoundingClientRect().top + box.scrollTop;
    const top = at - pad;
    const bottom = at + r.height + pad - box.clientHeight;
    if (top < box.scrollTop) box.scrollTo?.({ top, behavior });
    else if (bottom > box.scrollTop) box.scrollTo?.({ top: Math.min(top, bottom), behavior });
  }, [onN, still, table, intro]);
  const startTake = () => {
    stop();
    void rec.start();
  };
  const endTake = () => {
    const take = rec.stop();
    if (take && sha && next) holdTake(sessionId, sha, next.n, take.blob);
  };
  const skipTakes = () => {
    rec.stop();
    dropTakes(sessionId);
    onRead?.();
  };

  // ── the stage ──
  // The stamp is "stamp" under reduced motion too: its own fade only, the page itself does not blink.
  const stampPhase = stamping.phase && stamping.phase !== "done" ? "stamp" : null;
  const phase = plane ? "plane" : stampPhase ? stampPhase : table ? (drifting.phase && drifting.phase !== "done" ? drifting.phase : null) : printing.phase && printing.phase !== "done" ? printing.phase : null;
  const scene = plane ? "plane" : stampPhase ? "stamp" : table ? "drift" : printScene;
  const moving = phase !== null;
  const skip = () => {
    if (plane) setPlaneSkip((n) => n + 1);
    else if (stampPhase) {
      setStampSkip((n) => n + 1);
      stamping.skip();
    } else if (table) drifting.skip();
    else printing.skip();
  };
  const skipRef = useRef(skip);
  useEffect(() => {
    skipRef.current = skip;
  });
  useEffect(() => {
    if (!moving) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" || e.key === " " || e.key === "Enter") skipRef.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [moving]);

  // The drift: the sheet leaves where it was and comes down onto the table (measured, so it starts exactly there).
  useLayoutEffect(() => {
    const el = paper.current;
    const was = from.current;
    if (!drift || !el || !was || typeof el.animate !== "function") return;
    const now = el.getBoundingClientRect();
    const dx = was.left + was.width / 2 - (now.left + now.width / 2);
    const dy = was.top + was.height / 2 - (now.top + now.height / 2);
    const k = now.width > 0 ? was.width / now.width : 1;
    const side = rtl ? -1 : 1;
    const wind = [
      { transform: `translate(${dx}px, ${dy}px) scale(${k}) rotate(0deg)`, offset: 0 },
      { transform: `translate(${dx * 0.8 + side * 46}px, ${dy * 0.8 - 70}px) scale(${k * 0.96 + 0.04}) rotate(${side * 7}deg) rotateX(14deg)`, offset: 0.22 },
      { transform: `translate(${dx * 0.5 - side * 38}px, ${dy * 0.5 - 18}px) scale(${(k + 1) / 2}) rotate(${-side * 6}deg) rotateX(-10deg)`, offset: 0.48 },
      { transform: `translate(${dx * 0.22 + side * 20}px, ${dy * 0.2 - 22}px) scale(${k * 0.2 + 0.8}) rotate(${side * 3}deg) rotateX(8deg)`, offset: 0.74 },
      { transform: "translate(0px, -6px) scale(1.01) rotate(0deg)", offset: 0.9 },
      { transform: "none", offset: 1 },
    ];
    const all = [el.animate(wind, { duration: ms("drift", "drift") + ms("drift", "land"), easing: "cubic-bezier(0.37, 0, 0.3, 1)", fill: "backwards" })];
    return () => all.forEach((a) => a.cancel());
    // Once per drift.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [drift]);
  useEffect(() => {
    if (drifting.phase === "done" || drifting.phase === null) paper.current?.getAnimations().forEach((a) => a.finish());
  }, [drifting.phase]);

  // She walks to the printer in her own clip (she looks down at her notes, turns to the printer and back to
  // the patient), then watches it print in a second clip that starts and ends on her front pose; that one
  // plays to its end even after the scene (so she is facing the patient when the idle loop takes over:
  // never a snap from a turned head). Without the clips the drawn motion moves her.
  const clipsOn = presentation.mascot.clips_enabled;
  const walkClip = clipsOn ? sceneClip("walk_to_printer") : null;
  const atClip = clipsOn ? sceneClip("at_printer") : null;
  const [atPrinter, setAtPrinter] = useState<"off" | "on" | "done">("off");
  if (phase === "gather" && atPrinter !== "off") setAtPrinter("off");
  if (atClip && (phase === "print" || phase === "settle") && atPrinter === "off") setAtPrinter("on");
  // Owner decision 178: while her read-back ("Dinle") is heard, her mouth moves with it (the voice-driven
  // mouth over her rest pose, as for her other lines without a lip-sync video); never with Vela's voice.
  const readSentence = typeof speaking === "number" ? story?.sentences.find((x) => x.n === speaking) : undefined;
  const reads = !!readSentence && speech.speakerOf(readSentence.text) !== "vela";
  const base = frame(reads ? { ...initialMascot, want: "speaking", playing: "speaking" } : initialMascot, { clips: clipsOn, penSound: false, penVolume: 0, rate: 1 });
  const sceneFrame = (c: NonNullable<typeof walkClip>): Frame => ({ ...base, state: "idle", clip: "idle", src: c.file, loop: false, from: c.from ?? 0, to: c.to, fit: c.fit, rate: c.rate ?? 1, volume: 0 });
  const viva: Frame = walkClip && (phase === "gather" || phase === "walk") ? sceneFrame(walkClip) : atClip && atPrinter === "on" ? sceneFrame(atClip) : base;
  const vivaEnded = () => setAtPrinter((a) => (a === "on" && phase !== "gather" && phase !== "walk" ? "done" : a));

  const ready = !!story && story.can_decide && fixing === null && state.screen === "story";
  // The printer: the rendered scene's own (walk_to_printer / at_printer clips) when the media pack has them, so the
  // drawn one stands down and nothing overlaps; the drawn printer otherwise; a fade under reduced motion (no phases).
  const printer = !table && !plane && !walkClip && !atClip && (phase === "gather" || phase === "walk" || phase === "print" || phase === "cut" || phase === "settle");
  // Once signed, the read-back instruction is done: the head says the sheet is approved until it flies, then sent.
  const shown = plane && planeAway ? t.stage.done.sent : plane || stamped ? t.summary.sectionApproved : table ? p.title : story ? s.intro : s.preparing;
  const rootRef = useStageLayout("host", [phase ?? "", table ? 1 : 0, fixing ?? "", story ? story.sentences.length : 0, next?.n ?? 0, recording ? 1 : 0, note ?? ""].join("|"));
  return (
    <StageRoot
      rootRef={rootRef}
      stage="call"
      m="story"
      // Every phase has its second key under the tray («Atla», «Vazgeç», «Onaylamadan bitir»): the tray always
      // stands above it, never over it (owner: «Vazgeç» lay over «Kaydet» and took no tap).
      alt
      label={s.title}
      vars={{ "--dh": `${size.h}px`, "--dkw": `${size.w}px`, ...sceneVars(scene) }}
      flags={{ scene: phase ?? undefined, hold: printing.holding && !table ? "" : undefined, feed: printScene === "feed" && !table ? "" : undefined, table: table ? "" : undefined, walkclip: walkClip ? "" : undefined, atclip: atClip && atPrinter === "on" ? "" : undefined }}
    >
      {({ lens }) => (
        <>
          {phase === "walk" ? <div className="sg-room" aria-hidden="true" /> : null}
          {presentation.mascot.enabled ? <Mascot className="sg-viva" frame={viva} preload={[walkClip?.file, atClip?.file].filter((f): f is string => !!f)} onEnded={vivaEnded} /> : null}
          <main className="sg-say" aria-live="polite">
            <div className="sg-say__turn">
              <h1 className="sg-line">{shown}</h1>
              {table ? <p className="sg-pre sg-readhint">{next ? p.body : p.recorded}</p> : null}
              <div className="sg-content">
                {note ? (
                  <p className="sg-note" role={note === s.changed ? undefined : "alert"}>
                    {note}
                  </p>
                ) : null}
                <div className={table ? "sg-desk" : "sg-press"}>
                  <div className="sg-paperwrap">
                    <MaterialLayer kind="bend" />
                    {story ? (
                      <div className="sg-paper" ref={paper} data-testid="story-sheet">
                        {/* #449: the report's head, as on a printed document: its title and the day (signed words only) */}
                        <header className="sg-paper__doc">
                          <div>
                            {/* v1.0.1 (owner's reference): the house's mark heads the sheet, as on a printed slip */}
                            <p className="sg-paper__brand">
                              {/* eslint-disable-next-line @next/next/no-img-element -- the bundled logo, small */}
                              <img src="/stage/logo.png" alt="" />
                              {t.stage.brand}
                            </p>
                            <p className="sg-paper__title">{t.summary.title}</p>
                            <p className="sg-paper__date">{today}</p>
                            {dept ? (
                              <p className="sg-paper__dept" data-testid="story-department">
                                <span>{t.summary.department}</span> {departmentName(dept, lang)}
                              </p>
                            ) : null}
                          </div>
                          {!table && fixing === null && !stamped ? (
                            <div className="sg-paper__head">
                              <button type="button" className="sg-storyfix" disabled={busy} onClick={() => readBack(story)}>
                                {s.listen}
                              </button>
                            </div>
                          ) : null}
                        </header>
                        <h3 className="sg-paper__section">{t.summary.told}</h3>
                        <ol className="sg-story" data-testid="story" data-fixable={(!table && !stamped) || undefined}>
                          {story.sentences.map((x, i) => {
                            const on = table ? next?.n === x.n : speaking === x.n;
                            const lit = table ? (recording && heard.n === x.n ? wordsRead(heard.events, wordsOf(x.text).length) : 0) : said && said.n === x.n && on ? said.at + 1 : 0;
                            return (
                              <li key={`${story.story_sha256}-${x.n}`} data-on={on || undefined} data-read={(table && done.includes(x.n)) || undefined} style={{ "--i": i } as CSSProperties}>
                                {lit > 0 ? (
                                  <span data-testid="story-words">
                                    {wordsOf(x.text).map((w, j) => (
                                      <span key={j} className={j < lit - 1 ? "sg-rw is-read" : j === lit - 1 ? "sg-rw is-now" : "sg-rw"}>
                                        {w}{" "}
                                      </span>
                                    ))}
                                  </span>
                                ) : (
                                  <span>{x.text}</span>
                                )}
                                {!table && !stamped && x.fact_ids.length > 0 && fixing === null ? (
                                  <button type="button" className="sg-storyfix sg-storyfix--line" onClick={() => (stop(), setFixing(x.n), setText(""))}>
                                    <Ico name="pen" />
                                    {s.fix}
                                  </button>
                                ) : null}
                                {fixing === x.n ? (
                                  <label className="sg-fix">
                                    <span>{s.fixTitle}</span>
                                    <textarea ref={grow} value={text} rows={2} maxLength={500} autoFocus onChange={(e) => (setText(e.target.value), grow(e.target))} />
                                  </label>
                                ) : null}
                              </li>
                            );
                          })}
                        </ol>
                        {story.patient_questions.length > 0 ? (
                          <section className="sg-paper__asks" data-testid="story-questions">
                            <h3 className="sg-paper__section">{state.informant === "proxy" ? t.summary.yourQuestionsProxy : t.summary.yourQuestions}</h3>
                            <ul>
                              {story.patient_questions.map((q, i) => (
                                <li key={i}>{q}</li>
                              ))}
                            </ul>
                          </section>
                        ) : null}
                      </div>
                    ) : null}
                    {stamped ? <ApprovedStamp word={t.summary.sectionApproved} play={stampOn} still={still} skip={stampSkip} ms={still ? FADE_MS : sceneMs("stamp")} sheetRef={paper} /> : null}
                  </div>
                  {printer ? <Printer wait={s.preparing} done={t.chatx.orb.idle} /> : null}
                </div>
                {table ? (
                  <p className="sg-readaloud__status" aria-live="polite" data-testid="read-aloud">
                    {recording ? p.recording : rec.status === "denied" || rec.status === "error" ? p.micDenied : ""}
                  </p>
                ) : null}
              </div>
            </div>
          </main>
          <Glass fit lens={lens} variant="tray" className="sg-dock" data-d="cta" onSize={setSize}>
            {table ? (
              next ? (
                recording ? (
                  <Key kind="pri" onClick={endTake}>
                    {p.stop}
                  </Key>
                ) : (
                  <Key kind="pri" onClick={startTake}>
                    {p.start}
                  </Key>
                )
              ) : (
                <Key kind="pri" onClick={() => onRead?.()}>
                  {t.common.continue}
                </Key>
              )
            ) : fixing !== null ? (
              <Key kind="pri" disabled={busy || !text.trim()} onClick={() => void fix()}>
                {s.save}
              </Key>
            ) : (
              <Key kind="pri" disabled={!ready || busy} onClick={() => void decide("approved")}>
                {s.approve}
              </Key>
            )}
          </Glass>
          {table ? (
            <button type="button" className="sg-alt" onClick={skipTakes}>
              {p.skip}
            </button>
          ) : fixing !== null ? (
            <button type="button" className="sg-alt" data-testid="story-fix-cancel" disabled={busy} onClick={() => (setFixing(null), setText(""))}>
              {s.cancel}
            </button>
          ) : (
            <button type="button" className="sg-alt" disabled={!ready || busy} onClick={() => void decide("not_approved")}>
              {s.notApprove}
            </button>
          )}
          {plane ? <PaperPlane from={plane} ceiling={ceiling} rtl={rtl} skip={planeSkip} foldMs={ms("plane", "fold")} holdMs={ms("plane", "hold")} flyMs={ms("plane", "fly")} onDone={() => planeDone.current?.()} /> : null}
          {/* A tap anywhere ends the scene at once; the content is already in place under it. */}
          {moving ? <div className="sg-skip" aria-hidden="true" data-testid="scene-skip" onPointerDown={skip} /> : null}
          {children}
        </>
      )}
    </StageRoot>
  );
}
