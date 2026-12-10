/**
 * JS mirror of tokens.css. Values must stay identical to the CSS; tests/contrast.test.ts
 * parses tokens.css, checks this object against it and computes WCAG contrast for every pairing.
 */

export const colorRoles = ["blue", "green", "orange", "red", "indigo", "teal", "pink", "brown"] as const;
export type ColorRole = (typeof colorRoles)[number];

export type ThemeName = "light" | "dark";

/** Semantic meaning of each role. RED is reserved for alarms. */
export const roleMeaning: Record<ColorRole, string> = {
  blue: "action",
  green: "ok / done",
  orange: "waiting / warning",
  red: "alarm (RED only)",
  indigo: "platform",
  teal: "info",
  pink: "hospital module accent",
  brown: "archive",
};

type RoleSet = { solid: string; fg: string; bg: string; on: string };
type Neutrals = {
  canvas: string;
  surface: string;
  "surface-2": string;
  "surface-glass": string;
  hairline: string;
  "hairline-strong": string;
  text: string;
  "text-2": string;
  "text-3": string;
  focus: string;
  ink: string;
  "ink-on": string;
};

export const palette: Record<ThemeName, { roles: Record<ColorRole, RoleSet>; neutrals: Neutrals }> = {
  light: {
    roles: {
      blue: { solid: "#0062D6", fg: "#0058C2", bg: "#E3EEFC", on: "#FFFFFF" },
      green: { solid: "#1F7A35", fg: "#1A6E2F", bg: "#E2F3E6", on: "#FFFFFF" },
      orange: { solid: "#B84A00", fg: "#A34100", bg: "#FDEBDD", on: "#FFFFFF" },
      red: { solid: "#D11A2A", fg: "#B5121F", bg: "#FCE4E6", on: "#FFFFFF" },
      indigo: { solid: "#4B48C9", fg: "#3F3CB0", bg: "#E8E8FA", on: "#FFFFFF" },
      teal: { solid: "#007A92", fg: "#006B80", bg: "#DDF1F5", on: "#FFFFFF" },
      pink: { solid: "#C9184F", fg: "#B01446", bg: "#FBE3EA", on: "#FFFFFF" },
      brown: { solid: "#86684A", fg: "#6E553C", bg: "#F1EAE2", on: "#FFFFFF" },
    },
    neutrals: {
      canvas: "#F2F2F7",
      surface: "#FFFFFF",
      "surface-2": "#F7F7FA",
      "surface-glass": "rgba(255, 255, 255, 0.72)",
      hairline: "rgba(60, 60, 67, 0.14)",
      "hairline-strong": "#8A8A90",
      text: "#1C1C1E",
      "text-2": "#48484A",
      "text-3": "#636366",
      focus: "#0062D6",
      ink: "#1C1C1E",
      "ink-on": "#FFFFFF",
    },
  },
  dark: {
    roles: {
      blue: { solid: "#409CFF", fg: "#6CB4FF", bg: "#0A2540", on: "#000000" },
      green: { solid: "#30D158", fg: "#5BE07C", bg: "#0C2E17", on: "#000000" },
      orange: { solid: "#FF9F0A", fg: "#FFB23F", bg: "#3A2608", on: "#000000" },
      red: { solid: "#FF6961", fg: "#FF8A84", bg: "#3F1517", on: "#000000" },
      indigo: { solid: "#7D7AFF", fg: "#A3A1FF", bg: "#1E1D47", on: "#000000" },
      teal: { solid: "#40C8E0", fg: "#6ED8EA", bg: "#0A2E36", on: "#000000" },
      pink: { solid: "#FF6482", fg: "#FF8AA1", bg: "#3F1622", on: "#000000" },
      brown: { solid: "#B59469", fg: "#CBB08C", bg: "#2E251B", on: "#000000" },
    },
    neutrals: {
      canvas: "#000000",
      surface: "#1C1C1E",
      "surface-2": "#2C2C2E",
      "surface-glass": "rgba(28, 28, 30, 0.72)",
      hairline: "rgba(235, 235, 245, 0.14)",
      "hairline-strong": "#8E8E93",
      text: "#F2F2F7",
      "text-2": "#C7C7CC",
      "text-3": "#98989F",
      focus: "#409CFF",
      ink: "#F2F2F7",
      "ink-on": "#000000",
    },
  },
};

/** A colour token name without the leading `--`, e.g. `c-blue-fg`. */
export type ColorToken = string;

export type ContrastPair = {
  fg: ColorToken;
  bg: ColorToken;
  /** `text` needs 4.5:1, `ui` (icons, rings, borders, focus) needs 3:1. */
  kind: "text" | "ui";
  /** Translucent backgrounds are composited over this token before measuring. */
  over?: ColorToken;
  use: string;
};

