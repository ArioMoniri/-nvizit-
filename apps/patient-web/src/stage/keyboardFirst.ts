/**
 * Keyboard-first input during the interview (on-site spec, keyboard flows D3; issue #394 part 3): voice stays
 * primary, and a physical keyboard can give every answer. With no field focused and no Ctrl/⌘/Alt held:
 *
 * - a printable key opens the typed answer with that character in it (the first character is never lost);
 *   the microphone and her listening pause while the patient types (StageScreen's `micWanted`);
 * - on a tile question the number keys 1–9 pick the tile with that number, in the order shown;
 * - Enter presses the tray's one primary key (Devam, Gönder, Hazırım), as a tap would;
 * - Escape goes back to the voice while typing, else takes the way back the tray offers (its `alt`);
 * - the arrow keys move the focus between the tray's keys (mirrored on a right-to-left page).
 *
 * A focused field, a focused button (Enter and Space press it, as ever), an open dialog or sheet keeps its keys.
 * The T.C. keypad has its own handler (stage/Dock.tsx `Keypad`). Pure: StageScreen applies the action.
 */
export type KeyAction = { do: "type"; ch: string } | { do: "tile"; n: number } | { do: "confirm" } | { do: "voice" } | { do: "back" } | { do: "move"; by: -1 | 1 } | null;

export interface KeyContext {
  /** The typed answer is open (the keyboard tray). */
  typing: boolean;
  /** Typing can be opened now (the tray offers "Yazarak yanıtla", or it is the typing tray). */
  canType: boolean;
  /** Going back to the voice is possible (the microphone is allowed). */
  voice: boolean;
  /** The tray offers a way back (`alt`). */
  back: boolean;
  /** Tiles on the tray, numbered 1… in the order shown (0: not a tile question). */
  tiles: number;
  /** Keys on the tray the arrows move between. */
  keys: number;
  rtl: boolean;
}

export interface KeyLike {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  altKey: boolean;
  isComposing: boolean;
}

const FIELD = "input, textarea, select, [contenteditable='true'], dialog[open], .sg-sheet";
const PRESSABLE = "button, a[href], [role='button'], [role='checkbox'], [role='radio'], [role='option'], summary";

export function keyAction(e: KeyLike, target: Element | null, ctx: KeyContext): KeyAction {
  if (e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return null;
  // A field owns its keys; only Escape from the answer field goes back to the voice.
  if (target?.closest(FIELD)) return e.key === "Escape" && ctx.typing && ctx.voice && !!target.closest(".sg-field") ? { do: "voice" } : null;
  if (e.key === "Escape") return ctx.typing && ctx.voice ? { do: "voice" } : ctx.back ? { do: "back" } : null;
  if (e.key === "Enter") return target?.closest(PRESSABLE) ? null : { do: "confirm" };
  if (ctx.keys > 0 && (e.key === "ArrowLeft" || e.key === "ArrowRight" || e.key === "ArrowUp" || e.key === "ArrowDown")) {
    const side = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    const by = side ? (ctx.rtl ? -side : side) : e.key === "ArrowDown" ? 1 : -1;
    return { do: "move", by: by as -1 | 1 };
  }
  if (/^[1-9]$/.test(e.key) && ctx.tiles > 0 && !ctx.typing) {
    const n = Number(e.key);
    return n <= ctx.tiles ? { do: "tile", n } : null;
  }
  // A printable character (not a lone space: on a page with nothing focused it would only scroll).
  if ([...e.key].length === 1 && e.key !== " " && ctx.canType) return { do: "type", ch: e.key };
  return null;
}
