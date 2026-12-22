"use client";
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import type { Lang } from "@/i18n";
import { Glyph, Ico, Tick, glyphFor } from "./icons";
import { motionFor, playMotion } from "./iconMotion";
import { CLIP_MS, clipSrc, iconClip } from "./iconClips";
import { iconSrc, optionIcon } from "./optionIcons";

const i = (n: number) => ({ "--i": n }) as CSSProperties;

/**
 * Evet / Hayır: the same size and weight, told apart by shape, icon and colour together (owner decision
 * 24): Evet is a green capsule with a round holder and a check, Hayır a crimson rounded rectangle with a
 * square holder and a cross. `pressed` rings the answer given before, when one is being corrected.
 */
export function YesNo({ yes, no, pressed, disabled, onPick }: { yes: string; no: string; pressed?: "yes" | "no" | null; disabled?: boolean; onPick: (v: "yes" | "no") => void }) {
  return (
    <div className="sg-row" role="group">
      <button type="button" className="sg-key sg-yes" style={i(0)} data-answer="yes" aria-pressed={pressed === "yes"} disabled={disabled} onClick={() => onPick("yes")}>
        <span className="d">
          <Ico name="check" />
        </span>
        {yes}
      </button>
      <button type="button" className="sg-key sg-no" style={i(1)} data-answer="no" aria-pressed={pressed === "no"} disabled={disabled} onClick={() => onPick("no")}>
        <span className="d">
          <Ico name="x" />
        </span>
        {no}
      </button>
    </div>
  );
}

export interface Option {
  code: string;
  label: string;
  /** The icon category; by default picked from the fixed set by the option's code. */
  glyph?: string;
  /** An optional quiet line under the name (signed text only, as the label). */
  note?: string;
}

/**
 * Option cards (the owner's reference cards, RB-68 round 9): every answer of a question is the same card, the
 * picture above and the name below INSIDE it, the whole card the button. One grid holds them all, the
 * "I do not know" answers (`exclusive`) as cards of the same shape with a neutral mark, so no card is the odd
 * one out and nothing is centred on its own: an odd last card stays in its column at the start of the row.
 * Selected = an accent wash and ring on the card and the Önvizit mark as the tick in its top end corner.
 */
export function Options({
  options,
  exclusive = [],
  picked,
  disabled,
  onPick,
  label,
  animate = false,
  item,
}: {
  options: readonly Option[];
  exclusive?: readonly Option[];
  picked: readonly string[];
  disabled?: boolean;
  onPick: (o: Option) => void;
  label: string;
  /** `stage.icon_animations`: a tapped picture makes its short movement (optionIcons.ts), never with reduced motion. */
  animate?: boolean;
  /** The question's item id: a series of pictures (the drinking days, the smoking answers) holds only there. */
  item?: string;
}) {
  const reduced = usePrefersReducedMotion();
  // the answer waits for the picture's movement (≤ 400 ms), so a one-choice answer still shows it
  const wait = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => void (wait.current && clearTimeout(wait.current)), []);
  const moving = animate && !reduced;
  const pick = (o: Option, tile: HTMLElement, icon: string | null) => {
    const pic = icon ? tile.querySelector<HTMLElement>(".sg-gl--obj") : null;
    if (!moving || !pic || !icon) return onPick(o);
    if (wait.current) return; // one movement at a time; a second tap while it runs is the same tap
    const video = pic.querySelector("video");
    const selected = tile.getAttribute("aria-pressed") === "true";
    let ms: number;
    if (video && !(selected && iconClip(icon)?.after)) {
      // the tap clip (iconClips.ts): over the still, from its first frame, gone when it ends on the still again
      video.currentTime = 0;
      pic.dataset.anim = "clip";
      void video.play()?.catch(() => undefined);
      // a clip that ends on its own still hides when done; one that ends elsewhere stays on its last frame
      video.onended = iconClip(icon)?.after ? null : () => delete pic.dataset.anim;
      ms = CLIP_MS;
    } else if (video) {
      delete pic.dataset.anim;
      ms = 120; // deselecting a clip that ends elsewhere: the selected after-frame crossfades back to the still
    } else {
      ms = playMotion(pic, motionFor(o.code, icon));
    }
    wait.current = setTimeout(() => {
      wait.current = null;
      onPick(o);
    }, ms);
  };
  // An object picture where the code has an honest one (optionIcons.ts); a set that shows any picture gives
  // its other cards the clean bead (or the "none" / "other" / "unknown" mark), never a flat category glyph.
  const pics = options.map((o) => (o.glyph ? null : optionIcon(o.code, item)));
  const mixed = pics.some(Boolean);
  const glyph = (o: Option) => {
    if (o.glyph) return o.glyph;
    const g = glyphFor(o.code);
    return mixed && g !== "none" && g !== "other" ? "dot" : g;
  };
  const picture = (icon: string) =>
    moving && iconClip(icon) ? (
      <span className="sg-gl sg-gl--obj sg-clip" data-icon={icon} data-after={iconClip(icon)!.after ? "" : undefined}>
        {/* eslint-disable-next-line @next/next/no-img-element -- a bundled icon, decorative (the label names the tile) */}
        <img className="sg-still" src={iconSrc(icon)} alt="" width={128} height={128} draggable={false} decoding="async" />
        {iconClip(icon)!.after ? (
          // eslint-disable-next-line @next/next/no-img-element -- the selected tile keeps the clip's last frame
          <img className="sg-still sg-after" src={iconSrc(iconClip(icon)!.after!)} alt="" width={128} height={128} draggable={false} decoding="async" />
        ) : null}
        <video muted playsInline preload="auto" disablePictureInPicture aria-hidden="true" tabIndex={-1}>
          <source src={clipSrc(icon, "webm")} type='video/webm; codecs="vp9"' />
          <source src={clipSrc(icon, "mp4")} type="video/mp4" />
        </video>
      </span>
    ) : (
      // eslint-disable-next-line @next/next/no-img-element -- a bundled icon, decorative (the label names the tile)
      <img className="sg-gl sg-gl--obj" src={iconSrc(icon)} alt="" width={128} height={128} draggable={false} decoding="async" data-icon={icon} />
    );
  const card = (o: Option, n: number, icon: string | null, quiet: boolean) => (
    <button
      key={o.code}
      type="button"
      className={quiet ? "sg-opt sg-opt--quiet" : "sg-opt"}
      style={i(n)}
      aria-pressed={picked.includes(o.code)}
      disabled={disabled}
      onClick={(e) => (quiet ? onPick(o) : pick(o, e.currentTarget, icon))}
    >
      <span className="sg-well">{icon ? picture(icon) : <Glyph name={quiet ? (o.glyph ?? "unknown") : glyph(o)} />}</span>
      <span className="sg-lb">
        {o.label}
        {o.note ? (
          <>
            {" "}
            <span className="sg-sub">{o.note}</span>
          </>
        ) : null}
      </span>
      <Tick />
    </button>
  );
  const count = options.length + exclusive.length;
  // the box around the grid scrolls (stage.css): a grid that scrolled itself would squeeze its equal rows
  return (
    <div className="sg-scroll">
      <div
        className="sg-grid"
        role="group"
        aria-label={label}
        data-n={count}
        data-many={count >= 7 ? "" : undefined}
        data-pics={mixed ? "" : undefined}
        data-motion={moving ? "" : undefined}
      >
        {options.map((o, n) => card(o, n, pics[n] ?? null, false))}
        {exclusive.map((o, n) => card(o, options.length + n, null, true))}
      </div>
    </div>
  );
}

