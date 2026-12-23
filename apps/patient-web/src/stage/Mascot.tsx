"use client";
import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { followVoice, onVoiceElement, voiceElement } from "@/lib/voiceClock";
import { LINE_VIDEO_BASE } from "./lineVideos";
import { MANIFEST, MOUTHS, penGate, type ClipInfo, type Frame } from "./mascot";
import { MouthLayer } from "./MouthLayer";

type Pitched = HTMLVideoElement & { webkitPreservesPitch?: boolean };

/** The loops a talking mouth is laid over (stage/MouthLayer.tsx). */
const MOUTH_BASES: ReadonlySet<string> = new Set(Object.keys(MOUTHS).map((k) => MANIFEST.clips[k as keyof typeof MANIFEST.clips]?.file).filter((f): f is string => !!f));

/** A lip-synced line video (it follows the voice's clock), as opposed to one of her own clips. */
const isLine = (src: string | null | undefined): boolean => !!src && src.startsWith(`${LINE_VIDEO_BASE}/`);

/** A clip framed differently is brought to the common framing (its own scale and offset from the manifest). */
function fitOf(src: string): CSSProperties {
  const fit = Object.values(MANIFEST.clips).find((c) => c?.file === src)?.fit;
  return fit ? { transformOrigin: "0 0", transform: `translate(${fit[1] * 100}%, ${fit[2] * 100}%) scale(${fit[0]})` } : {};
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
  onHeld,
}: {
  frame: Frame;
  className: string;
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
    const id = window.setTimeout(() => setUnder(null), 260);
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
  /** The frame before this one: a loop that goes on under her talking mouth (or back) is not restarted. */
  const prevFrame = useRef<Frame | null>(null);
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

  useEffect(() => {
    const { src } = frame;
    // Whatever she was doing stops sounding at once (owner decision 11).
    for (const [s, v] of videos()) {
      if (s !== src) v.muted = true;
    }
    const v = video(src) as Pitched | null;
    if (!v || !src) return;
    v.loop = frame.loop;
    v.playbackRate = frame.rate;
    v.preservesPitch = true;
    v.webkitPreservesPitch = true;
    const sound = frame.volume > 0;
    v.muted = !sound || !audible.current;
    const meta = info(src);
    const before = prevFrame.current;
    prevFrame.current = frame;
    // Her talking mouth is laid over the loop she was in (and taken off it again): the loop goes on.
    const goesOn = frame.loop && !v.paused && (!!frame.mouth || (before?.src === src && !!before.mouth));
    if (!goesOn) {
      try {
        v.currentTime = frame.from;
      } catch {
        // not seekable yet: it starts from the beginning
      }
      last.current = frame.from;
    }
    v.volume = sound && meta ? frame.volume * penGate(meta, frame.from) : 0;
    if (isLine(src)) {
      // The lips follow the voice (lib/voiceClock): started when it is heard, on its time, never ahead.
      let stop: (() => void) | null = null;
      const follow = () => {
        stop?.();
        const voice = voiceElement();
        stop = voice ? followVoice(v, voice, () => cb.current.onLate?.(src), (on) => cb.current.onHeld?.(src, on)) : null;
        if (!voice) void (v.play() as Promise<void> | undefined)?.catch(() => undefined);
      };
      follow();
      const off = onVoiceElement(follow);
      // The voice is over: so is the line video, even if it is longer or was cut (never its last frame left
      // standing with an open mouth): her idle face, mouth closed, takes over.
      const voice = voiceElement();
      const over = () => frameRef.current.src === src && cb.current.onEnded?.();
      voice?.addEventListener("ended", over);
      return () => {
        off();
        stop?.();
        voice?.removeEventListener("ended", over);
      };
    }
    // A loop that was kept running under the others (her talking mouth's base) fires no "playing" again: it
    // counts as painted at its next frame.
    if (!v.paused && v.readyState >= 2) {
      const rv = v as HTMLVideoElement & { requestVideoFrameCallback?: (cb: () => void) => number };
      if (typeof rv.requestVideoFrameCallback === "function") rv.requestVideoFrameCallback(() => src === frameRef.current.src && setPainted(src));
      else setPainted(src);
    }
    const started = v.play() as Promise<void> | undefined;
    if (started && typeof started.catch === "function") {
      started.catch(() => {
        if (!sound) return;
        audible.current = false;
        v.muted = true;
        void (v.play() as Promise<void> | undefined)?.catch(() => undefined);
      });
    }
    // One run per change of what she does (never per render: a clip restarted on every render would
    // stand still, or show nothing at all). The state is in the key on purpose: the same clip asked
    // again (a new look-up) starts again.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the frame's own fields are the key
  }, [frame.src, frame.state, frame.loop, frame.rate, frame.from, frame.volume, frame.mouth, info, video, videos]);

  // Pause what is covered once the new clip has painted; the loop her talking mouth is laid over keeps running
  // under the others, so a line without a lip-synced video shows her mouth from its first sound (no wait for
  // that loop to start again and paint).
  useEffect(() => {
    for (const [s, v] of videos()) {
      if (s === frame.src || s === painted || s === under) continue;
      // (Not while a line video plays: its decoder keeps the CPU.)
      if (MOUTH_BASES.has(s) && !isLine(frame.src)) {
        v.loop = true;
        if (v.paused) void (v.play() as Promise<void> | undefined)?.catch(() => undefined);
      } else v.pause();
    }
  }, [painted, under, frame.src, videos]);

  /**
   * The clip counts as painted once a frame of it is really on screen (a "playing" event can come before
   * the first frame is composited; the clip's white would then show the page through her for a moment).
   */
  const paint = (src: string, v: HTMLVideoElement & { requestVideoFrameCallback?: (cb: () => void) => number }) => {
    if (src !== frameRef.current.src) return;
    if (typeof v.requestVideoFrameCallback === "function") v.requestVideoFrameCallback(() => src === frameRef.current.src && setPainted(src));
    else setPainted(src);
  };

  const onTime = (src: string, v: HTMLVideoElement) => {
    const f = frameRef.current;
    if (src !== f.src) return;
    if (f.loop && v.currentTime < last.current - 1) cb.current.onWrapped?.();
    // A reaction cut from a longer clip stops where the manifest says, and counts as ended.
    if (!f.loop && f.to !== undefined && v.currentTime >= f.to && !v.paused) {
      v.pause();
      cb.current.onEnded?.();
    }
    last.current = v.currentTime;
    const meta = info(src);
    if (meta?.sound) v.volume = Math.min(1, Math.max(0, f.volume * penGate(meta, v.currentTime)));
  };

  // The still shows until a clip has painted; the clip painted last stays up while the next one loads.
  const still = !frame.src || painted === null || broken.includes(frame.src);
  const mouth = frame.mouth ? MOUTHS[frame.mouth] : undefined;
  const mouthSrc = frame.src;
  const mouthBase = useCallback(() => video(mouthSrc), [video, mouthSrc]);
  return (
    <div ref={host} className={`sg-actor ${className}`} aria-hidden="true" data-mascot={frame.state} data-clip={still && frame.src && broken.includes(frame.src) ? "still" : (frame.clip ?? "still")}>
      {/* eslint-disable-next-line @next/next/no-img-element -- a bundled still, composited with the clips */}
      <img className={still ? "is-on" : ""} src={frame.still} alt="" draggable={false} />
      {frame.detail ? (
        // eslint-disable-next-line @next/next/no-img-element -- a bundled still, composited with the clips
        <img
          className="sg-detail"
          src={frame.detail.src}
          alt=""
          draggable={false}
          style={{ left: `${frame.detail.box[0] * 100}%`, top: `${frame.detail.box[1] * 100}%`, width: `${frame.detail.box[2] * 100}%`, height: `${frame.detail.box[3] * 100}%` }}
        />
      ) : null}
      {mouth ? <MouthLayer track={mouth} base={mouthBase} on={!still && painted === frame.src} /> : null}
      {srcs.map((src) => (
        <video
          key={src}
          data-src={src}
          className={!still && src === painted ? "is-on" : !still && src === under ? "is-on is-under" : ""}
          src={src}
          playsInline
          muted
          preload="auto"
          disablePictureInPicture
          style={{ zIndex: src === frame.src ? 2 : 1, ...fitOf(src) }}
          onPlaying={(e) => paint(src, e.currentTarget)}
          // A seek counts as painted only once the clip has a frame to show.
          onSeeked={(e) => e.currentTarget.readyState >= 2 && paint(src, e.currentTarget)}
          onLoadedData={(e) => paint(src, e.currentTarget)}
          onTimeUpdate={(e) => onTime(src, e.currentTarget)}
          onEnded={() => src === frameRef.current.src && cb.current.onEnded?.()}
          onError={() => {
            cb.current.onFailed?.(Object.entries(MANIFEST.clips).find(([, c]) => c.file === src)?.[0] ?? src);
            setBroken((list) => (list.includes(src) ? list : [...list, src]));
            setSrcs((list) => list.filter((s) => s !== src));
            setPainted((p) => (p === src ? null : p));
          }}
        />
      ))}
    </div>
  );
}
