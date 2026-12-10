/** Composer text: what was typed before the microphone opened, then what was dictated. */
export function mergeDictation(base: string, dictated: string): string {
  const a = base.trimEnd();
  const b = dictated.trim();
  if (!a) return b;
  if (!b) return a;
  return `${a} ${b}`;
}

/** How a message was composed, from whether it holds typed and/or dictated words. */
export function viaOf(typed: boolean, dictated: boolean): "typed" | "voice" | "mixed" {
  if (typed && dictated) return "mixed";
  return dictated ? "voice" : "typed";
}
