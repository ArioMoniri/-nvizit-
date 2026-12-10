import { readBooth } from "@/server/cookies";
import { bffError, forward } from "@/server/upstream";

type Ctx = { params: Promise<{ file: string }> };

export async function GET(req: Request, ctx: Ctx) {
  const { file } = await ctx.params;
  if (!/^[a-f0-9]{64}\.mp3$/.test(file)) return bffError(404, "not_found", "Bulunamadı.", false);
  if (!(await readBooth())) return bffError(401, "session_expired", "Oturumunuz sona erdi.", false);
  return forward(req, `/api/v1/clips/${file}`);
}
