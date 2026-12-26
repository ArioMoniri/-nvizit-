"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { DEFAULT_PRESENTATION, type Presentation } from "@/lib/presentation";

/**
 * The booth's presentation settings, read once per patient session. `undefined` while the answer is on
 * its way; a booth that cannot read them (the cloud product has no such endpoint) gets the defaults, which
 * keep the chat view. `known`: the settings as the booth's boot reads them (`null` while it still does), used
 * as they are, so a screen mounted later never reads them again.
 */
export function usePresentation(known?: Presentation | null): Presentation | undefined {
  const [value, setValue] = useState<Presentation | undefined>(undefined);
  useEffect(() => {
    if (known !== undefined) return;
    let live = true;
    const done = (p: Presentation) => {
      if (live) setValue(p);
    };
    Promise.resolve()
      .then(() => api.presentation())
      // The endpoint is mounted only in the on-prem profile: an answer that does not name its profile (an
      // older api) is the pod. A failed read names none, and the BFF's profile stands.
      .then((p) => done(p.deployment ? p : { ...p, deployment: "onprem" }), () => done(DEFAULT_PRESENTATION));
    return () => {
      live = false;
    };
  }, [known]);
  return known === undefined ? value : (known ?? undefined);
}