/** The patient has the floor: "Dinliyorum" with level bars in ink (a real minimum height, never a dotted line). */
export function Listening({ label, live }: { label: string; live: boolean }) {
  return (
    <div className="sg-live sg-grow" role="status" data-live={live || undefined}>
      <span>{label}</span>
      <span className="sg-bars" aria-hidden="true">
        {Array.from({ length: 14 }, (_, n) => (
          <i key={n} style={{ "--k": live ? 0.25 + 0.75 * Math.abs(Math.sin(n * 0.9) * Math.sin(n * 0.37 + 1)) : 0 } as CSSProperties} />
        ))}
      </span>
    </div>
  );
}

const OSK: Record<Lang, readonly string[]> = {
  tr: ["1234567890", "qwertyuıopğü", "asdfghjklşi", "zxcvbnmöç"],
  en: ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"],
  ru: ["1234567890", "йцукенгшщзхъ", "фывапролджэ", "ячсмитьбю"],
  ar: ["١٢٣٤٥٦٧٨٩٠", "ضصثقفغعهخحجد", "شسيبلاتنمكط", "ئءؤرىةوزظ"],
};

/**
 * The on-screen keyboard of the kiosk (it has no hardware keys): one even sheet of flat, generous keys in
 * the session language, with the accent on nothing but the send key above it.
 */
export function Keyboard({ lang, onKey, onBackspace }: { lang: Lang; onKey: (ch: string) => void; onBackspace: () => void }) {
  const { t } = useI18n();
  const k = t.stage.keyboard;
  const [up, setUp] = useState(false);
  const rows = OSK[lang];
  const press = (ch: string) => {
    onKey(up ? ch.toLocaleUpperCase(lang) : ch);
    setUp(false);
  };
  return (
    <div className={up ? "sg-osk is-up" : "sg-osk"} role="group" aria-label={k.label} lang={lang}>
      {rows.map((row, j) => (
        <div className="r" key={j}>
          {j === 3 ? (
            <button type="button" className="sg-key sg-key--quiet w2" data-shift aria-label={k.shift} aria-pressed={up} onClick={() => setUp((u) => !u)}>
              <Ico name="up" />
            </button>
          ) : null}
          {[...row].map((ch) => (
            <button key={ch} type="button" className="sg-key" data-k={ch} onClick={() => press(ch)}>
              {ch}
            </button>
          ))}
          {j === 3 ? (
            <button type="button" className="sg-key sg-key--quiet w2" aria-label={k.backspace} onClick={onBackspace}>
              <Ico name="del" />
            </button>
          ) : null}
        </div>
      ))}
      <div className="r">
        <button type="button" className="sg-key sg-key--quiet w2" data-k="," onClick={() => onKey(",")}>
          ,
        </button>
        <button type="button" className="sg-key sp" aria-label={k.space} onClick={() => onKey(" ")} />
        <button type="button" className="sg-key sg-key--quiet w2" data-k="." onClick={() => onKey(".")}>
          .
        </button>
      </div>
    </div>
  );
}

