/**
 * Turkish-aware folding for the admin search: the twin of the SQL `onvizit_fold` (migration 0031) and of
 * `search_sources.fold` in the API. "gogus" finds "Göğüs", "SIGARA" finds "sigara", "ışık" finds "isik".
 */
const FROM = "İIıŞşĞğÇçÖöÜüÂâÎîÛûÊêÉéÈèÀàÄäËëÏïÔô";
const TO = "iiissggccoouuaaiiuueeeeeeaaaaeeiioo";
const MAP = new Map<string, string>(Array.from(FROM).map((ch, i) => [ch, TO[i]!]));

export function fold(text: string): string {
  let out = "";
  for (const ch of text) out += MAP.get(ch) ?? ch;
  return out.toLowerCase();
}

/** The folded words of a query (letters, digits, dot and underscore), as the API splits them. */
export function words(query: string): string[] {
  const out: string[] = [];
  for (const token of query.split(/\s+/)) {
    for (const part of fold(token).split(/[^a-z0-9._]+/)) {
      const w = part.replace(/^\.+|\.+$/g, "");
      if (w && /[a-z0-9]/.test(w) && !out.includes(w)) out.push(w);
    }
  }
  return out.slice(0, 8);
}

const DAY = /^(\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}[./]\d{4})$/;

/**
 * True when what was typed may hold a T.C. number: eleven digits in one token (with or without
 * separators) or in a run of number-only tokens typed apart. Such a query is never sent, never put in
 * the page address and never kept; the API refuses it the same way.
 */
export function mayHoldTc(query: string): boolean {
  const tokens = query.split(/\s+/).filter(Boolean);
  let run = 0;
  for (const token of tokens) {
    const digits = token.replace(/[.\-/]/g, "");
    if (/\d{11}/.test(digits)) return true;
    if (/^\d+$/.test(digits) && !DAY.test(token)) {
      run += digits.length;
      if (run >= 11) return true;
    } else run = 0;
  }
  return false;
}
