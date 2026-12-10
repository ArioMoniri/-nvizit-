"use client";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState, type ComponentType } from "react";
import { Button, InlineError, ModeSwitch, Skeleton, usePrefersReducedMotion } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { AUTONYMS, dirOf, toLang, type Lang } from "@/i18n";
import { I18nProvider, useI18n } from "@/i18n/context";
import { api, ApiError, type Api } from "@/lib/api";
import { CONSENT_SCOPES, type BoothContext, type ConsentScope, type Mode, type Screen, type SessionState } from "@/lib/schemas";
import { readConsents } from "@/lib/consents";
import { resetBooth } from "@/lib/reset";
import { LanguageSelect, Shell } from "@/components/Shell";
import { Dialog } from "@/components/Dialog";
import { Milestone } from "@/components/Milestone";
import { createPresenceStore } from "@/components/presence";
import { beatDelay, CALL_SCREENS, milestoneFor, type Milestone as MilestoneKind } from "@/lib/journey";
import { PATIENT_IDLE_MS, STAFF_IDLE_MS, IDLE_WARN_MS, useIdle, useKioskHardening, type Idle } from "@/hooks/useKiosk";
import { errorText } from "./errors";
import type { ScreenProps, Turn } from "./types";

/** Chunk-loading placeholder, announced in the language of the screen it stands in for. */
function Loading() {
  const { t } = useI18n();
  return <Skeleton variant="card" label={t.common.loading} />;
}
const loading = () => <Loading />;

// Route-level code splitting: each screen is its own chunk, loaded when the server asks for it.
// The live-call bar ships with the first conversation screen, not with the idle P1 screen.
const CallBar = dynamic(() => import("@/components/CallBar").then((m) => m.CallBar));
const SignInScreen = dynamic(() => import("@/screens/SignInScreen"), { loading });
const IdentityScreen = dynamic(() => import("@/screens/IdentityScreen"), { loading });
const SCREENS: Record<Screen, ComponentType<ScreenProps>> = {
  consent: dynamic(() => import("@/screens/ConsentScreen"), { loading }),
  department: dynamic(() => import("@/screens/DepartmentScreen"), { loading }),
  narrative: dynamic(() => import("@/screens/NarrativeScreen"), { loading }),
  confirm: dynamic(() => import("@/screens/ConfirmScreen"), { loading }),
  question: dynamic(() => import("@/screens/QuestionScreen"), { loading }),
  red: dynamic(() => import("@/screens/RedScreen"), { loading }),
  summary: dynamic(() => import("@/screens/SummaryScreen"), { loading }),
  readback: dynamic(() => import("@/screens/ReadbackScreen"), { loading }),
  research: dynamic(() => import("@/screens/ResearchScreen"), { loading }),
  done: dynamic(() => import("@/screens/DoneScreen"), { loading }),
};

/** Mic level (0..1) above which the patient is taken to be speaking, for the idle timer. */
const SPEECH_LEVEL = 0.08;

/** Screens where the patient answers; the Sesli ⇄ Yazılı switch is shown on these. */
const PATIENT_SCREENS: ReadonlySet<Screen> = new Set(["department", "narrative", "confirm", "question", "summary", "readback", "research"]);

const SIGNIN_NOTICES: Record<string, string> = {
  failed: tr.signin.failed,
  unavailable: tr.signin.unavailable,
  expired: tr.signin.expired,
};

/** Top-level booth controller: who is at the screen (BFF context) → P1, P2 or the server-driven session. */
export function BoothApp() {
  useKioskHardening();
  const [booth, setBooth] = useState<BoothContext | null>(null);
  const [error, setError] = useState<string | null>(null);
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
    if (window.location.search) window.history.replaceState(null, "", "/");
    api.context().then(setBooth, (e: unknown) => setError(errorText(e)));
  }, []);

  // Staff signed in but no patient yet: lock back to staff sign-in after about 2 min idle.
  const idle = useIdle(!!booth && !booth.session_id && !!booth.staff, () => void resetBooth(), STAFF_IDLE_MS, IDLE_WARN_MS);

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
  if (booth?.session_id) return <SessionRunner booth={booth} sessionId={booth.session_id} />;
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
 * "Are you still here?" — not dismissable by a stray tap, the backdrop or Escape: the next person at
 * the booth must not continue someone else's session. Only "Devam ediyorum" keeps it; "Ben değilim /
 * yeni hasta" ends it exactly like the timeout does.
 */
export function IdleWarning({ idle, who = "patient" }: { idle: Idle; who?: "patient" | "staff" }) {
  const { t } = useI18n();
  const left = idle.secondsLeft ?? 0;
  const staff = who === "staff";
  return (
    <Dialog open={idle.secondsLeft != null} title={staff ? tr.staff.idleTitle : t.idle.title} onClose={() => undefined} dismissible={false} role="alertdialog">
      <p className="pw-lead">{staff ? tr.staff.idleBody(left) : t.idle.body(left)}</p>
      <div className="pw-actions">
        <Button variant={staff ? "ghost" : "secondary"} size="booth" onClick={() => void resetBooth()}>
          {staff ? tr.staff.idleLock : t.idle.notMe}
        </Button>
        <Button variant="primary" size="booth" onClick={idle.stay}>
          {staff ? tr.staff.idleStay : t.idle.stay}
        </Button>
      </div>
    </Dialog>
  );
}

