import "server-only";
import { type BoothCookie, clearBooth, writeBooth } from "./cookies";
import { type ApiResult, callApi } from "./upstream";

/** services/api 401 codes that mean its booth cookie is gone (as opposed to, say, a bad staff token). */
const BOOTH_GONE = new Set(["booth_cookie_missing", "booth_cookie_invalid", "session_idle"]);

async function boothRejected(res: Response): Promise<boolean> {
  if (res.status !== 401) return false;
  try {
    const body = (await res.clone().json()) as { error?: { code?: unknown } };
    return typeof body.error?.code === "string" && BOOTH_GONE.has(body.error.code);
  } catch {
    return false;
  }
}

/**
 * Keeps the BFF's booth cookies in step with services/api's: a destroyed or rejected API cookie
 * (done, health-data consent withdrawn, idle, invalid) ends the booth session; otherwise any
 * non-5xx activity slides the 10 min idle window, adopting a re-issued token.
 */
export async function syncBooth(booth: BoothCookie, result: ApiResult): Promise<void> {
  const { res, boothCookie } = result;
  if ((boothCookie && boothCookie.token === null) || (await boothRejected(res))) {
    await clearBooth();
    return;
  }
  if (res.status < 500) await writeBooth(booth.sid, booth.resume_until, boothCookie?.token ?? booth.api_token);
}

/** Staff took over a RED session: `POST /sessions/{id}/red/acknowledge` with the booth cookie and the staff JWT. */
export function acknowledgeRed(booth: BoothCookie, staffAccessToken: string): Promise<ApiResult> {
  return callApi(`/sessions/${encodeURIComponent(booth.sid)}/red/acknowledge`, {
    method: "POST",
    headers: { "X-Staff-Authorization": `Bearer ${staffAccessToken}`, "Content-Type": "application/json" },
    body: new TextEncoder().encode("{}").buffer as ArrayBuffer,
    boothToken: booth.api_token,
  });
}

/**
 * End of a patient's turn (RB-66): services/api destroys every booth cookie of the session
 * (`POST /booth/reset`), so a replayed request, even with a copy of the sealed cookie, is refused there.
 * Best effort: the BFF clears its own cookies whatever the answer.
 */
export async function endBooth(booth: BoothCookie): Promise<void> {
  await callApi("/booth/reset", { method: "POST", boothToken: booth.api_token, timeoutMs: 5_000 });
}
