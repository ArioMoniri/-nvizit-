import { syncBooth } from "@/server/booth";
import { readBooth, readStaff } from "@/server/cookies";
import { bffError, forward } from "@/server/upstream";

export const dynamic = "force-dynamic";

const GET_PATHS = new Set(["state", "summary", "done"]);
const POST_PATHS = new Set([
  "consent",
  "department",
  "narrative",
  "confirmations",
  "answers",
  "finish-early",
  "mode",
  "summary/edits",
  "summary/approve",
  "summary/tts",
  "readback",
  "recordings/intake",
  "signature",
  "research",
  "research/passage",
  // Research reading data (ids, hashes and counts only), after the patient joined with the withdrawal code.
  "research/readalong",
  "red/acknowledge",
  "red/core/stop",
  // RB-57: line timings and line reports (ids only; a note is de-identified by the api).
  "timings",
  "line-reports",
  // Issue 396 (#353): one hearing prompt shown, its kind only (no audio, no words), for the panel's İzleme.
  "hearing",
]);
/** Free-text interpretation of one answer: `answers/{item_id}/interpret`. */
const INTERPRET = /^answers\/[A-Za-z0-9_.-]+\/interpret$/;
/** The next step of clarifying one medicine of a list answer: `answers/{item_id}/clarify`. */
const CLARIFY = /^answers\/[A-Za-z0-9_.-]+\/clarify$/;
/** A correction of one confirmed answer: `PUT answers/{item_id}`. */
const CORRECTION = /^answers\/[A-Za-z0-9_.-]+$/;
/** Calls that also need the signed-in staff member's JWT (`X-Staff-Authorization`). */
const STAFF_PATHS = new Set(["red/acknowledge"]);

type Ctx = { params: Promise<{ id: string; rest: string[] }> };

async function handle(req: Request, ctx: Ctx, allowed: (sub: string) => boolean) {
  const { id, rest } = await ctx.params;
  const sub = rest.join("/");
  if (!allowed(sub)) return bffError(404, "not_found", "Bulunamadı.", false);
  const booth = await readBooth();
  if (!booth || booth.sid !== id) {
    return bffError(401, "session_expired", "Oturumunuz sona erdi. Lütfen görevliye haber verin.", false);
  }
  const headers: Record<string, string> = {};
  if (STAFF_PATHS.has(sub)) {
    const staff = await readStaff();
    if (!staff) return bffError(401, "staff_signin_required", "Görevli girişi gerekli.", false);
    headers["X-Staff-Authorization"] = `Bearer ${staff.access_token}`;
  }
  const result = await forward(req, `/sessions/${encodeURIComponent(id)}/${sub}`, { headers, boothToken: booth.api_token });
  // Sliding idle window: any activity keeps the booth session alive for 10 more minutes.
  await syncBooth(booth, result);
  return result.res;
}

export function GET(req: Request, ctx: Ctx) {
  return handle(req, ctx, (sub) => GET_PATHS.has(sub));
}

export function POST(req: Request, ctx: Ctx) {
  return handle(req, ctx, (sub) => POST_PATHS.has(sub) || INTERPRET.test(sub) || CLARIFY.test(sub));
}

export function PUT(req: Request, ctx: Ctx) {
  return handle(req, ctx, (sub) => CORRECTION.test(sub));
}
