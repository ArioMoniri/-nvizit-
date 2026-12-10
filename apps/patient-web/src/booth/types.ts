import type { Api } from "@/lib/api";
import type { BoothContext, Mode, SessionState } from "@/lib/schemas";

export interface Turn {
  item_id: string;
  question: string;
  answer: string;
}

export interface ScreenProps {
  sessionId: string;
  state: SessionState;
  booth: BoothContext;
  /** Runs an API call that returns the next SessionState and applies it. Errors are surfaced by the runner. */
  act: (call: (api: Api) => Promise<SessionState>) => Promise<boolean>;
  /** Re-reads SessionState (after calls that do not return one, e.g. /signature). */
  refresh: () => Promise<void>;
  busy: boolean;
  mode: Mode;
  history: Turn[];
  pushTurn: (t: Turn) => void;
}
