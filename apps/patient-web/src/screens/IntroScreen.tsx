"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { Button, VoiceOrb, usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { api } from "@/lib/api";
import { daypartAt } from "@/lib/daypart";
import { introSpeech } from "@/lib/staticSpeech";
import { markIntroSeen } from "@/lib/intro";
import { useClip } from "@/hooks/useClip";

const STEPS = 3;

/**
 * Patient intro, before consent: three calm steps on how the talk goes, in the patient's language.
 * Greets by the hospital clock (never by name: shared screen). The sky tint follows the time of day;
 * text colours never change. "Dinle" reads the step aloud through the booth's own TTS, only on tap.
 */
export default function IntroScreen({ sessionId, onDone }: { sessionId: string; onDone: () => void }) {
  const { t, lang } = useI18n();
  const [step, setStep] = useState(0);
  const [daypart] = useState(() => daypartAt(new Date()));
  const clip = useClip();
  const { stop } = clip;
  const [fetching, setFetching] = useState(false);
  // Bumped whenever speech must stop, so a late TTS answer for an old step is never played.
  const speech = useRef(0);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);

  useEffect(() => {
    // Screen readers announce the new step from its headline; the first step keeps the page's focus.
    if (moved.current) titleRef.current?.focus();
  }, [step]);

  const silence = () => {
    speech.current += 1;
    setFetching(false);
    stop();
  };
  const reduced = usePrefersReducedMotion();
  const go = (n: number) => {
    silence();
    moved.current = true;
    // Text leads, glyph follows (motion2 P6); without View Transitions the stage remounts with pw-rise.
    const doc = document as Document & { startViewTransition?: (cb: () => void) => unknown };
    if (reduced || typeof doc.startViewTransition !== "function") return setStep(n);
    doc.startViewTransition(() => flushSync(() => setStep(n)));
  };
  const finish = () => {
    silence();
    markIntroSeen(sessionId);
    onDone();
  };

  const d = t.intro;
  const content = [
    { title: d.s1.title(d.greeting[daypart]), body: d.s1.body },
    { title: d.s2.title, body: d.s2.body },
    { title: d.s3.title, body: d.s3.body },
  ][step]!;
  const last = step === STEPS - 1;
  const speaking = clip.playing || fetching;

  const listen = async () => {
    if (speaking) {
      silence();
      return;
    }
    const id = ++speech.current;
    setFetching(true);
    try {
      const { clip_url } = await api.tts(introSpeech(lang, daypart, step + 1), lang);
      if (id === speech.current) clip.play(clip_url);
    } catch {
      // No sound is fine: the same words are on screen.
    } finally {
      if (id === speech.current) setFetching(false);
    }
  };

  return (
    <div className="pw-intro" data-daypart={daypart}>
      <div className="pw-intro__sky" aria-hidden="true" />
      <div className="pw-screen" data-screen="intro">
        <section className="pw-intro__panel" aria-label={d.label}>
          <div className="pw-intro__stage" key={step} data-step={step + 1}>
            <div className="pw-intro__text">
              <p className="pw-dotlabel">{d.step(step + 1, STEPS)}</p>
              <h1 className="pw-title pw-intro__title" id="intro-title" tabIndex={-1} ref={titleRef}>
                {content.title}
              </h1>
              <p className="pw-lead">{content.body}</p>
              <Button
                variant="ghost"
                size="lg"
                className="pw-intro__listen glass-pill glass-interactive"
                icon={<SpeakerIcon on={speaking} />}
                onClick={() => void listen()}
              >
                {speaking ? d.stopListen : d.listen}
              </Button>
            </div>
            <span className="pw-intro__glyph" aria-hidden="true">
              {GLYPHS[step]}
            </span>
          </div>
          <div className="pw-intro__dots" aria-hidden="true">
            {Array.from({ length: STEPS }, (_, i) => (
              <span key={i} className="pw-intro__dot" data-active={i === step} />
            ))}
          </div>
          <div className="pw-actions pw-actionbar glass-pill">
            {step === 0 ? (
              <Button variant="ghost" size="booth" onClick={finish}>
                {d.skip}
              </Button>
            ) : (
              <Button variant="ghost" size="booth" onClick={() => go(step - 1)}>
                {d.back}
              </Button>
            )}
            <Button variant="primary" size="booth" className="pw-intro__next" onClick={last ? finish : () => go(step + 1)}>
              {last ? d.start : d.next}
            </Button>
          </div>
        </section>
      </div>
    </div>
  );
}

function SpeakerIcon({ on }: { on: boolean }) {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="currentColor" stroke="none" />
      {on ? <path d="M16 9l5 6M21 9l-5 6" /> : <path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12" />}
    </svg>
  );
}

const line = { fill: "none", stroke: "currentColor", strokeWidth: 5, strokeLinecap: "round", strokeLinejoin: "round" } as const;

/** One calm object per step: a breathing orb (we listen), mic and keyboard (talk or type), page and pen (check and sign). */
const GLYPHS: ReactNode[] = [
  <VoiceOrb key="orb" size={240} state="idle" showLabel={false} />,
  <svg key="talk" className="pw-intro__icon" viewBox="0 0 160 160" width="168" height="168">
    <rect x="44" y="14" width="34" height="58" rx="17" {...line} />
    <path d="M32 54a29 29 0 0 0 58 0M61 83v14" {...line} />
    <rect x="62" y="102" width="86" height="44" rx="12" {...line} />
    <path d="M78 117h2M96 117h2M114 117h2M132 117h2M86 132h46" {...line} />
  </svg>,
  <svg key="sign" className="pw-intro__icon" viewBox="0 0 160 160" width="168" height="168">
    <path d="M36 16h60l26 26v100a6 6 0 0 1-6 6H36a6 6 0 0 1-6-6V22a6 6 0 0 1 6-6z" {...line} />
    <path d="M96 16v26h26M48 62h50M48 80h50M48 98h30" {...line} />
    <path d="M48 128c10-12 16-12 18-2s10 4 16-4 12-6 14 2" {...line} />
    <path d="M118 112l26-26 10 10-26 26-14 4z" {...line} />
  </svg>,
];
