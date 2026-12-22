"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { FADE_MS, TIMELINES, type Phase, type Scene } from "./scene";

export type ScenePhase = Phase | "fade" | "done";

/**
 * Plays a scene's timeline (stage/scene.ts) one phase after the other. A phase that `waits` holds at its
 * start while `ready` is false (`holding`); `skip()` ends the scene at once (a tap on the stage). Under
 * reduced motion or on a weak device (`still`) the whole scene is one short fade. `onDone` is called once
 * per scene, when it ends or is skipped. A new `scene` starts from its first phase.
 */
export function useScene(scene: Scene | null, { still, ready = true, onDone }: { still: boolean; ready?: boolean; onDone?: (scene: Scene) => void }): { phase: ScenePhase | null; holding: boolean; skip: () => void } {
  const [st, setSt] = useState<{ scene: Scene | null; i: number }>({ scene, i: 0 });
  if (st.scene !== scene) setSt({ scene, i: 0 });
  const steps = scene ? TIMELINES[scene] : [];
  const end = still ? 1 : steps.length;
  const i = st.scene === scene ? st.i : 0;
  const step = scene && !still ? steps[i] : undefined;
  const holding = !!step?.waits && !ready;
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });
  const fired = useRef<Scene | null>(null);

  useEffect(() => {
    if (!scene) {
      fired.current = null;
      return;
    }
    if (i >= end) {
      if (fired.current !== scene) {
        fired.current = scene;
        done.current?.(scene);
      }
      return;
    }
    fired.current = null;
    if (holding) return;
    const ms = still ? FADE_MS : (step?.ms ?? 0);
    const id = window.setTimeout(() => setSt((s) => (s.scene === scene ? { ...s, i: s.i + 1 } : s)), ms);
    return () => window.clearTimeout(id);
  }, [scene, i, end, holding, still, step]);

  const skip = useCallback(() => setSt((s) => (s.scene ? { ...s, i: s.scene === scene ? end : s.i } : s)), [scene, end]);
  const phase: ScenePhase | null = !scene ? null : i >= end ? "done" : still ? "fade" : (step?.phase ?? "done");
  return { phase, holding, skip };
}
