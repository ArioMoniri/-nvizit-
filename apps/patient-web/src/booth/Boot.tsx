import { tr } from "@/i18n/tr";

/**
 * The page colour of the booth's first screen (the stage view's `--page`, src/app/stage.css). The splash
 * is this colour and nothing else, so the first paint already looks like the screen that follows.
 */
export const BOOT_PAGE = "#f5f5f3";

/**
 * Critical style, inlined in the document head (src/app/layout.tsx): the splash is styled before any
 * stylesheet arrives, and the page under it never shows another colour. The body keeps the splash colour
 * while the document is still arriving (a frame can be painted before the splash is parsed), while the
 * splash is up and under the stage; the chat view's own canvas is untouched.
 */
export const BOOT_CSS = [
  `html{background:${BOOT_PAGE}}`,
  `body:not(:has(> :not(script,[hidden],next-route-announcer))),body:has(.pw-boot),body:has(.stg){background:${BOOT_PAGE}}`,
  `.pw-boot{position:fixed;inset:0;background:${BOOT_PAGE}}`,
].join("");

/**
 * What the booth shows until it knows which view it runs (the presentation settings) and that view's
 * first screen is loaded: an empty page in the first screen's colour. Neither view is drawn with defaults
 * first, so no earlier screen (the chat frame, a loading card) shows for a moment before the real one.
 */
export function BootSplash() {
  return (
    <div className="pw-boot" data-boot="splash" role="status" aria-busy="true">
      <span className="pw-sr-only">{tr.common.loading}</span>
    </div>
  );
}
