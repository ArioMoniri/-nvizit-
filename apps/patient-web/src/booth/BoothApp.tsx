"use client";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState, type ComponentType } from "react";
import { Button, InlineError, Skeleton } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { AUTONYMS, DICTS, dictFor, dirOf, toLang, type Lang } from "@/i18n";
import { I18nProvider, useI18n } from "@/i18n/context";
import { api, ApiError, type Api } from "@/lib/api";
import { CONSENT_SCOPES, type BoothContext, type ConsentScope, type LanguageInfo, type Mode, type Screen, type SessionState } from "@/lib/schemas";
import { TURKISH_ONLY, usableLanguages } from "@/lib/languages";
import type { Verified } from "@/stage/StageOnboarding";
import { readConsents } from "@/lib/consents";
import { consentHashes } from "@/lib/consentText";
import { introSeen } from "@/lib/intro";
import { ENDED_PARAM } from "@/lib/ended";
import { lockHistory, resetBooth } from "@/lib/reset";
import { setTraceScreen } from "@/lib/trace";
import { LanguageSelect, Shell } from "@/components/Shell";
import { Dialog } from "@/components/Dialog";
import { Milestone } from "@/components/Milestone";
import { OrbWipe } from "@/brand/OrbWipe";
import { createPresenceStore } from "@/components/presence";
import { milestoneFor, type Milestone as MilestoneKind } from "@/lib/journey";
import { CHAT_SCREENS } from "@/chat/model";
import { AnswererChoice } from "@/child/AnswererChoice";
import { SectionCelebrate } from "@/child/Celebrate";
import { childModeOf, lowPower, mayCelebrate } from "@/child/childMode";
import { usePhrases } from "@/chat/usePhrases";
import { usePresentation } from "@/hooks/usePresentation";
import { DEFAULT_TERMS_VERSION } from "@/lib/localize";
import { PATIENT_IDLE_MS, STAFF_IDLE_MS, IDLE_WARN_MS, useIdle, useKioskHardening, type Idle } from "@/hooks/useKiosk";
import { BootSplash } from "./Boot";
import { errorText, notRetryable } from "./errors";
import type { ScreenProps } from "./types";
import type { Presentation } from "@/lib/presentation";
import { getSpeechRate } from "@/lib/speechRate";
import { readingGuide } from "@/stage/readAlong";
import { installVoiceUnlock } from "@/lib/voiceUnlock";

/** Chunk-loading placeholder, announced in the language of the screen it stands in for. */
function Loading() {
  const { t } = useI18n();
  return <Skeleton variant="card" label={t.common.loading} />;
}
const loading = () => <Loading />;
// The stage's chunks wait on the boot splash (its page colour), never on the chat view's loading card.
const stageLoading = () => <BootSplash />;

// Route-level code splitting: each screen is its own chunk, loaded when the server asks for it.
// The conversation (department → questions) is one page, kept mounted across those screens.
const SignInScreen = dynamic(() => import("@/screens/SignInScreen"), { loading });
const IdentityScreen = dynamic(() => import("@/screens/IdentityScreen"), { loading });
const ChatScreen = dynamic(() => import("@/chat/ChatScreen"), { loading });
const IntroScreen = dynamic(() => import("@/screens/IntroScreen"), { loading });
// The stage view (`ui.mode: stage`, on-prem): the same session, shown as a call with the host.
const StageScreen = dynamic(() => import("@/stage/StageScreen"), { loading: stageLoading });
const StageDone = dynamic(() => import("@/stage/StageDone"), { loading: stageLoading });
const StageStory = dynamic(() => import("@/stage/StageStory"), { loading: stageLoading });
const StageOnboarding = dynamic(() => import("@/stage/StageOnboarding").then((m) => m.StageOnboarding), { loading: stageLoading });
/** RB-64b: the reading guide at the table, timed by the api at the patient's voice speed. */
const READING_GUIDE = readingGuide({ align: (id, b) => api.storyAlign(id, b), rate: getSpeechRate });
const ResearchScreen = dynamic(() => import("@/screens/ResearchScreen"), { loading });
const SCREENS: Record<Exclude<Screen, "department" | "narrative" | "confirm" | "question" | "red_core" | "story">, ComponentType<ScreenProps>> = {
  consent: dynamic(() => import("@/screens/ConsentScreen"), { loading }),
  red: dynamic(() => import("@/screens/RedScreen"), { loading }),
  summary: dynamic(() => import("@/screens/SummaryScreen"), { loading }),
  readback: dynamic(() => import("@/screens/ReadbackScreen"), { loading }),
  research: ResearchScreen,
  done: dynamic(() => import("@/screens/DoneScreen"), { loading }),
};

