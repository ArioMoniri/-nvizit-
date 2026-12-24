import { textKey } from "./lineVideos";
/**
 * Kit 3f.2 (owner): the T.C. screen's signed lines are said as her lip-synced line videos with their voice, as the
 * stage's lines are. A line video is keyed by its voice clip's key, the clip store's `clip_sha256` of the spoken
 * text (`onvizit_protocols.compiler`): NFC, whitespace collapsed, numerals said as words (none of these lines has
 * one), and sha256 of it; every language but Turkish is domain-separated, `"<lang>:" + text`.
 */
export async function phraseClipKey(text: string, language: string): Promise<string | null> {
  if (/[0-9]/.test(text)) return null;
  const spoken = text.normalize("NFC").replace(/\s+/g, " ").trim();
  const data = language === "tr" ? spoken : `${language}:${spoken}`;
  return textKey(data); // Web Crypto, else plain SHA-256 (a booth over http has no crypto.subtle)
}

/** A clip address for a key, so a line video is found by its clip's key (`lineVideos.clipKey`). */
export const keyClip = (key: string | null): string | null => (key ? `/clips/${key}.mp3` : null);
