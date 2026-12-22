/**
 * The layout tokens and breakpoints of the admin app shell, in one place. `shell.css` uses the same numbers
 * (a unit test keeps the two equal); page layouts (tables, grids, reflow) build on these instead of their own.
 *
 * - `full`   (≥ 1280 px): the sidebar with group headings and labels;
 * - `rail`   (768–1279 px): the sidebar as a column of icons, labels kept as accessible names;
 * - `drawer` (< 768 px, down to 360 px): no sidebar; a menu button in the top bar opens it as a drawer.
 */
export const BREAKPOINTS = {
  /** Below this width the sidebar is a drawer. */
  drawer: 768,
  /** Below this width (and from `drawer` up) the sidebar is a rail of icons. */
  rail: 1280,
  /** The narrowest and widest widths the shell is checked at. */
  min: 360,
  max: 2560,
} as const;

export const LAYOUT = {
  sidebarWidth: 264,
  railWidth: 72,
  drawerWidth: 304,
  topbarHeight: 60,
  /** Horizontal page padding per mode. */
  padX: { full: 32, rail: 24, drawer: 16 },
  /** The widest the page content grows. */
  contentMax: 1840,
  /** The smallest hit area of anything that can be pressed. */
  touchTarget: 44,
} as const;

export type ShellMode = "full" | "rail" | "drawer";

export const MEDIA = {
  drawer: `(max-width: ${BREAKPOINTS.drawer - 1}px)`,
  rail: `(min-width: ${BREAKPOINTS.drawer}px) and (max-width: ${BREAKPOINTS.rail - 1}px)`,
  full: `(min-width: ${BREAKPOINTS.rail}px)`,
} as const;

export function shellModeFor(width: number): ShellMode {
  if (width < BREAKPOINTS.drawer) return "drawer";
  if (width < BREAKPOINTS.rail) return "rail";
  return "full";
}

/** The viewports every admin route is checked at (owner item 14). */
export const CHECK_VIEWPORTS: ReadonlyArray<{ width: number; height: number }> = [
  { width: 360, height: 640 },
  { width: 768, height: 1024 },
  { width: 1280, height: 800 },
  { width: 1920, height: 1080 },
];
