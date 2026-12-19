/**
 * Small pure helpers of the records page (`screens/onprem/Records.tsx`).
 */
import type { Lang } from "./i18n";

/** The first block of a row id: enough to tell rows apart on screen; the full id is on the row's page. */
export const shortId = (id: string) => id.split("-")[0] || id;

/** A visit date (`YYYY-MM-DD`, a calendar day with no time zone) as the reader writes it. */
export function visitDate(lang: Lang, day: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!m) return day;
  return lang === "tr" ? `${m[3]}.${m[2]}.${m[1]}` : day;
}

/**
 * The policy put inside the stored page when it is shown: nothing may load or run; only its own inline
 * styles and inline images. The frame's `sandbox` already stops scripts, forms and navigation; this is
 * the second lock, and the panel's own page policy still applies on top.
 */
export const PAGE_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src 'none'; form-action 'none'; base-uri 'none'";

/** The stored HTML with {@link PAGE_POLICY} as the first element of its head. The page text is not changed otherwise. */
export function pageSrcdoc(html: string): string {
  const meta = `<meta http-equiv="Content-Security-Policy" content="${PAGE_POLICY}">`;
  const head = /<head(\s[^>]*)?>/i.exec(html);
  if (head) return html.slice(0, head.index + head[0].length) + meta + html.slice(head.index + head[0].length);
  const doctype = /^\s*<!doctype[^>]*>/i.exec(html);
  if (doctype) return `${doctype[0]}<head>${meta}</head>${html.slice(doctype[0].length)}`;
  return `<!doctype html><head>${meta}</head>${html}`;
}
