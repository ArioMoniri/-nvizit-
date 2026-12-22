"use client";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useI18n } from "@/i18n/context";
import { api, ApiError } from "@/lib/api";
import type { ScreenProps } from "@/booth/types";
import type { Presentation } from "@/lib/presentation";
import type { StoryView } from "@/lib/schemas";
import { useSpeech } from "@/chat/useSpeech";
import { configureSizes } from "@/lib/textSize";
import { configureSpeechRate } from "@/lib/speechRate";
import { dropTakes, heldSentences, holdTake } from "@/lib/storyTakes";
import { usePcmRecorder } from "@/hooks/usePcmRecorder";
import { Key } from "./Dock";
import { Glass } from "./Glass";
import { Mascot } from "./Mascot";
import { StageRoot } from "./StageRoot";
import { frame, initialMascot } from "./mascot";

/** While the story is being written (`409 story_not_ready`), ask again after this long. */
const RETRY_MS = 1500;

/**
 * The pod's read-back (onprem-v1 section 10.6, RB-30): the patient's own story, sentence by sentence, read
 * aloud through the live speech path. "Düzelt" on a sentence takes the patient's words for the first fact it
 * states (`PUT /answers/{item_id}`); the story is then written again and read back again, and the decision
 * waits for the new one. The decision posts the hash of exactly the story on screen. Text nodes only; never
 * the doctor's note, a code or the red value (the api sends none of them here).
 *
 * Research read-aloud (RB-37): only while research is on in the panel and the patient ticked the research
 * line at the start, the patient may read their story aloud, one sentence a take (16 kHz mono WAV). The
 * takes stay in this page's memory (lib/storyTakes) until the research answer: sent with the withdrawal
 * code when they join, dropped when they do not, dropped too when the story changes.
 */
export default function StageStory({ sessionId, state, act, consents, presentation, children }: ScreenProps & { presentation: Presentation; children?: ReactNode }) {
  const { t, lang } = useI18n();
  const s = t.stage.story;
  const [story, setStory] = useState<StoryView | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [fixing, setFixing] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [size, setSize] = useState({ h: 0, w: 0 });
  const speech = useSpeech(consents.includes("ai_processing_cross_border"), lang, false);
  const { say, stop, speaking } = speech;
  const readAloud = presentation.research.enabled && consents.includes("research");
  const rec = usePcmRecorder();
  useEffect(() => configureSpeechRate(presentation.voice), [presentation.voice]);
  useEffect(() => configureSizes(presentation.stage), [presentation.stage]);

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

  useEffect(() => {
    let live = true;
    void fetchStory().then((v) => {
      if (!live) return;
      if (!v) return setNote(s.failed);
      setStory(v);
      readBack(v);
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
    setBusy(true);
    const ok = await act((a) => a.storyDecision(sessionId, decision, story.story_sha256)).catch(() => false);
    setBusy(false);
    if (!ok) {
      // The story changed under the patient (`story_changed`): read the new one back.
      const v = await load();
      if (v) readBack(v);
    }
  };

  const p = t.research.passage;
  const recording = rec.status === "recording";
  const [skipped, setSkipped] = useState(false);
  const done = story && sha ? heldSentences(sessionId, sha) : [];
  const next = story?.sentences.find((x) => !done.includes(x.n)) ?? null;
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
    setSkipped(true);
  };

  const ready = !!story && story.can_decide && fixing === null && state.screen === "story";
  return (
    <StageRoot stage="call" m="story" alt={fixing === null} label={s.title} vars={{ "--dh": `${size.h}px`, "--dkw": `${size.w}px` }}>
      {({ lens }) => (
        <>
          {presentation.mascot.enabled ? <Mascot className="sg-viva" frame={frame(initialMascot, { clips: presentation.mascot.clips_enabled, penSound: false, penVolume: 0, rate: 1 })} /> : null}
          <main className="sg-say" aria-live="polite">
            <div className="sg-say__turn">
              <h1 className="sg-line">{story ? s.intro : s.preparing}</h1>
              <div className="sg-content">
                {note ? (
                  <p className="sg-note" role={note === s.changed ? undefined : "alert"}>
                    {note}
                  </p>
                ) : null}
                {story ? (
                  <ol className="sg-story" data-testid="story">
                    {story.sentences.map((x) => (
                      <li key={`${story.story_sha256}-${x.n}`} data-on={speaking === x.n || (recording && next?.n === x.n) || undefined}>
                        <span>{x.text}</span>
                        {x.fact_ids.length > 0 && fixing === null ? (
                          <button type="button" className="sg-storyfix" onClick={() => (stop(), setFixing(x.n), setText(""))}>
                            {s.fix}
                          </button>
                        ) : null}
                        {fixing === x.n ? (
                          <label className="sg-fix">
                            <span>{s.fixTitle}</span>
                            <textarea value={text} rows={2} maxLength={500} autoFocus onChange={(e) => setText(e.target.value)} />
                          </label>
                        ) : null}
                      </li>
                    ))}
                  </ol>
                ) : null}
                {readAloud && story && fixing === null && !skipped ? (
                  <section className="sg-readaloud" aria-label={p.title} data-testid="read-aloud">
                    <h2>{p.title}</h2>
                    <p>{next ? p.body : p.recorded}</p>
                    <p className="sg-readaloud__status" aria-live="polite">
                      {recording ? p.recording : rec.status === "denied" || rec.status === "error" ? p.micDenied : ""}
                    </p>
                    <div className="sg-readaloud__keys">
                      {next ? (
                        recording ? (
                          <button type="button" className="sg-storyfix" onClick={endTake}>
                            {p.stop}
                          </button>
                        ) : (
                          <button type="button" className="sg-storyfix" disabled={busy} onClick={startTake}>
                            {p.start}
                          </button>
                        )
                      ) : null}
                      <button type="button" className="sg-storyfix" onClick={skipTakes}>
                        {p.skip}
                      </button>
                    </div>
                  </section>
                ) : null}
              </div>
            </div>
          </main>
          <Glass fit lens={lens} variant="tray" className="sg-dock" data-d="cta" onSize={setSize}>
            {fixing !== null ? (
              <>
                <Key kind="quiet" disabled={busy} onClick={() => setFixing(null)}>
                  {s.cancel}
                </Key>
                <Key kind="pri" disabled={busy || !text.trim()} onClick={() => void fix()}>
                  {s.save}
                </Key>
              </>
            ) : (
              <>
                <Key kind="quiet" disabled={!story} onClick={() => story && readBack(story)}>
                  {s.listen}
                </Key>
                <Key kind="pri" disabled={!ready || busy} onClick={() => void decide("approved")}>
                  {s.approve}
                </Key>
              </>
            )}
          </Glass>
          {fixing === null ? (
            <button type="button" className="sg-alt" disabled={!ready || busy} onClick={() => void decide("not_approved")}>
              {s.notApprove}
            </button>
          ) : null}
          {children}
        </>
      )}
    </StageRoot>
  );
}
