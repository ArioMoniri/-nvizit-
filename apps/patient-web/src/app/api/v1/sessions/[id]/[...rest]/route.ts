import { readBooth, writeBooth } from "@/server/cookies";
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
  "readback",
  "signature",
  "research",
]);

type Ctx = { params: Promise<{ id: string; rest: string[] }> };

async function handle(req: Request, ctx: Ctx, allowed: Set<string>) {
  const { id, rest } = await ctx.params;
  const sub = rest.join("/");
  if (!allowed.has(sub)) return bffError(404, "not_found", "Bulunamadı.", false);
  const booth = await readBooth();
  if (!booth || booth.sid !== id) {
    return bffError(401, "session_expired", "Oturumunuz sona erdi. Lütfen görevliye haber verin.", false);
  }
  const res = await forward(req, `/api/v1/sessions/${encodeURIComponent(id)}/${sub}`);
  // Sliding idle window: any activity keeps the booth session alive for 10 more minutes.
  if (res.status < 500) await writeBooth(booth.sid, booth.resume_until);
  return res;
}

export function GET(req: Request, ctx: Ctx) {
  return handle(req, ctx, GET_PATHS);
}

export function POST(req: Request, ctx: Ctx) {
  return handle(req, ctx, POST_PATHS);
}