/** Mic level (0..1) above which the patient is taken to be speaking, for the idle timer. */
const SPEECH_LEVEL = 0.08;

const SIGNIN_NOTICES: Record<string, string> = {
  failed: tr.signin.failed,
  unavailable: tr.signin.unavailable,
  expired: tr.signin.expired,
};

/**
 * Whether the booth's fonts have loaded (capped at 1.5 s). The stage waits on the splash for them: drawn first in
 * the fallback face, its keys and words changed width when the font arrived and the tray's fit moved (a layout
 * shift after first paint, owner decision 190).
 */
function useFontsReady(lang: Lang = "tr"): boolean {
  // The stage's face (stage.css): one variable file for every weight; in Arabic also the Arabic faces
  // (arabic.css, the Arabic block only: loaded with an Arabic sample). `document.fonts.status` reads "loaded"
  // before any text has asked for a face, so each is loaded by name.
  const faces: [string, string][] = [['16px "Inter Stage"', "a"], ...(lang === "ar" ? (["400", "600", "700"].map((w) => [`${w} 16px "Onvizit Arabic"`, "\u0639"]) as [string, string][]) : [])];
  const key = faces.map((f) => f[0]).join(",");
  const loadedNow = () => typeof document === "undefined" || !document.fonts?.load || faces.every(([f, t]) => document.fonts.check(f, t));
  const [readyFor, setReadyFor] = useState<string | null>(() => (loadedNow() ? key : null));
  const ready = readyFor === key || typeof document === "undefined" || !document.fonts?.load;
  useEffect(() => {
    if (ready) return;
    let live = true;
    const done = () => live && setReadyFor(key);
    const late = window.setTimeout(done, 1500);
    Promise.all(faces.map(([f, t]) => document.fonts.load(f, t))).then(done, done);
    return () => {
      live = false;
      window.clearTimeout(late);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` names the faces
  }, [ready, key]);
  return ready;
}

/** Top-level booth controller: who is at the screen (BFF context) → P1, P2 or the server-driven session. */
export function BoothApp() {
  useKioskHardening();
  const [booth, setBooth] = useState<BoothContext | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The stage view is the pod's booth (`GET /booth/presentation` answers there only): no staff sign-in and
  // no BFF; the patient starts the session from the T.C. number (onprem-v1 sections 5.3 and 5.4).
  const presentation = usePresentation();
  const pod = presentation?.ui.mode === "stage";
  const fonts = useFontsReady();
  const [podSession, setPodSession] = useState<string | null>(null);
  const [podNotice, setPodNotice] = useState<LanguageNotice | null>(null);
  // The languages the pod offers, asked beside the settings: the T.C. page is drawn once with its language row
  // (#314), never without it first (the row arriving later moved the keypad: a layout shift, decision 190).
  // No answer within 3 s, or an error: Turkish only, as before.
  const [podLanguages, setPodLanguages] = useState<LanguageInfo[] | null>(null);
  useEffect(() => {
    let live = true;
    const done = (l: LanguageInfo[]) => live && setPodLanguages((p) => p ?? l);
    const late = window.setTimeout(() => done(TURKISH_ONLY), 3000);
    api.languages().then(
      (list) => done(usableLanguages(list)),
      () => done(TURKISH_ONLY),
    );
    return () => {
      live = false;
      window.clearTimeout(late);
    };
  }, []);
  const [notice] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    const p = new URLSearchParams(window.location.search).get("signin");
    return p ? (SIGNIN_NOTICES[p] ?? null) : null;
  });

  const loadContext = useCallback(async () => {
    try {
      setBooth(await api.context());
      setError(null);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  useEffect(() => {
    const ended = new URLSearchParams(window.location.search).has(ENDED_PARAM);
    if (window.location.search) window.history.replaceState(null, "", "/");
    // RED acknowledged: the server ended the session; the booth drops the rest and starts over (RB-66).
    if (ended) void resetBooth({ ended: true });
    else api.context().then(setBooth, (e: unknown) => setError(errorText(e)));
  }, []);
  // RB-66: Back, Forward, a swipe or a back/forward-cache restore never reach an earlier screen.
  useEffect(() => lockHistory(), []);
  // #425: the first touch of the page (the T.C. keypad) unlocks the voice for the whole visit.
  useEffect(() => installVoiceUnlock(), []);

  // Staff signed in but no patient yet: lock back to staff sign-in after about 2 min idle.
  const idle = useIdle(!!booth && !booth.session_id && !!booth.staff, () => void resetBooth(), STAFF_IDLE_MS, IDLE_WARN_MS);

  // A session under way loads its state at once, beside the settings; it waits on the splash for both. A server
  // that answered the presentation is the pod: its profile picks the legal texts, whatever a context says.
  if (booth?.session_id) return <SessionRunner booth={presentation?.deployment ? { ...booth, deployment: presentation.deployment } : booth} sessionId={booth.session_id} presentation={presentation ?? null} />;
  // Boot gate: nothing of either view until the settings say which one runs. Drawn with the defaults first,
  // the pod showed the chat frame for a moment before its stage (the flash of the old screen).
  if (!presentation) return <BootSplash />;
  if (pod && podSession) return <SessionRunner booth={podContext(presentation, podSession)} sessionId={podSession} notice={podNotice} presentation={presentation} />;
  // The pod has no BFF: its context call ends in an error, and the stage starts from the T.C. number.
  if (pod && !booth && !error) return <BootSplash />;
  if (pod && (podLanguages === null || !fonts)) return <BootSplash />;
  if (pod) {
    return (
      <PodStart
        presentation={presentation}
        initialLanguages={podLanguages ?? TURKISH_ONLY}
        onStarted={(id, notice) => {
          setPodNotice(notice);
          setPodSession(id);
        }}
      />
    );
  }
  if (error) {
    return (
      <I18nProvider lang="tr">
      <Shell>
        <div className="pw-panel">
          <InlineError title={error} onRetry={() => void loadContext()} retryLabel={tr.common.retry} />
        </div>
      </Shell>
      </I18nProvider>
    );
  }
  // Staff screens (P1, P2) are Turkish whatever the patient's language.
  return (
    <I18nProvider lang="tr">
      {!booth ? (
        <Shell>
          <div className="pw-panel">
            <Skeleton variant="card" label={tr.common.loading} />
          </div>
        </Shell>
      ) : !booth.staff ? (
        <SignInScreen notice={notice} />
      ) : (
        <>
          <IdentityScreen booth={booth} onStarted={(id) => setBooth({ ...booth, staff: null, session_id: id })} />
          <IdleWarning idle={idle} who="staff" />
        </>
      )}
    </I18nProvider>
  );
}

/**
 * The booth context of a pod session: what the BFF says in the cloud product, from the presentation here.
 * The presentation endpoint is mounted only in the on-prem profile, so an answer without `deployment` (an
 * older api) is the pod too: its legal texts never fall back to the cloud's (usePresentation fills it in).
 */
export function podContext(presentation: Presentation, sessionId: string): BoothContext {
  return {
    staff: null,
    session_id: sessionId,
    features: { research_enabled: presentation.research.enabled, lean_confirm: presentation.readback.lean_confirm },
    terms_version: DEFAULT_TERMS_VERSION,
    departments: [],
    deployment: presentation.deployment ?? "onprem",
  };
}

/**
 * Site N6: the patient line that says the chosen language is not available here and the visit goes on in
 * Turkish (`stage.onboarding.languageFallback`). Signed in tr/en/ar/ru by owner decision 162 (2026-12-23; en/ar/ru
 * on the AI-draft basis of decision 144, Arabic in the formal plural). With the switch off the booth falls back
 * to Turkish without saying so.
 */
export const LANGUAGE_FALLBACK_LINE_SIGNED = true;

/** The fallback line, in the language the patient chose. */
export type LanguageNotice = { text: string; lang: Lang };

/** The fallback line for a patient who asked for `asked`: only once signed, never for Turkish itself. */
export function languageNotice(asked: Lang, signed: boolean = LANGUAGE_FALLBACK_LINE_SIGNED): LanguageNotice | null {
  return signed && asked !== "tr" ? { text: DICTS[asked].stage.onboarding.languageFallback, lang: asked } : null;
}

/** The pod's first screens; the session starts once the patient confirms the appointment, in the language chosen
 *  there (only the languages installed and offered on this server are listed). A language the server does not
 *  offer starts the session in Turkish (site N6). */
function PodStart({ presentation, initialLanguages, onStarted }: { presentation: Presentation; initialLanguages: LanguageInfo[]; onStarted: (sessionId: string, notice: LanguageNotice | null) => void }) {
  const languages = initialLanguages;
  const [lang, setLang] = useState<Lang>("tr");
  const notice = (asked: Lang): LanguageNotice | null => languageNotice(asked);
  const start = async (v: Verified, restart: boolean) => {
    const body = { lookup_id: v.lookupId, choice_id: v.appointment.choice_id, mode: "voice" as const, ...(restart ? { on_existing: "restart" as const } : {}) };
    // The texts the consent screen shows now, in the session's language: a session given back after a
    // reset asks its consent again when the texts it was given to changed since.
    const shown = (l: Lang) => consentHashes(["health_data_processing", "ai_processing_cross_border", "voice_recording"], "onprem", dictFor(l));
    try {
      const r = await api.startFromLookup({ ...body, language: lang, consent_sha256: await shown(lang) });
      onStarted(r.session_id, r.language_fallback ? notice(lang) : null);
    } catch (e) {
      // An api that still refuses the language after the lookup: the same visit, in Turkish.
      if (!(e instanceof ApiError) || e.code !== "language_unavailable" || lang === "tr") throw e;
      const r = await api.startFromLookup({ ...body, language: "tr", consent_sha256: await shown("tr") });
      onStarted(r.session_id, notice(lang));
    }
  };
  return (
    <I18nProvider lang={lang}>
      <StageOnboarding presentation={presentation} languages={languages} lang={lang} onLanguage={(c) => setLang(toLang(c))} onVerified={start} />
    </I18nProvider>
  );
}

/**
 * "Are you still here?" — not dismissable by a stray tap, the backdrop or Escape: the next person at
 * the booth must not continue someone else's session. Only "Devam ediyorum" keeps it; "Ben değilim /
 * yeni hasta" ends it exactly like the timeout does.
 */
export function IdleWarning({ idle, who = "patient" }: { idle: Idle; who?: "patient" | "staff" }) {
  const { t } = useI18n();
  const left = idle.secondsLeft ?? 0;
  const staff = who === "staff";
  const open = idle.secondsLeft != null;
  // Kit 3f.2 (C-SIM finding 6, #271 8023214132): the modal opens with focus on "Devam ediyorum", never on
  // "Ben değilim / yeni hasta", so one Enter or Space keeps the visit instead of wiping it. The Dialog's own
  // effect (showModal, which focuses the first button) runs before this one.
  const stayRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (open) stayRef.current?.focus();
  }, [open]);
  return (
    <Dialog open={open} title={staff ? tr.staff.idleTitle : t.idle.title} onClose={() => undefined} dismissible={false} role="alertdialog">
      <p className="pw-lead">{staff ? tr.staff.idleBody(left) : t.idle.body(left)}</p>
      <div className="pw-actions">
        <Button variant={staff ? "ghost" : "secondary"} size="booth" onClick={() => void resetBooth()}>
          {staff ? tr.staff.idleLock : t.idle.notMe}
        </Button>
        <Button ref={stayRef} variant="primary" size="booth" onClick={idle.stay}>
          {staff ? tr.staff.idleStay : t.idle.stay}
        </Button>
      </div>
    </Dialog>
  );
}

/**
 * Renders whatever `SessionState.screen` says. Every answer is a POST; the server decides what comes next.
 * `presentation`: the settings the boot read (`null` while it is still reading them); read here when absent.
 */
export function SessionRunner({ booth, sessionId, notice = null, presentation }: { booth: BoothContext; sessionId: string; notice?: LanguageNotice | null; presentation?: Presentation | null }) {
  const [lang, setLang] = useState<Lang>("tr");
  const [shown, setShown] = useState(notice);
  useEffect(() => {
    if (!shown) return;
    const t = window.setTimeout(() => setShown(null), NOTICE_MS);
    return () => window.clearTimeout(t);
  }, [shown]);
  return (
    <I18nProvider lang={lang}>
      {shown ? (
        // Site N6: said in the language the patient chose, while the visit goes on in Turkish.
        <p className="pw-lang-notice glass-pill" role="status" lang={shown.lang} dir={dirOf(shown.lang)} onClick={() => setShown(null)}>
          {shown.text}
        </p>
      ) : null}
      <SessionView booth={booth} sessionId={sessionId} onLanguage={setLang} known={presentation} />
    </I18nProvider>
  );
}

/** How long the language notice stays on screen. */
const NOTICE_MS = 8000;

/** The session in its own language: `onLanguage` lifts `SessionState.language` to the provider above. */
function SessionView({ booth, sessionId, onLanguage, known }: { booth: BoothContext; sessionId: string; onLanguage: (l: Lang) => void; known?: Presentation | null }) {
  const { t, lang } = useI18n();
  const fonts = useFontsReady(lang);
  const [state, setState] = useState<SessionState | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actError, setActError] = useState<string | null>(null);
  // An unexpected server error the api marks not retryable (sim review r11, M1): no "Tekrar dene".
  const [actFinal, setActFinal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [granted, setGranted] = useState<ConsentScope[]>(() => (typeof window === "undefined" ? [] : (readConsents() ?? [])));
  const [retry, setRetry] = useState<(() => Promise<boolean>) | null>(null);
  const [presence] = useState(createPresenceStore);
  // Client-only "how it works" step before consent, once per session (no server screen).
  const [introDone, setIntroDone] = useState(() => typeof window !== "undefined" && introSeen(sessionId));
  // RB-61: with research, the story is read aloud at the table after the approval, the research screen waiting.
  const [tableDone, setTableDone] = useState(false);
  // Section milestones: celebrated once on the forward step that completes a section.
  const [moment, setMoment] = useState<{ screen: Screen | null; kind: MilestoneKind | null; id: number }>({ screen: null, kind: null, id: 0 });
  if (state && state.screen !== moment.screen) {
    const kind = milestoneFor(moment.screen, state.screen);
    setMoment({ screen: state.screen, kind, id: kind ? moment.id + 1 : moment.id });
  }

  const tRef = useRef(t);
  useEffect(() => {
    tRef.current = t;
  });
  const handleError = useCallback((e: unknown) => {
    if (e instanceof ApiError && e.status === 401) {
      void resetBooth();
      return;
    }
    setActFinal(notRetryable(e));
    setActError(errorText(e, tRef.current));
  }, []);

  const refresh = useCallback(async () => {
    try {
      setState(await api.state(sessionId));
      setGranted(readConsents() ?? []);
      setLoadError(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) void resetBooth();
      else setLoadError(errorText(e, tRef.current));
    }
  }, [sessionId]);

  useEffect(() => {
    api.state(sessionId).then(setState, (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) void resetBooth();
      else setLoadError(errorText(e, tRef.current));
    });
  }, [sessionId]);

  const act = useCallback(
    async (call: (a: Api) => Promise<SessionState>): Promise<boolean> => {
      const run = async () => {
        setBusy(true);
        setActError(null);
        try {
          // RED replaces the conversation at once: no delay of any kind on the way there.
          setState(await call(api));
          setGranted(readConsents() ?? []);
          setRetry(null);
          return true;
        } catch (e) {
          setRetry(() => run);
          handleError(e);
          return false;
        } finally {
          setBusy(false);
        }
      };
      return run();
    },
    [handleError],
  );

  // The server's consent list wins over sessionStorage, which a cookie resume in a new tab lacks.
  const consents = useMemo<ConsentScope[]>(() => {
    const server = (state?.consents ?? []).filter((c): c is ConsentScope => (CONSENT_SCOPES as readonly string[]).includes(c));
    if (server.length === 0) return granted;
    return [...new Set<ConsentScope>([...server, ...granted.filter((c) => c === "research")])];
  }, [state, granted]);
  const voiceAllowed = consents.includes("voice_recording");
  const mode: Mode = voiceAllowed ? (state?.mode ?? "typed") : "typed";

  // Without voice consent the session must run typed; tell the server once if it thinks otherwise.
  const modeSynced = useRef(false);
  useEffect(() => {
    if (!state || voiceAllowed || state.screen === "consent" || state.mode === "typed" || modeSynced.current) return;
    modeSynced.current = true;
    void api.mode(sessionId, "typed").then(setState, () => undefined);
  }, [state, voiceAllowed, sessionId]);

  const screen = state?.screen;
  useEffect(() => setTraceScreen(screen ?? "start"), [screen]);
  // Which view shows the session (`ui.mode`); the chat view wherever the setting cannot be read.
  const presentation = usePresentation(known);
  // The language is fixed when the session starts (no change-language endpoint).
  const sessionLang = state ? toLang(state.language) : null;
  const phrases = usePhrases(sessionLang);
  useEffect(() => {
    if (sessionLang) onLanguage(sessionLang);
  }, [sessionLang, onLanguage]);
  // RED stays until staff acknowledges; it never times out on its own. Done has its own countdown.
  // Speaking, listening or waiting for the server counts as activity, not as idle.
  const busyRef = useRef(busy);
  useEffect(() => {
    busyRef.current = busy;
  });
  const isActive = useCallback(() => {
    const p = presence.get();
    // An open microphone alone is not activity (voice mode listens continuously); speech is.
    return busyRef.current || p.state === "speaking" || p.state === "thinking" || (p.state === "listening" && p.level > SPEECH_LEVEL);
  }, [presence]);
  // A RED session (the core questions included) never resets on idle: staff are on the way.
  // The pod's timers are settings (RB-67, `booth.idle_s`, `booth.idle_warn_s`); the cloud keeps the fixed ones.
  const idleMs = presentation ? presentation.booth.idle_s * 1000 : PATIENT_IDLE_MS;
  const warnMs = presentation ? Math.min(presentation.booth.idle_warn_s * 1000, idleMs - 1000) : IDLE_WARN_MS;
  const idle = useIdle(!!state && screen !== "red" && screen !== "red_core" && screen !== "done", () => void resetBooth(), idleMs, warnMs, isActive);

  if (loadError && !state) {
    return (
      <Shell>
        <div className="pw-panel">
          <InlineError title={loadError} onRetry={() => void refresh()} retryLabel={t.common.retry} />
        </div>
      </Shell>
    );
  }
  // The stage loads on its own page colour; the chat view keeps its frame with a loading card.
  if (!presentation || ((!state || !screen || !fonts) && presentation.ui.mode === "stage")) return <BootSplash />;
  if (!state || !screen) {
    return (
      <Shell>
        <div className="pw-panel">
          <Skeleton variant="card" label={t.common.loading} />
        </div>
      </Shell>
    );
  }

  const props: ScreenProps = { sessionId, state, booth, act, refresh, busy, mode, voiceAllowed, consents, phrases, presence };
  // One message, one live region (InlineError is the role="alert").
  const errorNotice = actError ? <InlineError title={actError} onRetry={retry && !actFinal ? () => void retry() : undefined} retryLabel={t.common.retry} /> : null;
  const overlays = (
    <>
      {errorNotice ? <div className="pw-toast">{errorNotice}</div> : null}
      <IdleWarning idle={idle} />
    </>
  );

  // RB-47: in a paediatric visit the first step is who answers (the server says when: `answerer.required`).
  if (state.answerer?.required) {
    return (
      <Shell textToggle>
        <div className="pw-screen" data-screen="answerer">
          <AnswererChoice options={state.answerer.options} busy={busy} onChoose={(who) => void act((a) => a.answerer(sessionId, who, "start"))} />
        </div>
        {overlays}
      </Shell>
    );
  }

  const stage = presentation.ui.mode === "stage";
  // On the stage the error notice stands in her words' lane (owner bug, bundle 4), not fixed over the keys.
  if (stage && CHAT_SCREENS.has(screen))
    return (
      <StageScreen {...props} presentation={presentation} notice={errorNotice}>
        <IdleWarning idle={idle} />
      </StageScreen>
    );
  if (stage && screen === "done") return <StageDone {...props} presentation={presentation} />;
  // The pod's read-back of the patient's own story (onprem-v1 section 10.6); only a pod session reaches it.
  // With research it stays on (the same page, so the sheet drifts onto the table) for the read-aloud, until
  // the patient is done or skips; then the research screen as before.
  const table = stage && screen === "research" && !tableDone && presentation.research.enabled && consents.includes("research");
  if (screen === "story" || table)
    return (
      <StageStory {...props} presentation={presentation} onRead={() => setTableDone(true)} words={READING_GUIDE}>
        {overlays}
      </StageStory>
    );
  // The conversation keeps its own frame (glass header, composer) and stays mounted across its screens.
  if (CHAT_SCREENS.has(screen)) return <ChatScreen {...props}>{overlays}</ChatScreen>;
  const Current = SCREENS[screen as keyof typeof SCREENS];
  if (screen === "red") return <Current {...props} />;

  const right =
    screen === "consent" ? (
      // Shown, not changeable: the language was chosen by staff when the session started.
      <LanguageSelect languages={[{ code: lang, name: AUTONYMS[lang], dir: dirOf(lang) }]} value={lang} label={t.language.label} />
    ) : null;

  // On the stage the host introduces herself when the call opens; the "how it works" steps are the chat view's.
  if (screen === "consent" && !introDone && !stage) {
    return (
      <Shell right={right} textToggle wash="ambient">
        <IntroScreen sessionId={sessionId} onDone={() => setIntroDone(true)} />
        {overlays}
      </Shell>
    );
  }

  return (
    <Shell right={right} textToggle>
      {/* RB-47: a playful child gets the star moment for the finished questions, never once a red-flag fact was told. */}
      {moment.kind === "questions" && childModeOf(state) === "playful" && mayCelebrate(state) ? (
        <div data-low-power={lowPower() ? "" : undefined}>
          <SectionCelebrate id={moment.id} cheer={state.presentation?.cheer_expression ?? null} lowPower={lowPower()} />
        </div>
      ) : (
        <Milestone kind={moment.kind} id={moment.id} />
      )}
      {/* Owner decision 156: the onboarding arrives with the orb wipe (never in the interview or on RED). */}
      {screen === "consent" ? <OrbWipe step={screen} content='.pw-screen[data-screen="consent"]' origin=".pw-panel" onMount /> : null}
      <div className="pw-screen" data-screen={screen} key={screen}>
        {/* The stage view: the owner's research invitation above the signed consent text (unchanged), both answers alike. */}
        {stage && screen === "research" ? <ResearchScreen {...props} invite={t.stage.researchInvite} even /> : <Current {...props} />}
      </div>
      {overlays}
    </Shell>
  );
}
