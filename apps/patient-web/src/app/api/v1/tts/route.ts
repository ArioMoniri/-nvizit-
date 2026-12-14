import { syncBooth } from "@/server/booth";
import { readBooth } from "@/server/cookies";
import { bffError, callApi, forwardInference } from "@/server/upstream";
import { isStaticSpeech } from "@/lib/staticSpeech";

/**
 * Dynamic text to speech. The booth's own fixed texts (intro steps, RED fallback line) go straight to
 * services/inference (`POST /tts`, this BFF's caller token). Any other text is session text: it goes to
 * services/api (`POST /sessions/{id}/tts`), which speaks it only with the session's AI / abroad consent
 * or when it is a signed static text, and otherwise refuses with nothing sent (owner decision, G14).
 */
export async function POST(req: Request) {
  const booth = await readBooth();
  if (!booth) return bffError(401, "session_expired", "Oturumunuz sona erdi.", false);
  const raw = await req.arrayBuffer();
  let text: unknown;
  try {
    text = (JSON.parse(new TextDecoder().decode(raw)) as { text_tr?: unknown }).text_tr;
  } catch {
    return bffError(422, "validation_error", "Gönderilen bilgiler geçersiz.", false);
  }
  if (typeof text !== "string" || !text.trim()) return bffError(422, "validation_error", "Gönderilen bilgiler geçersiz.", false);
  if (isStaticSpeech(text)) {
    return forwardInference(new Request(req.url, { method: "POST", headers: req.headers, body: raw }), "/tts", { internal: true });
  }
  const result = await callApi(`/sessions/${encodeURIComponent(booth.sid)}/tts`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: raw,
    boothToken: booth.api_token,
  });
  await syncBooth(booth, result);
  return result.res;
}
