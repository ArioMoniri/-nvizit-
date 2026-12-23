/**
 * #429: one way of answering at a time on the stage. The microphone listens while nothing else is used;
 * the keyboard pauses it and drops what was being heard; a spoken answer to a choice question never opens
 * the field over its options: the option it names is shown pressed on the tiles before it is sent (a
 * multi-choice tick waits for "İleri"), and anything else stays with the options in view. A reading for a
 * question no longer on screen is dropped. Pure functions: the view (StageScreen) holds the state.
 */
import type { Dict, Lang } from "@/i18n";
import type { Question, SttWord } from "@/lib/schemas";
import { confidentLocal, intentOf, isPlainYes, localCandidates, replyYesNo } from "@/chat/answer";

/** A heard word below this probability is "low confidence": never read locally (as useConversation does). */
export const LOW_STT = 0.6;
/**
 * How long a spoken option stays shown pressed before it is sent (the patient can tap another meanwhile):
 * the default of `voice.heard_pick_ms` (owner decision 208).
 */
export const HEARD_PICK_MS = 1500;

/** The dock's form, as StageScreen draws it. */
export type DockKind = "cta" | "listen" | "yn" | "opts" | "type" | "card" | "keys" | "none";

/** The choice controls on screen for a question: the codes that can be shown pressed. */
export interface ShownChoice {
  itemId: string;
  /** `yn`: Evet / Hayır keys ("yes" / "no"); `opts`: the option tiles. */
  kind: "yn" | "opts";
  /** Codes of the controls drawn (tiles and the quiet row's exclusive options). */
  codes: readonly string[];
  /** Codes of the exclusive options ("Hiçbiri", "Bilmiyorum"): one alone answers, even on a multi-choice. */
  exclusive?: readonly string[];
  multi: boolean;
  /** The told-confirm check ("… doğru mu?"): Evet takes the told value, Hayır asks the question itself. */
  check?: { absent: boolean } | null;
}

/** What the microphone heard, kept while it is shown on the tiles (or in the field). */
export interface Heard {
  itemId: string;
  text: string;
  words: readonly SttWord[];
}

/**
 * Where heard words go: shown pressed and sent after a moment (`pick`), ticked on a multi-choice (sent with
 * "İleri"), into the field (beside the options on a choice question, with the option they name pressed),
 * or sent to the reader.
 */
export type HeardRoute = { to: "pick"; codes: string[] } | { to: "tick"; codes: string[] } | { to: "field"; withOptions: boolean; codes: string[] } | { to: "send" };

const unsure = (words: readonly SttWord[]) => words.some((w) => (w.p ?? 1) < LOW_STT);

/**
 * The visible option the words name, read exactly as the conversation would read them (the same local
 * rules, so what is shown pressed is what is sent); empty when the words are anything else (a sentence,
 * a question back, a low-confidence word): those go to the server's reader, with the options still shown.
 */
export function heardCodes(q: Question, shown: ShownChoice, heard: Heard, t: Dict, lang: Lang): string[] {
  if (shown.itemId !== q.item_id || heard.itemId !== q.item_id) return [];
  const text = heard.text.trim();
  if (!text || intentOf(text, t, lang)) return [];
  const visible = (code: string) => shown.codes.includes(code);
  if (shown.check) {
    const yn = replyYesNo(text, t, lang);
    if (yn === "yes" && (!shown.check.absent || isPlainYes(text, t, lang))) return ["yes"];
    return yn === "no" ? ["no"] : [];
  }
  if (unsure(heard.words)) return [];
  if (shown.multi) {
    const sure = confidentLocal(q, text, t, lang);
    if (sure && shown.exclusive?.includes(String(sure.value))) return [String(sure.value)];
    const codes = localCandidates(q, text, t, lang).map((c) => String(c.value));
    return codes.length > 0 && codes.every(visible) && !codes.some((c) => shown.exclusive?.includes(c)) ? codes : [];
  }
  const sure = confidentLocal(q, text, t, lang);
  return sure && visible(String(sure.value)) ? [String(sure.value)] : [];
}

/**
 * Where the words go. On a choice question the options always stay in view. With "what we heard" on
 * (RB-67, owner decision 127) nothing is sent until the patient says so: the words stand in the field under
 * the options, the option they name shown pressed (a tap on it, or "Böyle gönderin", sends). With it off,
 * a named option is shown pressed for HEARD_PICK_MS, then sent. A multi-choice tick always waits for
 * "İleri". With it on, a card or keys of their own keep the field under them; only the patient's own words
 * (the listening dock) open the field alone, as before.
 */
