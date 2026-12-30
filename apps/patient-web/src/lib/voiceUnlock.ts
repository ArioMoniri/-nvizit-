/**
 * #425: the kiosk browser plays sound only after a touch. Some web views (Android's WebView, Chrome started
 * with `--autoplay-policy=user-gesture-required`) unlock each audio element on its own: only an element that
 * was played during a touch may sound later, and a voice started more than a few seconds after the last touch
 * is refused. The booth's voice therefore has ONE audio element for the whole page, made here, and the first
 * touch anywhere (the T.C. keypad, the consent) plays a short silence on it, so every later line may sound.
 *
 * A line the browser refused waits for the next touch (`afterTouch`): its audio is started inside that touch.
 */
let element: HTMLAudioElement | null = null;
let unlocked = false;
let installed = false;
let silence: string | null = null;
const waiting = new Set<() => void>();

/** A 50 ms silent WAV as a blob address (the booth's media policy allows `blob:`, not `data:`). */
function silent(): string | null {
  if (silence) return silence;
  if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function" || typeof Blob === "undefined") return null;
  const n = 400;
  const buf = new ArrayBuffer(44 + n * 2);
  const v = new DataView(buf);
  const ascii = (o: number, s: string) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  ascii(0, "RIFF");
  v.setUint32(4, 36 + n * 2, true);
  ascii(8, "WAVEfmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true);
  v.setUint16(22, 1, true);
  v.setUint32(24, 8000, true);
  v.setUint32(28, 16000, true);
  v.setUint16(32, 2, true);
  v.setUint16(34, 16, true);
  ascii(36, "data");
  v.setUint32(40, n * 2, true);
  try {
    silence = URL.createObjectURL(new Blob([buf], { type: "audio/wav" }));
  } catch {
    silence = null;
  }
  return silence;
}

/** The silence played to unlock the element: never a line. */
export function isUnlockSound(a: HTMLAudioElement): boolean {
  return !!silence && (a.currentSrc === silence || a.src === silence);
}

/** The page's one voice element (made on first use). */
export function voicePlayer(): HTMLAudioElement | null {
  if (typeof Audio === "undefined") return null;
  // Made again only if the page's Audio itself was replaced (a test's stand-in): one element per page.
  if (!element || !(element instanceof Audio)) {
    element = new Audio();
    unlocked = false;
  }
  return element;
}

/** Whether a play of the voice element has been allowed on this page. */
export function voiceUnlocked(): boolean {
  return unlocked;
}

/** A play of the voice element was allowed: no unlock is needed any more. */
export function markUnlocked(): void {
  unlocked = true;
}

/** Runs `f` at the patient's next touch (inside it), or after `ms` without one. Returns the cancel. */
export function afterTouch(f: () => void, ms: number): () => void {
  let done = false;
  const run = () => {
    if (done) return;
    done = true;
    waiting.delete(run);
    window.clearTimeout(timer);
    f();
  };
  waiting.add(run);
  const timer = window.setTimeout(run, ms);
  return () => {
    done = true;
    waiting.delete(run);
    window.clearTimeout(timer);
  };
}

function onTouch(): void {
  if (waiting.size > 0) {
    // A refused line is started inside this touch; that play unlocks the element as well.
    for (const f of [...waiting]) f();
    return;
  }
  if (unlocked) return;
  const a = voicePlayer();
  const src = silent();
  // Never over a line that is playing (a line the browser refused waits in `waiting`, handled above).
  if (!a || !src || !a.paused) return;
  a.src = src;
  // marks the element while it plays the unlock silence, so a check of what is heard can tell it apart; a check
  // must also see the silence's blob: address (a line on this element has its own address, marked or not)
  a.dataset.onvizitUnlock = "1";
  const unmark = () => delete a.dataset.onvizitUnlock;
  try {
    const p = a.play() as Promise<void> | undefined;
    p?.then(
      () => {
        unlocked = true;
        if (isUnlockSound(a)) {
          a.pause();
          a.removeAttribute("src");
          a.load();
        }
        unmark();
      },
      unmark,
    );
  } catch {
    unmark();
    // no sound here at all
  }
}

/** Listens for the first touches of the page (once per page; the booth calls it at start). */
export function installVoiceUnlock(): void {
  if (installed || typeof window === "undefined") return;
  installed = true;
  for (const type of ["pointerdown", "touchend", "keydown"] as const) window.addEventListener(type, onTouch, true);
}

/** Tests only: forget the element and the listeners' state. */
export function resetVoiceUnlockForTests(): void {
  element = null;
  unlocked = false;
  waiting.clear();
}