/**
 * Typing: a microphone key (back to voice), the field and the one accent key that sends; Enter sends too.
 * With `osk` the same sheet carries the on-screen keyboard and the device's own keyboard stays closed.
 */
export function TypeTray({
  value,
  onChange,
  onSend,
  onVoice,
  osk,
  lang,
  busy,
  focusKey,
  sendLabel,
  voiceLabel,
}: {
  value: string;
  onChange: (v: string) => void;
  onSend: () => void;
  /** Back to answering by voice; absent without voice consent. */
  onVoice?: () => void;
  osk: boolean;
  lang: Lang;
  busy?: boolean;
  /** Bumped to put the caret in the field (the patient asked to type). */
  focusKey?: number;
  /** The send and microphone keys' names when the field holds what was heard (RB-67). */
  sendLabel?: string;
  voiceLabel?: string;
}) {
  const { t } = useI18n();
  const s = t.stage;
  const own = useRef<HTMLInputElement | null>(null);
  useEffect(() => {
    const el = own.current;
    if (!el) return;
    el.focus({ preventScroll: true });
    // Words already in the field (a correction): the caret goes to their end.
    const end = el.value.length;
    el.setSelectionRange(end, end);
  }, [focusKey]);
  return (
    <>
      <div className="sg-row">
        {onVoice ? (
          <button type="button" className="sg-key sg-key--quiet sg-key--sq" aria-label={voiceLabel ?? s.speakAnswer} onClick={onVoice}>
            <Ico name="mic" />
          </button>
        ) : null}
        <input
          ref={own}
          className="sg-field"
          type="text"
          value={value}
          aria-label={s.field}
          placeholder={s.fieldHint}
          autoComplete="off"
          inputMode={osk ? "none" : undefined}
          enterKeyHint="send"
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing && e.keyCode !== 229) {
              e.preventDefault();
              onSend();
            }
          }}
        />
        <button type="button" className="sg-key sg-key--pri sg-key--sq" aria-label={sendLabel ?? s.send} disabled={busy || !value.trim()} onClick={onSend}>
          <Ico name="up" />
        </button>
      </div>
      {osk ? (
        <Keyboard
          lang={lang}
          onKey={(ch) => {
            // A sentence starts with a capital, as a phone keyboard would do.
            onChange(value + (value ? ch : ch.toLocaleUpperCase(lang)));
            own.current?.focus({ preventScroll: true });
          }}
          onBackspace={() => onChange([...value].slice(0, -1).join(""))}
        />
      ) : null}
    </>
  );
}

/** The T.C. keypad: flat keys on the page (no glass: there is nothing behind it to bend). */
export function Keypad({ onDigit, onErase, onGo, canGo, busy }: { onDigit: (d: string) => void; onErase: () => void; onGo: () => void; canGo: boolean; busy?: boolean }) {
  const { t } = useI18n();
  const o = t.stage.onboarding;
  return (
    <>
      {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d, n) => (
        <button key={d} type="button" className="sg-key" style={i(n)} onClick={() => onDigit(d)}>
          {d}
        </button>
      ))}
      <button type="button" className="sg-key sg-key--quiet" style={i(9)} aria-label={o.erase} onClick={onErase}>
        <Ico name="del" />
      </button>
      <button type="button" className="sg-key" style={i(10)} onClick={() => onDigit("0")}>
        0
      </button>
      <button type="button" className="sg-key sg-key--pri" style={i(11)} aria-label={o.go} disabled={!canGo || busy} onClick={onGo}>
        <Ico name="go" />
      </button>
    </>
  );
}

/** A plain key of the tray. */
export function Key({ kind, n = 0, grow, sq, wrap, children, ...rest }: { kind?: "pri" | "quiet"; n?: number; grow?: boolean; /** A square key that holds one icon. */ sq?: boolean; /** A long label may wrap. */ wrap?: boolean; children: ReactNode } & Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "className" | "style">) {
  const cls = ["sg-key", kind ? `sg-key--${kind}` : "", grow ? "sg-grow" : "", sq ? "sg-key--sq" : ""].filter(Boolean).join(" ");
  return (
    <button type="button" className={cls} style={wrap ? { ...i(n), whiteSpace: "normal" } : i(n)} {...rest}>
      {children}
    </button>
  );
}
