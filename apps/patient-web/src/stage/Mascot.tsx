"use client";
import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { followVoice, keyOf, offerLips, onVoiceElement, voiceElement } from "@/lib/voiceClock";
import { LINE_VIDEO_BASE } from "./lineVideos";
import { loopEnd, SEAM_MS, SEAM_OUT_MS, seamStart, SWITCH_MS, UNDER_MS } from "./loopSeam";
import { MANIFEST, MOUTHS, penGate, type ClipInfo, type Frame } from "./mascot";
import { MouthLayer } from "./MouthLayer";

type Pitched = HTMLVideoElement & { webkitPreservesPitch?: boolean };
type Vfc = HTMLVideoElement & {
  requestVideoFrameCallback?: (cb: (now: number, meta: { mediaTime: number }) => void) => number;
  cancelVideoFrameCallback?: (id: number) => void;
};

/** Once, at the next frame of the element really on screen (the next animation frame where that is unknown). */
function nextFrame(v: Vfc, fn: () => void): () => void {
  if (typeof v.requestVideoFrameCallback === "function") {
    const id = v.requestVideoFrameCallback(() => fn());
    return () => v.cancelVideoFrameCallback?.(id);
  }
  const id = requestAnimationFrame(() => fn());
  return () => cancelAnimationFrame(id);
}

/** On every frame the element presents, with its media time (each animation frame, with `currentTime`, where unknown). */
function everyFrame(v: Vfc, fn: (t: number) => void): () => void {
  let stop = false;
  let id = 0;
  if (typeof v.requestVideoFrameCallback === "function") {
    const tick = (_: number, meta: { mediaTime: number }) => {
      if (stop) return;
      fn(meta.mediaTime);
      id = v.requestVideoFrameCallback!(tick);
    };
    id = v.requestVideoFrameCallback(tick);
    return () => {
      stop = true;
      v.cancelVideoFrameCallback?.(id);
    };
  }
  const tick = () => {
    if (stop) return;
    fn(v.currentTime);
    id = requestAnimationFrame(tick);
  };
  id = requestAnimationFrame(tick);
  return () => {
    stop = true;
    cancelAnimationFrame(id);
  };
}

const start = (v: HTMLVideoElement) => void (v.play() as Promise<void> | undefined)?.catch?.(() => undefined);

/**
 * A line video put on its first frame, decoded and presented (its frame callback; where there is none, or it
 * never comes for a hidden element, the seek and a frame after it): resolves then. Never plays it.
 */
function warm(v: Vfc | null): Promise<void> {
  return new Promise((done) => {
    if (!v || v.error) return done();
    let over = false;
    const finish = () => {
      if (over) return;
      over = true;
      v.removeEventListener("seeked", seeked);
      v.removeEventListener("loadeddata", load);
      done();
    };
    const seeked = () => {
      if (typeof v.requestVideoFrameCallback === "function") v.requestVideoFrameCallback(() => finish());
      requestAnimationFrame(() => requestAnimationFrame(finish));
    };
    const load = () => {
      v.addEventListener("seeked", seeked, { once: true });
      try {
        v.currentTime = 0;
      } catch {
        finish();
      }
    };
    if (!v.paused && v.currentTime > 0) return done();
    // Already on its first frame, decoded: no seek (a seek of a ready element slows its start in WebKit).
    if (v.readyState >= 2 && v.currentTime === 0) return void requestAnimationFrame(() => finish());
    if (v.readyState >= 2) load();
    else v.addEventListener("loadeddata", load, { once: true });
  });
}

/** A lip-synced line video (it follows the voice's clock), as opposed to one of her own clips. */
const isLine = (src: string | null | undefined): boolean => !!src && src.startsWith(`${LINE_VIDEO_BASE}/`);

/** A clip framed differently is brought to the common framing (its own scale and offset from the manifest). */
function fitOf(src: string): CSSProperties {
  const fit = Object.values(MANIFEST.clips).find((c) => c?.file === src)?.fit;
  return fit
    ? {
        transformOrigin: "0 0",
        transform: `translate(${fit[1] * 100}%, ${fit[2] * 100}%) scale(${fit[0]})`,
      }
    : {};
}