/** Renders whatever `SessionState.screen` says. Every answer is a POST; the server decides what comes next. */
export function SessionRunner({ booth, sessionId }: { booth: BoothContext; sessionId: string }) {
  const [lang, setLang] = useState<Lang>("tr");
  return (
    <I18nProvider lang={lang}>
      <SessionView booth={booth} sessionId={sessionId} onLanguage={setLang} />
    </I18nProvider>
  );
}

/** The session in its own language: `onLanguage` lifts `SessionState.language` to the provider above. */
function SessionView({ booth, sessionId, onLanguage }: { booth: BoothContext; sessionId: string; onLanguage: (l: Lang) => void }) {
  const { t, lang } = useI18n();
  const [state, setState] = useState<SessionState | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actError, setActError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<Turn[]>([]);
  const [granted, setGranted] = useState<ConsentScope[]>(() => (typeof window === "undefined" ? [] : (readConsents() ?? [])));
  const [retry, setRetry] = useState<(() => Promise<boolean>) | null>(null);
  const [presence] = useState(createPresenceStore);
  const reduced = usePrefersReducedMotion();
  const reducedRef = useRef(reduced);
  const screenRef = useRef<Screen | null>(null);
  useEffect(() => {
    reducedRef.current = reduced;
    screenRef.current = state?.screen ?? null;
  });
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
          const started = performance.now();
          const next = await call(api);
          // A short "thinking" beat before the next question, only if the network was faster
          // than that. RED is never delayed.
          if (next.screen === "question" && screenRef.current && CALL_SCREENS.has(screenRef.current)) {
            const wait = beatDelay(performance.now() - started, reducedRef.current);
            if (wait > 0) await new Promise((r) => window.setTimeout(r, wait));
          }
          setState(next);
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
  const serverMode: Mode = state?.mode ?? "typed";
  const mode: Mode = voiceAllowed ? serverMode : "typed";

  // Without voice consent the session must run typed; tell the server once if it thinks otherwise.
  const modeSynced = useRef(false);
  useEffect(() => {
    if (!state || voiceAllowed || state.screen === "consent" || state.mode === "typed" || modeSynced.current) return;
    modeSynced.current = true;
    void api.mode(sessionId, "typed").then(setState, () => undefined);
  }, [state, voiceAllowed, sessionId]);

  const screen = state?.screen;
  // The language is fixed when the session starts (no change-language endpoint).
  const sessionLang = state ? toLang(state.language) : null;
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
  const idle = useIdle(!!state && screen !== "red" && screen !== "done", () => void resetBooth(), PATIENT_IDLE_MS, IDLE_WARN_MS, isActive);

  const pushTurn = useCallback((t: Turn) => setHistory((h) => [...h, t]), []);

  if (loadError && !state) {
    return (
      <Shell>
        <div className="pw-panel">
          <InlineError title={loadError} onRetry={() => void refresh()} retryLabel={t.common.retry} />
        </div>
      </Shell>
    );
  }
  if (!state || !screen) {
    return (
      <Shell>
        <div className="pw-panel">
          <Skeleton variant="card" label={t.common.loading} />
        </div>
      </Shell>
    );
  }

  const Current = SCREENS[screen];
  const props: ScreenProps = { sessionId, state, booth, act, refresh, busy, mode, voiceAllowed, consents, history, pushTurn, presence };

  if (screen === "red") return <Current {...props} />;

  // Voice mode is hidden entirely without voice_recording consent.
  const right =
    screen === "consent" ? (
      // Shown, not changeable: the language was chosen by staff when the session started.
      <LanguageSelect languages={[{ code: lang, name: AUTONYMS[lang], dir: dirOf(lang) }]} value={lang} label={t.language.label} />
    ) : PATIENT_SCREENS.has(screen) && voiceAllowed ? (
      <ModeSwitch
        value={mode === "voice" ? "voice" : "text"}
        labels={{ voice: t.mode.voice, text: t.mode.typed, group: t.mode.label }}
        onChange={(m) => {
          const next: Mode = m === "voice" ? "voice" : "typed";
          if (next !== mode && !busy) void act((a) => a.mode(sessionId, next));
        }}
      />
    ) : undefined;

  return (
    <Shell right={right} wash={CALL_SCREENS.has(screen) ? "call" : "calm"} textToggle>
      <Milestone kind={moment.kind} id={moment.id} />
      {CALL_SCREENS.has(screen) ? (
        <div className="pw-call-layout">
          <CallBar screen={screen} state={state} store={presence} busy={busy} />
          <div className="pw-screen" data-screen={screen} key={screen}>
            <Current {...props} />
          </div>
        </div>
      ) : (
        <div className="pw-screen" data-screen={screen} key={screen}>
          <Current {...props} />
        </div>
      )}
      {actError ? (
        // One message, one live region (InlineError is the role="alert").
        <div className="pw-toast">
          <InlineError title={actError} onRetry={retry ? () => void retry() : undefined} retryLabel={t.common.retry} />
        </div>
      ) : null}
      <IdleWarning idle={idle} />
    </Shell>
  );
}
