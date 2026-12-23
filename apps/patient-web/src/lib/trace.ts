/**
 * The booth's side of the step tracer (docs/contracts/onprem-v1.md section 17): every API call carries a W3C
 * `traceparent` (one trace id per visit, a new span id per call) and `tracestate` naming the booth screen
 * the call came from (`onvizit=s:booth.<screen>`). A visit ends with a fresh page (lib/reset.ts), so the
 * module's trace id is the visit's. Only ids and the screen's closed name are sent; nothing the patient said.
 * Sent to the booth's own origin only: an API on another origin (a static build pointed elsewhere by
 * `/runtime-config.json`) gets none, since custom headers would need a CORS preflight it may not answer, and a
 * tracing header must never cost a request. The API then starts the trace itself.
 */
import { credentialsMode } from "@onvizit/ui/runtime";

function randomHex(bytes: number): string {
  const buf = new Uint8Array(bytes);
  globalThis.crypto.getRandomValues(buf);
  let out = "";
  for (const b of buf) out += b.toString(16).padStart(2, "0");
  // All zeroes is an invalid id (W3C Trace Context 3.2.2.3).
  return /^0+$/.test(out) ? randomHex(bytes) : out;
}

let traceId = randomHex(16);
let screen = "start";

/** The screen calls are made from; anything but a closed name is sent as `other`. */
export function setTraceScreen(name: string | null | undefined): void {
  screen = name && /^[a-z0-9_]{1,40}$/.test(name) ? name : "other";
}

/** The visit's trace id (the admin panel's "Hata kaynağı" and `onvizitctl trace explain` take it). */
export function visitTraceId(): string {
  return traceId;
}

/** A new visit in the same page (tests; the booth itself reloads the page). */
export function newVisitTrace(): void {
  traceId = randomHex(16);
  screen = "start";
}

export function traceHeaders(): { traceparent?: string; tracestate?: string } {
  if (credentialsMode() !== "same-origin") return {};
  return { traceparent: `00-${traceId}-${randomHex(8)}-01`, tracestate: `onvizit=s:booth.${screen}` };
}
