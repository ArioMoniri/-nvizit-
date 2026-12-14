import { DICTS, LANGS, type Lang } from "@/i18n";
import type { Daypart } from "@/lib/daypart";

const DAYPARTS: readonly Daypart[] = ["morning", "day", "evening", "night"];

/** What the intro's "Dinle" says for `step` (1-3): the step's title and body, as on screen. */
export function introSpeech(lang: Lang, daypart: Daypart, step: number): string {
  const d = DICTS[lang].intro;
  const content = [
    { title: d.s1.title(d.greeting[daypart]), body: d.s1.body },
    { title: d.s2.title, body: d.s2.body },
    { title: d.s3.title, body: d.s3.body },
  ][step - 1]!;
  return `${content.title.replace(/\n/g, " ")} ${content.body}`;
}

const norm = (text: string) => text.split(/\s+/).filter(Boolean).join(" ");

let cached: Set<string> | null = null;

/** The booth's own fixed speech (intro steps, the RED screen's fallback line) in every language: no patient
 *  data, so the BFF may have it spoken before any consent. Everything else goes to services/api, which
 *  speaks it only with the AI / abroad consent or when it is a signed static text (owner decision, G14). */
function staticTexts(): Set<string> {
  if (cached) return cached;
  const out = new Set<string>();
  for (const lang of LANGS) {
    for (const part of DAYPARTS) for (const step of [1, 2, 3]) out.add(norm(introSpeech(lang, part, step)));
    out.add(norm(DICTS[lang].red.body));
  }
  cached = out;
  return out;
}

export function isStaticSpeech(text: string): boolean {
  return staticTexts().has(norm(text));
}
