import { api, ApiError } from "./api";

/** The history entry the booth stands on while it runs (RB-66): Back, a swipe or `history.go(-1)` only reach it. */
export const LOCK_STATE = "onvizit-booth-lock";

/** How the booth leaves the page (a seam for the unit tests; jsdom cannot navigate). */
export const navigation = { replace: (url: string) => window.location.replace(url) };

/**
 * End of a patient's turn at the booth (done, idle, "not me", staff reset, RED acknowledged, error): the
 * server ends the session (a replayed request gets 401), every client-side trace is dropped, and the page
 * is replaced by a fresh `/` (the T.C. entry), so no earlier page stays reachable.
 * `ended`: the server already ended the session (RED acknowledged); staff stays signed in.
 */
export async function resetBooth(opts: { ended?: boolean } = {}): Promise<void> {
  if (!opts.ended) {
    try {
      await api.reset();
    } catch (e) {
      // No BFF (the pod's gateway answers 404/405): the API ends the session of its own cookie.
      if (e instanceof ApiError && (e.status === 404 || e.status === 405)) await api.endBooth().catch(() => undefined);
      // Otherwise the cookies expire on their own (10 min idle); never keep the patient's screen up on failure.
    }
  }
  try {
    window.sessionStorage.clear();
    window.localStorage.clear();
  } catch {
    // storage unavailable
  }
  navigation.replace("/");
}

/**
 * While the booth runs, Back/Forward stay on the current screen: the page stands on a sentinel entry and
 * goes back onto it whenever the browser leaves it. A page restored from the back/forward cache (an earlier
 * patient's screen in memory) is reset at once. Returns the cleanup.
 */
export function lockHistory(): () => void {
  const here = () => window.location.pathname + window.location.search + window.location.hash;
  const stand = () => window.history.pushState({ ...(window.history.state ?? {}), [LOCK_STATE]: true }, "", here());
  if (!window.history.state?.[LOCK_STATE]) stand();
  const onPop = (e: PopStateEvent) => {
    if (!(e.state as Record<string, unknown> | null)?.[LOCK_STATE]) stand();
  };
  const onShow = (e: PageTransitionEvent) => {
    if (e.persisted) void resetBooth();
  };
  window.addEventListener("popstate", onPop);
  window.addEventListener("pageshow", onShow);
  return () => {
    window.removeEventListener("popstate", onPop);
    window.removeEventListener("pageshow", onShow);
  };
}