const roleTextPairs: ContrastPair[] = colorRoles.flatMap((r) => [
  { fg: `c-${r}-fg`, bg: "c-canvas", kind: "text", use: `${r} text on canvas` },
  { fg: `c-${r}-fg`, bg: "c-surface", kind: "text", use: `${r} text on card` },
  { fg: `c-${r}-fg`, bg: "c-surface-2", kind: "text", use: `${r} text on inset` },
  { fg: `c-${r}-fg`, bg: `c-${r}-bg`, kind: "text", use: `${r} badge text on tint` },
  { fg: `c-${r}-on`, bg: `c-${r}`, kind: "text", use: `text on solid ${r}` },
  { fg: `c-${r}`, bg: "c-canvas", kind: "ui", use: `${r} icon/ring on canvas` },
  { fg: `c-${r}`, bg: "c-surface", kind: "ui", use: `${r} icon/ring/bar on card` },
  { fg: `c-${r}`, bg: `c-${r}-bg`, kind: "ui", use: `${r} icon on tint` },
] as ContrastPair[]);

/** Every colour pairing the design system declares. Anything not listed here is not allowed. */
export const contrastPairs: ContrastPair[] = [
  ...roleTextPairs,
  { fg: "c-text", bg: "c-canvas", kind: "text", use: "body on canvas" },
  { fg: "c-text", bg: "c-surface", kind: "text", use: "body on card" },
  { fg: "c-text", bg: "c-surface-2", kind: "text", use: "body on inset" },
  { fg: "c-text", bg: "c-surface-glass", over: "c-canvas", kind: "text", use: "nav text on glass" },
  { fg: "c-text-2", bg: "c-canvas", kind: "text", use: "secondary on canvas" },
  { fg: "c-text-2", bg: "c-surface", kind: "text", use: "secondary on card" },
  { fg: "c-text-2", bg: "c-surface-2", kind: "text", use: "secondary on inset" },
  { fg: "c-text-2", bg: "c-surface-glass", over: "c-canvas", kind: "text", use: "nav secondary on glass" },
  { fg: "c-text-3", bg: "c-canvas", kind: "text", use: "meta on canvas" },
  { fg: "c-text-3", bg: "c-surface", kind: "text", use: "meta on card" },
  { fg: "c-text-3", bg: "c-surface-2", kind: "text", use: "meta on inset" },
  { fg: "c-text", bg: "c-blue-bg", kind: "text", use: "body on selected answer" },
  { fg: "c-text", bg: "c-red-bg", kind: "text", use: "body on RED takeover tint" },
  { fg: "c-text-2", bg: "c-red-bg", kind: "text", use: "secondary on RED takeover tint" },
  { fg: "c-focus", bg: "c-canvas", kind: "ui", use: "focus ring on canvas" },
  { fg: "c-focus", bg: "c-surface", kind: "ui", use: "focus ring on card" },
  { fg: "c-focus", bg: "c-surface-2", kind: "ui", use: "focus ring on inset" },
  { fg: "c-ink-on", bg: "c-ink", kind: "text", use: "primary button label" },
  { fg: "c-ink", bg: "c-canvas", kind: "ui", use: "primary button on canvas" },
  { fg: "c-ink", bg: "c-surface", kind: "ui", use: "primary button / p50 tag on card" },
  { fg: "c-hairline-strong", bg: "c-surface", kind: "ui", use: "form control border on card" },
  { fg: "c-hairline-strong", bg: "c-canvas", kind: "ui", use: "form control border on canvas" },
];

export const motion = {
  easeOut: [0.2, 0.8, 0.2, 1] as const,
  easeInOut: [0.4, 0, 0.2, 1] as const,
  easeSpring: [0.34, 1.36, 0.64, 1] as const,
  dur1: 0.12,
  dur2: 0.22,
  dur3: 0.42,
  /** framer-motion spring for shared-element slides (settles in ~380 ms). */
  spring: { type: "spring", stiffness: 380, damping: 34, mass: 1 } as const,
  springSoft: { type: "spring", stiffness: 220, damping: 26, mass: 1 } as const,
};

export const radii = { card: 22, pill: 999, control: 14, inner: 12 } as const;

export const type = {
  title: { size: 36, weight: 800, tracking: "-0.02em" },
  card: { size: 17, weight: 700 },
  body: { size: 16, weight: 500 },
  meta: { size: 13, weight: 600 },
} as const;

export type ModuleName = "patient" | "clinician" | "ops";
export const moduleAccent: Record<ModuleName, ColorRole> = {
  patient: "blue",
  clinician: "pink",
  ops: "indigo",
};

/** CSS variable references for use in inline styles and SVG. */
export const cssVar = {
  role: (r: ColorRole, part: "solid" | "fg" | "bg" | "on" = "solid") =>
    part === "solid" ? `var(--c-${r})` : `var(--c-${r}-${part})`,
  canvas: "var(--c-canvas)",
  surface: "var(--c-surface)",
  hairline: "var(--c-hairline)",
  text: "var(--c-text)",
  text2: "var(--c-text-2)",
  text3: "var(--c-text-3)",
  accent: "var(--accent)",
} as const;

export const tokens = { palette, contrastPairs, motion, radii, type, moduleAccent, cssVar, colorRoles, roleMeaning };
export default tokens;
