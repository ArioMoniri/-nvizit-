import type { Outgoing } from "@/chat/Composer";
import type { SttWord } from "@/lib/schemas";

/**
 * "What we heard" (RB-67, `voice.confirm_heard`): a spoken reply stands in the answer field before it is
 * sent, for the patient to correct or send. What is sent is exactly the field's content, which is the text
 * the api and the text-only model read; nothing of the transcript is sent beside it.
 */
export interface HeardDraft {
  /** The transcript as it was put in the field. */
  text: string;
  sttRunId: string | null;
  /** The recorded segment, kept for research only with consent (as for a reply sent at once). */
  audio: Promise<Blob | null>;
  words: SttWord[];
  /** #429: the question it was heard for; a draft for a question no longer on screen is dropped. */
  itemId?: string | null;
  /** #429: heard on a choice question: the field stands under the options (they stay in view). */
  withOptions?: boolean;
  /** #429: the option the words name, shown pressed on the tiles while the field still holds those words. */
  codes?: string[];
}

/**
 * The reply as it is sent from the field. Unchanged, it is the spoken reply with its words (a number heard
 * with low confidence is still checked); corrected, it is the patient's own text: the words no longer
 * describe it, so they are left out.
 */
export function sentFromField(field: string, draft: HeardDraft | null): Outgoing {
  const text = field.trim();
  if (!draft) return { text, via: "typed", sttRunId: null, audio: [] };
  if (text === draft.text.trim()) return { text, via: "voice", sttRunId: draft.sttRunId, audio: [draft.audio], words: draft.words };
  return { text, via: "mixed", sttRunId: draft.sttRunId, audio: [draft.audio] };
}
