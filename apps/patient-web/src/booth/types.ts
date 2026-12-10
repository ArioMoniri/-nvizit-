import type { Api } from "@/lib/api";
import type { PresenceStore } from "@/components/presence";
import type { Phrases } from "@/chat/model";
import type { BoothContext, ConsentScope, Mode, SessionState } from "@/lib/schemas";

export interface ScreenProps {
  sessionId: string;
  state: SessionState;
  booth: BoothContext;
  /** Runs an API call that returns the next SessionState and applies it. Errors are surfaced by the runner. */
  act: (call: (api: Api) => Promise<SessionState>) => Promise<boolean>;
  /** Re-reads SessionState (after calls that do not return one, e.g. /signature). */
  refresh: () => Promise<void>;
  busy: boolean;
  /** Server answer mode: "voice" once the patient has spoken; always "typed" without voice_recording consent. */
  mode: Mode;
  voiceAllowed: boolean;
  consents: ConsentScope[];
  /** Assistant phrases in the session language (api, else dictionary); null while loading. */
  phrases: Phrases | null;
  /** Assistant presence (speaking/listening), read by the idle timer. */
  presence?: PresenceStore;
}
