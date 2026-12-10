import { readBooth } from "@/server/cookies";
import { bffError, forwardInference } from "@/server/upstream";

/** Dynamic text to speech, served by services/inference (`POST /tts`, internal caller token). */
export async function POST(req: Request) {
  if (!(await readBooth())) return bffError(401, "session_expired", "Oturumunuz sona erdi.", false);
  return forwardInference(req, "/tts", { internal: true });
}
