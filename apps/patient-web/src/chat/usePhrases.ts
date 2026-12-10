"use client";
import { useEffect, useState } from "react";
import { dictFor, type Lang } from "@/i18n";
import { api } from "@/lib/api";
import type { Phrases } from "./model";

/** Give up waiting for the api's phrases after this long; the dictionary speaks instead. */
export const PHRASES_TIMEOUT_MS = 2_000;

/** The api's phrases over the dictionary's: only known keys with non-empty text are taken. */
export function mergePhrases(base: Phrases, fromApi: Record<string, string> | null | undefined): Phrases {
  const out: Record<string, string> = { ...base };
  for (const k of Object.keys(base)) {
    const v = fromApi?.[k];
    if (typeof v === "string" && v.trim()) out[k] = v.trim();
  }
  return out as Phrases;
}

/** Assistant phrases for the session language: `GET /booth/phrases` (via the BFF), else the dictionary. */
export function usePhrases(lang: Lang | null): Phrases | null {
  const [got, setGot] = useState<{ lang: Lang; phrases: Phrases } | null>(null);
  useEffect(() => {
    if (!lang) return;
    let live = true;
    const base = dictFor(lang).chat.phrases;
    const done = (p: Record<string, string> | null) => {
      if (live) setGot((g) => (g?.lang === lang ? g : { lang, phrases: mergePhrases(base, p) }));
    };
    const timer = window.setTimeout(() => done(null), PHRASES_TIMEOUT_MS);
    api.phrases(lang).then(
      (r) => done(r.phrases),
      () => done(null),
    );
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [lang]);
  return got && got.lang === lang ? got.phrases : null;
}
