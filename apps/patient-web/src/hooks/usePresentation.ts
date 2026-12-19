"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { DEFAULT_PRESENTATION, type Presentation } from "@/lib/presentation";

/**
 * The booth's presentation settings, read once per patient session. `undefined` while the answer is on
 * its way; a booth that cannot read them (the cloud product has no such endpoint) gets the defaults, which
 * keep the chat view.
 */
export function usePresentation(): Presentation | undefined {
  const [value, setValue] = useState<Presentation | undefined>(undefined);
  useEffect(() => {
    let live = true;
    const done = (p: Presentation) => {
      if (live) setValue(p);
    };
    Promise.resolve()
      .then(() => api.presentation())
      .then(done, () => done(DEFAULT_PRESENTATION));
    return () => {
      live = false;
    };
  }, []);
  return value;
}
