"use client";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState, type ComponentType } from "react";
import { Button, InlineError, ModeSwitch, Skeleton, usePrefersReducedMotion } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import { api, ApiError, type Api } from "@/lib/api";
import type { BoothContext, ConsentScope, Mode, Screen, SessionState } from "@/lib/schemas";
import { readConsents } from "@/lib/consents";
import { resetBooth } from "@/lib/reset";
import { Shell } from "@/components/Shell";
import { Dialog } from "@/components/Dialog";
import { Milestone } from "@/components/Milestone";
import { createPresenceStore } from "@/components/presence";
import { beatDelay, CALL_SCREENS, milestoneFor, type Milestone as MilestoneKind } from "@/lib/journey";
import { useIdle, useKioskHardening } from "@/hooks/useKiosk";
import { errorText } from "./errors";
import type { ScreenProps, Turn } from "./types";

const loading = () => <Skeleton variant="card" label={tr.common.loading} />;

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

  // Staff signed in but no patient yet: the staff sign-in is short-lived, so idle resets too.
  const idleLeft = useIdle(!!booth && !booth.session_id && !!booth.staff, () => void resetBooth());

  if (error) {
    return (
      <Shell>
        <div className="pw-panel">
          <InlineError title={tr.common.errorGeneric} reason={error} onRetry={() => void loadContext()} retryLabel={tr.common.retry} />
        </div>
      </Shell>
    );
  }
  if (!booth) {
    return (
      <Shell>
        <div className="pw-panel">
          <Skeleton variant="card" label={tr.common.loading} />
        </div>
      </Shell>
    );
  }
  if (booth.session_id) return <SessionRunner booth={booth} sessionId={booth.session_id} />;
  if (!booth.staff) return <SignInScreen notice={notice} />;
  return (
    <>
      <IdentityScreen booth={booth} onStarted={(id) => setBooth({ ...booth, staff: null, session_id: id })} />
      <IdleWarning secondsLeft={idleLeft} />
    </>
  );
}

function IdleWarning({ secondsLeft }: { secondsLeft: number | null }) {
  return (
    <Dialog open={secondsLeft != null} title={tr.idle.title} onClose={() => undefined}>
      <p className="pw-lead">{tr.idle.body(secondsLeft ?? 0)}</p>
      <div className="pw-actions">
        <Button variant="primary" size="booth">
          {tr.idle.stay}
        </Button>
      </div>
    </Dialog>
  );
}

/** Renders whatever `SessionState.screen` says. Every answer is a POST; the server decides what comes next. */
export function SessionRunner({ booth, sessionId }: { booth: BoothContext; sessionId: string }) {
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

  const handleError = useCallback((e: unknown) => {
    if (e instanceof ApiError && e.status === 401) {
      void resetBooth();
      return;
    }
    setActError(errorText(e));
  }, []);

  const refresh = useCallback(async () => {
    try {
      setState(await api.state(sessionId));
      setGranted(readConsents() ?? []);
      setLoadError(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) void resetBooth();
      else setLoadError(errorText(e));
    }
  }, [sessionId]);

  useEffect(() => {
    api.state(sessionId).then(setState, (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) void resetBooth();
      else setLoadError(errorText(e));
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

  const voiceAllowed = granted.includes("voice_recording");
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
  // RED stays until staff acknowledges; it never times out on its own.
  const idleLeft = useIdle(!!state && screen !== "red" && screen !== "done", () => void resetBooth());

  const pushTurn = useCallback((t: Turn) => setHistory((h) => [...h, t]), []);

  if (loadError && !state) {
    return (
      <Shell>
        <div className="pw-panel">
          <InlineError title={tr.common.errorGeneric} reason={loadError} onRetry={() => void refresh()} retryLabel={tr.common.retry} />
        </div>
      </Shell>
    );
  }
  if (!state || !screen) {
    return (
      <Shell>
        <div className="pw-panel">
          <Skeleton variant="card" label={tr.common.loading} />
        </div>
      </Shell>
    );
  }

  const Current = SCREENS[screen];
  const props: ScreenProps = { sessionId, state, booth, act, refresh, busy, mode, voiceAllowed, consents: granted, history, pushTurn, presence };

  if (screen === "red") return <Current {...props} />;

  // Voice mode is hidden entirely without voice_recording consent.
  const right =
    PATIENT_SCREENS.has(screen) && voiceAllowed ? (
      <ModeSwitch
        value={mode === "voice" ? "voice" : "text"}
        labels={{ voice: tr.mode.voice, text: tr.mode.typed, group: tr.mode.label }}
        onChange={(m) => {
          const next: Mode = m === "voice" ? "voice" : "typed";
          if (next !== mode && !busy) void act((a) => a.mode(sessionId, next));
        }}
      />
    ) : undefined;

  return (
    <Shell right={right} wash={CALL_SCREENS.has(screen) ? "call" : "calm"}>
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
        <div className="pw-toast" role="alert">
          <InlineError
            title={tr.common.errorGeneric}
            reason={actError}
            onRetry={retry ? () => void retry() : undefined}
            retryLabel={tr.common.retry}
          />
        </div>
      ) : null}
      <IdleWarning secondsLeft={idleLeft} />
    </Shell>
  );
}
