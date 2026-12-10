import { readBooth } from "@/server/cookies";
import { bffError, forward } from "@/server/upstream";

export async function POST(req: Request) {
  if (!(await readBooth())) return bffError(401, "session_expired", "Oturumunuz sona erdi.", false);
  return forward(req, "/api/v1/tts");
}
