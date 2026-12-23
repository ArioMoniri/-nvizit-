"use client";
import { useCallback, useEffect, useReducer, useRef } from "react";
import { EYES_RETURN_MS, eyesReducer, type EyesPhase } from "./eyes";

/**
 * Drives Viva's privacy gesture on the T.C. screen (stage/eyes.ts). `press(complete)` on every keypad key:
 * she covers her eyes on the first one and holds while keys keep coming; she looks back `EYES_RETURN_MS`
 * after the last key, at once when the number is complete, and when the screen stops being the number
 * entry (`active` false). `instant` (reduced motion, clips off or broken) swaps the pose without the turn.
 * Never touches input: the keypad handles its own keys whatever she does.
 */
export function useEyes({ active, instant }: { active: boolean; instant: boolean }): { phase: EyesPhase; press: (complete: boolean) => void; ended: () => void } {
  const [phase, dispatch] = useReducer(eyesReducer, "open");
  const timer = useRef<number | null>(null);
  const inst = useRef(instant);
  useEffect(() => {
    inst.current = instant;
  });
  const clear = () => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
  };
  const release = useCallback(() => {
    clear();
    dispatch({ type: "release", instant: inst.current });
  }, []);

  const press = useCallback(
    (complete: boolean) => {
      if (!active) return;
      if (complete) {
        release();
        return;
      }
      dispatch({ type: "press", instant: inst.current });
      clear();
      timer.current = window.setTimeout(release, EYES_RETURN_MS);
    },
    [active, release],
  );

  // The number sent, the screen changed, or the component left: she faces the patient again.
  useEffect(() => {
    if (!active) release();
  }, [active, release]);
  useEffect(() => clear, []);

  const ended = useCallback(() => dispatch({ type: "ended" }), []);
  return { phase, press, ended };
}