export function routeHeard({ dock, shown, codes, confirmHeard, offer }: { dock: DockKind; shown: ShownChoice | null; codes: readonly string[]; confirmHeard: boolean; offer: boolean }): HeardRoute {
  const choice = !!shown && (dock === "yn" || dock === "opts");
  const exclusive = codes.length === 1 && !!shown?.exclusive?.includes(codes[0]!);
  if (choice && codes.length > 0 && shown.multi && !exclusive) return { to: "tick", codes: [...codes] };
  const hold = confirmHeard && !offer;
  if (choice && hold) return { to: "field", withOptions: true, codes: [...codes] };
  if (choice && codes.length > 0) return { to: "pick", codes: [...codes] };
  if (!hold) return { to: "send" };
  // Owner decision 127 on every other control too: the words wait in the field, under a card or keys of
  // their own (a scale, a date, the facts, the department) so they stay in view; alone for the patient's own words.
  return { to: "field", withOptions: dock === "card" || dock === "keys" || dock === "yn" || dock === "opts", codes: [] };
}

/** A reading kept for a question is used only while that question is still the one on screen. */
export function stillCurrent(heard: { itemId: string } | null, currentItemId: string | null): boolean {
  return !!heard && heard.itemId === currentItemId;
}

/** The microphone listens only when nothing else is in use: no mute, no field, no sheet, no report. */
export function micOpen({ voiceAllowed, muted, typing, sheet, reporting }: { voiceAllowed: boolean; muted: boolean; typing: boolean; sheet: boolean; reporting: boolean }): boolean {
  return voiceAllowed && !muted && !typing && !sheet && !reporting;
}

const EASTERN_DIGITS = "٠١٢٣٤٥٦٧٨٩";
const PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹";

/**
 * The T.C. screen with a physical keyboard, beside its keypad (pod report, kit 3c): a digit types (the
 * Arabic-Indic digits too), Backspace erases, Enter looks the number up once it is whole. Keys with a
 * modifier, keys typed into a field or a list (the language list), and anything else are left alone.
 */
export function tcKey(
  e: { key: string; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean; isComposing?: boolean; target?: EventTarget | null },
  digits: string,
  length: number,
): { digits: string; go: boolean } | null {
  if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return null;
  const el = e.target as { tagName?: string; isContentEditable?: boolean } | null | undefined;
  const tag = el?.tagName?.toUpperCase();
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el?.isContentEditable) return null;
  const k = e.key;
  const n = /^[0-9]$/.test(k) ? k : EASTERN_DIGITS.includes(k) ? String(EASTERN_DIGITS.indexOf(k)) : PERSIAN_DIGITS.includes(k) ? String(PERSIAN_DIGITS.indexOf(k)) : null;
  if (n !== null && k.length === 1) return { digits: digits.length < length ? digits + n : digits, go: false };
  if (k === "Backspace") return { digits: digits.slice(0, -1), go: false };
  // A focused key of the keypad keeps Enter (it presses that key, as Tab-and-Enter users expect).
  if (k === "Enter" && (tag === "BUTTON" || tag === "A")) return null;
  if (k === "Enter") return { digits, go: digits.length === length };
  return null;
}

/**
 * Kit 3f.1 (owner): a T.C. number pasted (Cmd/Ctrl+V, the context menu, a tablet keyboard's suggestion bar) or
 * typed into the number's field: its digits only (spaces, dashes, dots and any other mark dropped; Eastern Arabic
 * and Persian digits read as digits), at most `length` of them. Never a lookup by itself: the checksum and the
 * signed lines stay the lookup's, and the patient still presses "Devam" (or Enter).
 */
export function tcDigits(text: string, length: number): string {
  let out = "";
  for (const ch of text) {
    const n = /^[0-9]$/.test(ch) ? ch : EASTERN_DIGITS.includes(ch) ? String(EASTERN_DIGITS.indexOf(ch)) : PERSIAN_DIGITS.includes(ch) ? String(PERSIAN_DIGITS.indexOf(ch)) : null;
    if (n === null) continue;
    out += n;
    if (out.length >= length) break;
  }
  return out;
}
