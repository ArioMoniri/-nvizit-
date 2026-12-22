"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiUrl } from "@onvizit/ui/runtime";
import { api } from "@/lib/api";
import type { Lang } from "@/i18n";
import { textKey } from "./lineVideos";

/** sessionStorage: the intro line Viva already said on the T.C. screen (the stage intro then skips it). */
const SAID = "onvizit.stage.tcIntro";

export type TcIntroPhase = "waiting" | "speaking" | "done";

/** The intro line she said on the T.C. screen for this patient, if any (wiped with the booth's session storage). */
export function tcIntroSaid(): string | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage.getItem(SAID);
  } catch {
    return null;
  }
}

function markSaid(text: string): void {
  try {
    window.sessionStorage.setItem(SAID, text);
  } catch {
    // storage unavailable: the stage intro may repeat the line, which is harmless
  }
}

/**
 * The clip store's key of a line (services/inference `hashing.clip_key`): NFC, whitespace collapsed; Turkish
 * keys are sha256(text), other languages sha256("<lang>:" + text).
 */
export function introClipKey(text: string, lang: Lang): Promise<string> {
  const spoken = text.normalize("NFC").split(/\s+/).filter(Boolean).join(" ");
  return textKey(lang === "tr" ? spoken : `${lang}:${spoken}`);
}

/**
 * Viva introduces herself on the T.C. screen: `text`, her first intro line in the patient's language
 * (`hostLines(presentation, lang).intro_lines[0]`: Turkish from the settings, en/ar/ru from their signed
 * translations; none, no intro: never the Turkish line to another language), once. Its pre-rendered clip
 * (`/api/v1/clips/<clip key>.mp3`) plays when the pod has it; otherwise the line is spoken live (`POST /tts`,
 * the on-prem voice for a fixed booth text); neither, she stays silent (`done`). It waits for the patient's
 * first touch or key on the page (no autoplay before a gesture). `stop()` cuts it (the screen moved on).
 * `clip`: the address that is sounding, for her lip-synced video of that line.
 */
export function useTcIntro(text: string | null, lang: Lang, enabled: boolean): { phase: TcIntroPhase; voiced: boolean; clip: string | null; stop: () => void } {
  const [phase, setPhase] = useState<TcIntroPhase>(() => (enabled && text && tcIntroSaid() !== text ? "waiting" : "done"));
  /** Her voice is sounding (her lips move only from then on), and from which clip. */
  const [voiced, setVoiced] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const phaseRef = useRef(phase);
  useEffect(() => {
    phaseRef.current = phase;
  });
  const mounted = useRef(true);

  const stop = useCallback(() => {
    const a = audio.current;
    audio.current = null;
    if (a) {
      a.pause();
      a.removeAttribute("src");
    }
    phaseRef.current = "done";
    setPhase("done");
  }, []);

  useEffect(() => {
    if (phase !== "waiting" || !text) return;
    const start = () => {
      window.removeEventListener("pointerdown", start, true);
      window.removeEventListener("keydown", start, true);
      if (!mounted.current || phaseRef.current !== "waiting") return;
      phaseRef.current = "speaking";
      setPhase("speaking");
      markSaid(text);
      const done = () => {
        phaseRef.current = "done";
        if (mounted.current) setPhase("done");
      };
      const live = () => phaseRef.current === "speaking" && mounted.current;
      /** Plays one address; `onFail` when it cannot. */
      const play = (url: string, onFail: () => void) => {
        if (!live()) return;
        const a = new Audio(url);
        audio.current = a;
        let failed = false;
        const fail = () => {
          if (failed || audio.current !== a) return;
          failed = true;
          onFail();
        };
        a.addEventListener("playing", () => mounted.current && audio.current === a && setVoiced(url));
        a.addEventListener("ended", () => audio.current === a && done());
        a.addEventListener("error", fail);
        void (a.play() as Promise<void> | undefined)?.catch(fail);
      };
      /** No rendered clip here: the line spoken live in its language, or silence. */
      const spoken = () => {
        if (!live()) return;
        api.tts(text, lang).then(
          (r) => play(r.clip_url, done),
          () => done(),
        );
      };
      if (typeof Audio === "undefined") return done();
      if (typeof crypto === "undefined" || !crypto.subtle) return spoken();
      introClipKey(text, lang).then((key) => play(apiUrl(`/api/v1/clips/${key}.mp3`), spoken), spoken);
    };
    window.addEventListener("pointerdown", start, true);
    window.addEventListener("keydown", start, true);
    return () => {
      window.removeEventListener("pointerdown", start, true);
      window.removeEventListener("keydown", start, true);
    };
  }, [phase, text, lang]);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      audio.current?.pause();
      audio.current = null;
    };
  }, []);
  const sounding = phase === "speaking" ? voiced : null;
  return { phase, voiced: !!sounding, clip: sounding, stop };
}
