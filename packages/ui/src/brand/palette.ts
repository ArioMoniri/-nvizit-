/**
 * The Önvizit orb ("İnci", pearl; owner decision 156). These colours are for the orb, its halo and its wipe
 * only: UI text keeps the existing tokens. Depth is the brand blue.
 */
export const ORB = {
  depth: "#0062D6",
  mint: "#A8EBDD",
  teal: "#3CC4C6",
  aqua: "#8EC5FF",
  lilac: "#B9A8F4",
  pink: "#F4BCD8",
  pearl: "#F8F6FF",
} as const;

/** The pastel washes the orb sits on (painted once, never animated). */
export const WASH = {
  light: { base: "#F8F8FB", pools: ["#DDF5EF", "#ECE6FB", "#FBE7F1", "#E3EEFC"] },
  dark: { base: "#07080C", pools: ["#0E2B2E", "#1E1A3A", "#2A1626", "#0A2540"] },
} as const;

/** Motion of the orb, in ms (MOTION.md: --dur-3 is the page transition). */
export const ORB_TIMING = {
  /** One seamless loop: every layer turns a whole number of times in it. */
  loop: 24_000,
  /** The welcome: the orb appears and resolves into Viva. */
  intro: 2_500,
  /** The page transition of the onboarding. */
  wipe: 420,
  /** Reduced motion: one cross-fade. */
  fade: 120,
  /** Reduced motion: how long the welcome lockup holds before its cross-fade. */
  hold: 1_400,
} as const;

export const EASE_OUT = "cubic-bezier(.2,.8,.2,1)";
export const EASE_IN_OUT = "cubic-bezier(.4,0,.2,1)";