/**
 * The host (or her colleague) in the page: the still image, and over it the clip the state machine names.
 * Composited as in the design: the clip's white background multiplies into the page, so there is no box.
 * A new clip goes on top and the one before leaves only once the new one has painted, so she is never
 * blank; a clip that fails to load is reported and the still stays: never a broken video. Mascot clips
 * carry no voice; the only sound here is the pen, heard only while her hand writes.
 */
export function Mascot({
  frame,
  className,
  preload = [],
  onEnded,
  onWrapped,
  onFailed,
  onLate,
  eyes,
  onHeld,
}: {
  frame: Frame;
  className: string;
  /** The T.C. screen's privacy gesture in progress (stage/eyes.ts), reported as `data-eyes`. */
  eyes?: string;
  /** Clips loaded ahead of their first use, so a change of state never waits for the network. */
  preload?: readonly string[];
  onEnded?: () => void;
  onWrapped?: () => void;
  onFailed?: (clip: string) => void;
  /** A line video that could not follow its voice in time: the voice-driven mouth says this line. */
  onLate?: (src: string) => void;
  /** A line video's voice stalled (`on`: it is taken off meanwhile, no frozen mouth) or plays again. */
  onHeld?: (src: string, on: boolean) => void;
}) {
  // Every clip asked for so far keeps its element (preloaded, instant to return to).
  const [srcs, setSrcs] = useState<string[]>(() => [...new Set([...(frame.src ? [frame.src] : []), ...(frame.src ? preload : [])])]);
  /** Clips that would not load here: the still stands in, whatever the caller does with the report. */
  const [broken, setBroken] = useState<readonly string[]>([]);
  // Clips asked for later (the turn's line videos) get their element now, so a line video has loaded by the
  // time its voice starts.
  const ahead = frame.src ? preload.filter((s) => s !== frame.src && !srcs.includes(s) && !broken.includes(s)) : [];
  const current = frame.src && !srcs.includes(frame.src) && !broken.includes(frame.src) ? [frame.src] : [];
  if (current.length + ahead.length > 0) setSrcs([...srcs, ...current, ...ahead]);
  const [painted, setPaintedNow] = useState<string | null>(null);
  const paintedRef = useRef<string | null>(null);
  useEffect(() => {
    paintedRef.current = painted;
  });
  /** With reduced motion a loop holds its first frame: a still of the pose, never a loop. */
  const reduced = usePrefersReducedMotion();
  /** The same, read at once for what plays (the hook only learns it after the first render: a loop would start for a frame). */
  const stillLoops = useCallback(() => reduced || (typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches), [reduced]);
  /** The clip painted before: it stays up under the new one until the new one has faded in (no see-through moment). */
  const [under, setUnder] = useState<string | null>(null);
  const setPainted = useCallback((next: string | null | ((p: string | null) => string | null)) => {
    setPaintedNow((p) => {
      const n = typeof next === "function" ? next(p) : next;
      if (n !== p) setUnder(p);
      return n;
    });
  }, []);
  useEffect(() => {
    if (!under) return;
    // Released when the new clip's fade is over (its transitionend); the timer only where that never comes.
    const id = window.setTimeout(() => setUnder(null), UNDER_MS * 3);
    return () => window.clearTimeout(id);
  }, [under, painted]);
  const host = useRef<HTMLDivElement>(null);
  /** The clip elements as they are in the page now, by address. */
  const videos = useCallback((): [string, HTMLVideoElement][] => [...(host.current?.querySelectorAll<HTMLVideoElement>("video[data-src]") ?? [])].map((v) => [v.dataset.src ?? "", v]), []);
  const video = useCallback((src: string | null) => (src ? (videos().find(([s]) => s === src)?.[1] ?? null) : null), [videos]);
  const last = useRef(0);
  const cb = useRef({ onEnded, onWrapped, onFailed, onLate, onHeld });
  useEffect(() => {
    cb.current = { onEnded, onWrapped, onFailed, onLate, onHeld };
  });
  /** Chromium refuses sound before a gesture: she then plays silently and the first touch gives the pen back. */
  const audible = useRef(true);
  const frameRef = useRef(frame);
  useEffect(() => {
    frameRef.current = frame;
  });

  const info = useCallback((src: string): ClipInfo | null => Object.values(MANIFEST.clips).find((c) => c.file === src) ?? null, []);

  useEffect(() => {
    const unlock = () => {
      audible.current = true;
      const f = frameRef.current;
      const v = video(f.src);
      if (v && f.volume > 0) v.muted = false;
    };
    window.addEventListener("pointerdown", unlock, true);
    window.addEventListener("keydown", unlock, true);
    return () => {
      window.removeEventListener("pointerdown", unlock, true);
      window.removeEventListener("keydown", unlock, true);
    };
  }, [video]);

  /** The second element of each looping clip asked for so far (the loop's seam, stage/loopSeam.ts). */
  const [twins, setTwins] = useState<readonly string[]>([]);
  const loops = !!frame.src && !isLine(frame.src) && frame.loop && !!info(frame.src)?.loop;
  if (loops && frame.src && srcs.includes(frame.src) && !twins.includes(frame.src) && !reduced) setTwins([...twins, frame.src]);
  const twin = useCallback((src: string) => host.current?.querySelector<HTMLVideoElement>(`video[data-twin="${CSS.escape(src)}"]`) ?? null, []);
  /** The seam in progress: cancelling it fades the twin out under whatever comes next. */
  const seam = useRef<{ src: string; cancel: () => void } | null>(null);
  /**
   * Each seek of a clip element, counted: a frame callback asked for before the latest seek (one left pending
   * while the clip was paused, say) would fire on the stale frame and fade the clip in mid-seek.
   */
  const seeks = useRef(new Map<string, number>());
  const seekTo = useCallback((src: string, v: HTMLVideoElement, at: number) => {
    seeks.current.set(src, (seeks.current.get(src) ?? 0) + 1);
    try {
      v.currentTime = at;
    } catch {
      // not seekable yet: it starts from the beginning
    }
  }, []);
  /**
   * The clip counts as painted once a frame of it is really on screen (a "playing" event can come before
   * the first frame is composited; the clip's white would then show the page through her for a moment).
   */
  const paint = useCallback(
    (
      src: string,
      v: HTMLVideoElement & {
        requestVideoFrameCallback?: (cb: () => void) => number;
      },
    ) => {
      // Not before the seek to where the clip starts is done: the frame on show would be where it last stopped.
      if (src !== frameRef.current.src || v.seeking) return;
      const n = seeks.current.get(src) ?? 0;
      const ok = () => src === frameRef.current.src && !v.seeking && n === (seeks.current.get(src) ?? 0);
      if (typeof v.requestVideoFrameCallback === "function") v.requestVideoFrameCallback(() => ok() && setPainted(src));
      else setPainted(src);
    },
    [setPainted],
  );

  /** What the last run of the effect below played, so a change of rate alone does not start the clip again. */
  const playedRef = useRef<{ src: string | null; state: string }>({
    src: null,
    state: "",
  });

  /**
   * Into the clip `src` at `at` (seconds) without a step: its twin starts there, fades in over the frames
   * now showing, then `v` takes over at the twin's time and the twin fades out. Where the twin is not
   * ready, a wrap goes there at once (the step the browser's own loop would make), and a new state in the
   * same clip simply goes on where it is.
   */
  const crossInto = useCallback(
    (src: string, v: Vfc, at: number, wrapped: boolean) => {
      seam.current?.cancel();
      const t = twin(src) as Vfc | null;
      const jump = () => {
        v.currentTime = at;
        last.current = at;
        if (wrapped) cb.current.onWrapped?.();
        start(v);
      };
      if (!t || t.readyState < 2) return wrapped ? jump() : undefined;
      const offs: (() => void)[] = [];
      let timer = 0;
      const off = () => {
        for (const f of offs.splice(0)) f();
        window.clearTimeout(timer);
      };
      const hide = (ms: number) => {
        t.style.transition = `opacity ${ms}ms linear`;
        t.style.opacity = "0";
        timer = window.setTimeout(() => {
          t.pause();
          const loop = info(src)?.loop;
          if (loop) t.currentTime = loop[0];
        }, ms + 20);
      };
      const handOver = () => {
        // The twin shows what `v` will show: `v` goes to its time, and the twin leaves once `v` has painted it.
        v.currentTime = t.currentTime;
        last.current = t.currentTime;
        if (wrapped) cb.current.onWrapped?.();
        start(v);
        const seeked = () =>
          offs.push(
            nextFrame(v, () => {
              hide(SEAM_OUT_MS);
              // Over once the twin is out (a frame reported late from before the wrap starts no second seam).
              offs.push(() => undefined);
              window.setTimeout(() => seam.current?.src === src && seam.current.cancel === cancel && (seam.current = null), SEAM_OUT_MS + 40);
            }),
          );
        v.addEventListener("seeked", seeked, { once: true });
        offs.push(() => v.removeEventListener("seeked", seeked));
      };
      const fadeIn = () => {
        t.playbackRate = v.playbackRate;
        start(t);
        offs.push(
          nextFrame(t, () => {
            t.style.transition = `opacity ${SEAM_MS}ms linear`;
            t.style.opacity = "1";
            timer = window.setTimeout(handOver, SEAM_MS);
          }),
        );
      };
      const cancel = () => {
        off();
        seam.current = null;
        hide(SWITCH_MS);
      };
      seam.current = { src, cancel };
      if (Math.abs(t.currentTime - at) < 0.02) return fadeIn();
      t.addEventListener("seeked", fadeIn, { once: true });
      offs.push(() => t.removeEventListener("seeked", fadeIn));
      t.currentTime = at;
    },
    [info, twin],
  );

  useEffect(() => {
    const { src } = frame;
    // Whatever she was doing stops sounding at once (owner decision 11).
    for (const [s, v] of videos()) {
      if (s !== src) v.muted = true;
    }
    const v = video(src) as (Pitched & Vfc) | null;
    const before = playedRef.current;
    playedRef.current = { src, state: frame.state };
    if (!v || !src) return;
    // Asked for and not painted yet: hidden at once before anything moves in it. A clip left a moment ago may
    // still be fading out (a change of its transition does not stop that fade): ended here, it is at 0 now, and
    // its seek is not seen; it fades in from 0 once it has painted.
    if (src !== paintedRef.current) for (const a of v.getAnimations?.() ?? []) a.cancel();
    const meta = info(src);
    // Her own loops are looped here (the seam above), never by the browser: its wrap is a visible step.
    const seamed = frame.loop && !isLine(src) && !!meta?.loop;
    v.loop = frame.loop && !seamed;
    v.playbackRate = frame.rate;
    v.preservesPitch = true;
    v.webkitPreservesPitch = true;
    const sound = frame.volume > 0;
    v.muted = !sound || !audible.current;
    // The clip already playing asked for again: a change of rate or sound goes on where it is; a new state in
    // the same clip (a new look-up) goes back to its start through the seam on screen, never with a jump, and
    // one that comes while the clip is still fading in (two states in a row) goes on with that start.
    const held = stillLoops();
    const showing = seamed && !held && !v.paused;
    if (showing) {
      // Already playing from (near) where it should start: left alone. Elsewhere, and asked for anew: on screen
      // through the seam, not yet on screen with a seek.
      const anew = before.src !== src || before.state !== frame.state;
      if (anew && Math.abs(v.currentTime - frame.from) > 0.5) {
        if (src === paintedRef.current) crossInto(src, v, frame.from, false);
        else {
          seekTo(src, v, frame.from);
          last.current = frame.from;
        }
      }
    } else {
      seam.current?.cancel();
      seekTo(src, v, frame.from);
      last.current = frame.from;
    }
    v.volume = sound && meta ? frame.volume * penGate(meta, v.currentTime) : 0;
    if (isLine(src)) {
      // The lips follow the voice (lib/voiceClock): started when it is heard, on its time, never ahead.
      let stop: (() => void) | null = null;
      const follow = () => {
        stop?.();
        const voice = voiceElement();
        stop = voice ? followVoice(v, voice, () => cb.current.onLate?.(src), (on) => cb.current.onHeld?.(src, on)) : null;
        if (!voice) start(v);
      };
      follow();
      const off = onVoiceElement(follow);
      // The voice is over: so is the line video, even if it is longer or was cut (never its last frame left
      // standing with an open mouth): her rest pose, mouth closed, takes over.
      const voice = voiceElement();
      const over = () => frameRef.current.src === src && cb.current.onEnded?.();
      voice?.addEventListener("ended", over);
      return () => {
        off();
        stop?.();
        voice?.removeEventListener("ended", over);
      };
    }
    if (seamed && held) {
      // Reduced motion: the loop's first frame, held (the seek above paints it).
      v.pause();
      return;
    }
    if (!showing) {
      const started = v.play() as Promise<void> | undefined;
      if (started && typeof started.catch === "function") {
        started.catch(() => {
          if (!sound) return;
          audible.current = false;
          v.muted = true;
          start(v);
        });
      }
    }
    // A clip that goes on playing sends no new "playing" or "seeked": it is painted from here.
    if (v.readyState >= 2) paint(src, v);
    if (!seamed || !meta?.loop) return;
    const [from] = meta.loop;
    const watch = everyFrame(v, (t) => {
      if (seam.current?.src === src || v.seeking) return;
      // The element's own time as well: a frame reported from before a seek is not the clip's end.
      const at = seamStart(loopEnd(meta.loop!, v.duration), v.playbackRate, from);
      if (t >= at && v.currentTime >= at) crossInto(src, v, from, true);
    });
    return () => {
      watch();
      if (seam.current?.src === src) seam.current.cancel();
    };
    // One run per change of what she does (never per render: a clip restarted on every render would
    // stand still, or show nothing at all). The state is in the key on purpose: the same clip asked
    // again (a new look-up) starts again.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the frame's own fields are the key
  }, [frame.src, frame.state, frame.loop, frame.rate, frame.from, frame.volume, info, video, videos, stillLoops, crossInto, seekTo, paint]);

  // Each line video held here offers its warm-up to the voice (lib/voiceClock): before its clip plays, it is put on
  // its first frame and that frame is shown, so the lips can start with the voice, not a frame or two after it.
  const lineSrcs = srcs.filter(isLine).join("\n");
  useEffect(() => {
    const offs = lineSrcs
      .split("\n")
      .filter(Boolean)
      .map((src) => {
        const key = keyOf(src);
        return key ? offerLips(key, () => warm(video(src))) : () => undefined;
      });
    return () => offs.forEach((off) => off());
  }, [lineSrcs, video]);

  // Pause what is covered once the new clip has painted.
  useEffect(() => {
    for (const [s, v] of videos()) if (s !== frame.src && s !== painted && s !== under) v.pause();
  }, [painted, under, frame.src, videos]);

  const onTime = (src: string, v: HTMLVideoElement) => {
    const f = frameRef.current;
    if (src !== f.src) return;
    // The browser's own loop (a clip not in the manifest): a wrap shows as time going back.
    if (f.loop && v.loop && v.currentTime < last.current - 1) cb.current.onWrapped?.();
    // A reaction cut from a longer clip stops where the manifest says, and counts as ended.
    if (!f.loop && f.to !== undefined && v.currentTime >= f.to && !v.paused) {
      v.pause();
      cb.current.onEnded?.();
    }
    last.current = v.currentTime;
    const meta = info(src);
    if (meta?.sound) v.volume = Math.min(1, Math.max(0, f.volume * penGate(meta, v.currentTime)));
  };

  // The clip under the new one, unless it is asked for again: then it fades in anew like any other.
  const shownUnder = under !== frame.src ? under : null;
  // The still shows until a clip has painted; the clip painted last stays up while the next one loads.
  const still = !frame.src || painted === null || broken.includes(frame.src);
  // Only over her rest pose (her still): never over another clip or another still.
  const mouth = frame.mouth && frame.src === null ? MOUTHS[frame.mouth] : undefined;
  // Her mouth's place follows the clip it is laid over; over her still it stays where the track's first frame is.
  const mouthSrc = frame.src;
  const mouthBase = useCallback(() => video(mouthSrc), [video, mouthSrc]);
  const talks = !!frame.talking && (frame.src === null || (!still && painted === frame.src));
  return (
    <div ref={host} className={`sg-actor ${className}`} aria-hidden="true" data-rest={frame.src === null ? "" : undefined} data-mascot={frame.state} data-eyes={eyes} data-clip={still && frame.src && broken.includes(frame.src) ? "still" : (frame.clip ?? "still")}>
      {/* back to her still: it is whole at once under the clip, which fades out over it (no see-through moment) */}
      {/* eslint-disable-next-line @next/next/no-img-element -- a bundled still, composited with the clips */}
      <img className={still ? "is-on" : ""} src={frame.still} alt="" draggable={false} style={still ? { transition: "none" } : undefined} />
      {frame.detail ? (
        // eslint-disable-next-line @next/next/no-img-element -- a bundled still, composited with the clips
        <img
          className="sg-detail"
          src={frame.detail.src}
          alt=""
          draggable={false}
          style={{
            left: `${frame.detail.box[0] * 100}%`,
            top: `${frame.detail.box[1] * 100}%`,
            width: `${frame.detail.box[2] * 100}%`,
            height: `${frame.detail.box[3] * 100}%`,
          }}
        />
      ) : null}
      {mouth ? <MouthLayer track={mouth} base={mouthBase} on={talks} /> : null}
      {srcs.map((src) => (
        <video
          key={src}
          data-src={src}
          className={!still && src === painted ? "is-on" : !still && src === shownUnder ? "is-on is-under" : ""}
          src={src}
          playsInline
          muted
          preload="auto"
          disablePictureInPicture
          // The clip asked for and not painted yet is hidden at once (a clip left a moment ago may still be fading
          // out: it would show its seek on top); it then fades in over the one before, which stays whole.
          style={{
            zIndex: src === frame.src ? 2 : 1,
            transition: `opacity ${src === shownUnder || (src === frame.src && src !== painted) ? 0 : SWITCH_MS}ms linear`,
            ...fitOf(src),
          }}
          onPlaying={(e) => paint(src, e.currentTarget)}
          onTransitionEnd={(e) => e.propertyName === "opacity" && src === painted && getComputedStyle(e.currentTarget).opacity === "1" && setUnder(null)}
          // A seek counts as painted only once the clip has a frame to show.
          onSeeked={(e) => e.currentTarget.readyState >= 2 && paint(src, e.currentTarget)}
          onLoadedData={(e) => paint(src, e.currentTarget)}
          onTimeUpdate={(e) => onTime(src, e.currentTarget)}
          onEnded={(e) => {
            if (src !== frameRef.current.src) return;
            const loop = frameRef.current.loop ? info(src)?.loop : undefined;
            // A seamed loop that reached its end before its twin could take over (not loaded yet): it wraps here.
            if (!loop) return cb.current.onEnded?.();
            if (stillLoops()) return;
            e.currentTarget.currentTime = loop[0];
            last.current = loop[0];
            cb.current.onWrapped?.();
            start(e.currentTarget);
          }}
          onError={() => {
            cb.current.onFailed?.(Object.entries(MANIFEST.clips).find(([, c]) => c.file === src)?.[0] ?? src);
            setBroken((list) => (list.includes(src) ? list : [...list, src]));
            setSrcs((list) => list.filter((s) => s !== src));
            setPainted((p) => (p === src ? null : p));
          }}
        />
      ))}
      {/* the seam of each loop: the same clip, ready at the loop's start, shown only while it fades over the wrap */}
      {twins
        .filter((src) => srcs.includes(src) && !reduced)
        .map((src) => (
          <video
            key={`${src}#seam`}
            data-twin={src}
            className="sg-seam"
            src={src}
            playsInline
            muted
            preload="auto"
            disablePictureInPicture
            style={{
              zIndex: src === frame.src && !still ? 3 : 0,
              opacity: 0,
              ...fitOf(src),
            }}
            onLoadedData={(e) => {
              const loop = info(src)?.loop;
              if (loop && e.currentTarget.paused) e.currentTarget.currentTime = loop[0];
            }}
          />
        ))}
    </div>
  );
}
