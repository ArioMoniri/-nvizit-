"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiUrl } from "@onvizit/ui/runtime";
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
 * Viva introduces herself on the T.C. screen: `text` (her first signed intro line, `host.intro_lines[0]`) in
 * its pre-rendered voice clip (`/api/v1/clips/<sha256 of the text>.mp3`, the clip store's key), once. It
 * waits for the patient's first touch or key on the page (no autoplay before a gesture); a clip that is
 * missing or refused leaves her silent (`done` at once). `stop()` cuts it (the screen moved on). Nothing is
 * sent anywhere: the text is a fixed, signed line.
 */
export function useTcIntro(text: string | null, enabled: boolean): { phase: TcIntroPhase; voiced: boolean; stop: () => void } {
  const [phase, setPhase] = useState<TcIntroPhase>(() => (enabled && text && tcIntroSaid() !== text ? "waiting" : "done"));
  /** Her voice is sounding (her lips move only from then on). */
  const [voiced, setVoiced] = useState(false);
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
      const fail = () => {
        phaseRef.current = "done";
        if (mounted.current) setPhase("done");
      };
      if (typeof crypto === "undefined" || !crypto.subtle || typeof Audio === "undefined") return fail();
      void textKey(text).then((key) => {
        if (!mounted.current || phaseRef.current !== "speaking") return;
        const a = new Audio(apiUrl(`/api/v1/clips/${key}.mp3`));
        audio.current = a;
        a.addEventListener("playing", () => mounted.current && setVoiced(true));
        a.addEventListener("ended", fail);
        a.addEventListener("error", fail);
        void (a.play() as Promise<void> | undefined)?.catch(fail);
      }, fail);
    };
    window.addEventListener("pointerdown", start, true);
    window.addEventListener("keydown", start, true);
    return () => {
      window.removeEventListener("pointerdown", start, true);
      window.removeEventListener("keydown", start, true);
    };
  }, [phase, text]);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      audio.current?.pause();
      audio.current = null;
    };
  }, []);
  return { phase, voiced: voiced && phase === "speaking", stop };
}
