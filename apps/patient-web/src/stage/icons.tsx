import type { ReactNode } from "react";

/**
 * The stage's own small icon set, bundled (no icon is fetched at run time, owner decision 24): line icons
 * for controls, one filled two-tone set for option tiles, and the Önvizit mark as the tick.
 */
const LINE = {
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  x: <path d="M6.5 6.5l11 11M17.5 6.5l-11 11" />,
  kbd: (
    <>
      <rect x="2.5" y="6" width="19" height="12" rx="3" />
      <path d="M6.5 10h.01M10 10h.01M13.5 10h.01M17 10h.01M7.5 14h9" />
    </>
  ),
  mic: (
    <>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3" />
    </>
  ),
  micOff: (
    <>
      <path d="M9 9.5V6a3 3 0 0 1 5.6-1.5M15 10.5V11a3 3 0 0 1-4.6 2.5M5.500 11.500a6.500 6.500 0 0 0 10.400 5.200M18.500 11.500a6.500 6.500 0 0 1-.6 2.700M12 18v3M4 4l16 16" />
    </>
  ),
  up: <path d="M12 19V5M6 11l6-6 6 6" />,
  del: <path d="M9 5h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6-7 6-7ZM12 9.5l5 5M17 9.5l-5 5" />,
  go: <path d="M5 12h14M13 6l6 6-6 6" />,
  pen: <path d="M4 20l1-4.5L16.5 4 20 7.5 8.5 19 4 20ZM14 6.5l3.5 3.5" />,
  // RB-57: report a problem with the line just spoken (a small flag).
  flag: <path d="M6 21V4M6 4h10.5l-2 4 2 4H6" />,
  history: <path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1M3.5 4.5v4h4M12 7.5V12l3 2" />,
  minus: <path d="M6 12h12" />,
  plus: <path d="M12 6v12M6 12h12" />,
  down: <path d="M6 9.5l6 6 6-6" />,
  // the patient's size (RB-68 round 10): a small and a large letter form, drawn as lines (no font, no text)
  size: <path d="M2.5 19l3.6-9 3.6 9M3.8 16h4.6M11.5 19 16 6.5 20.5 19M13.2 15h5.6" />,
} as const;

export type LineIcon = keyof typeof LINE;

export function Ico({ name, className = "sg-ico" }: { name: LineIcon; className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      {LINE[name]}
    </svg>
  );
}

/** One filled set, ink at two strengths (class `l` = the lighter part, `w` / `wf` = white detail). */
const GLYPH: Record<string, ReactNode> = {
  medicine: (
    <g transform="rotate(-45 12 12)">
      <path className="l" d="M12 7.3h5.2a4.700 4.700 0 0 1 0 9.400H12Z" />
      <path d="M12 7.3H6.8a4.700 4.700 0 0 0 0 9.400H12Z" />
    </g>
  ),
  food: (
    <>
      <path d="M12 8.3c-1.700-1.300-3.700-1.500-5.300-.5-1.900 1.200-2.600 3.600-2.100 6.300.6 3.300 2.700 6.400 4.800 6.400 1 0 1.600-.5 2.600-.5s1.600.5 2.600.5c2.100 0 4.200-3.100 4.800-6.400.5-2.700-.2-5.100-2.100-6.300-1.600-1-3.600-.8-5.300.5Z" />
      <path className="l" d="M12.200 7c.1-2.300 1.700-4 4.100-4.300.2 2.400-1.600 4.200-4.100 4.300Z" />
    </>
  ),
  plant: (
    <>
      <g className="l">
        <circle cx="12" cy="6.3" r="3.5" />
        <circle cx="17.4" cy="10.2" r="3.5" />
        <circle cx="15.3" cy="16.6" r="3.5" />
        <circle cx="8.7" cy="16.6" r="3.5" />
        <circle cx="6.6" cy="10.2" r="3.5" />
      </g>
      <circle cx="12" cy="12" r="3.4" />
    </>
  ),
  insect: (
    <>
      <g className="l">
        <ellipse cx="6.2" cy="10.8" rx="5" ry="3" transform="rotate(-24 6.2 10.8)" />
        <ellipse cx="17.8" cy="10.8" rx="5" ry="3" transform="rotate(24 17.8 10.8)" />
      </g>
      <circle cx="12" cy="5.6" r="2.7" />
      <ellipse cx="12" cy="14.4" rx="4.6" ry="6.6" />
      <path className="w" style={{ strokeWidth: 1.7 }} d="M8.2 12.2h7.600M7.6 15.4h8.800M8.8 18.5h6.400" />
    </>
  ),
  animal: (
    <>
      <g className="l">
        <ellipse cx="5.8" cy="10.6" rx="2" ry="2.6" />
        <ellipse cx="9.7" cy="6.6" rx="2" ry="2.7" />
        <ellipse cx="14.3" cy="6.6" rx="2" ry="2.7" />
        <ellipse cx="18.2" cy="10.6" rx="2" ry="2.6" />
      </g>
      <path d="M12 11.3c3 0 5.600 2.900 5.600 5.700 0 2-1.500 2.900-3.100 2.900-1 0-1.600-.5-2.500-.5s-1.500.5-2.500.5c-1.600 0-3.100-.9-3.100-2.900 0-2.800 2.600-5.700 5.600-5.700Z" />
    </>
  ),
  other: (
    <>
      <path d="M5.8 3.8h12.400a3.300 3.300 0 0 1 3.300 3.300v7.300a3.300 3.300 0 0 1-3.300 3.300h-5.600l-4.500 3.400c-.6.4-1.300 0-1.300-.7v-2.700h-1a3.300 3.300 0 0 1-3.300-3.300V7.100a3.300 3.300 0 0 1 3.300-3.300Z" />
      <circle className="wf" cx="8" cy="10.8" r="1.4" />
      <circle className="wf" cx="12" cy="10.8" r="1.4" />
      <circle className="wf" cx="16" cy="10.8" r="1.4" />
    </>
  ),
  none: (
    <>
      <circle className="l" cx="12" cy="12" r="9.5" />
      <path className="w" style={{ stroke: "currentColor", strokeWidth: 2.2 }} d="m7.6 16.4 8.800-8.800" />
    </>
  ),
  // "I do not know": a quiet question mark in the same ring as "none"
  unknown: (
    <>
      <circle className="l" cx="12" cy="12" r="9.5" />
      <path className="w" style={{ stroke: "currentColor", strokeWidth: 2.2 }} d="M9.400 9.300a2.700 2.700 0 0 1 5.200.9c0 1.800-2.600 2.300-2.600 4" />
      <circle cx="12" cy="17.200" r="1.250" />
    </>
  ),
  time: (
    <>
      <circle className="l" cx="12" cy="12" r="9.5" />
      <path className="w" style={{ stroke: "currentColor", strokeWidth: 2.2 }} d="M12 6.800V12l3.600 2.200" />
    </>
  ),
  body: (
    <>
      <circle cx="12" cy="5.2" r="3" />
      <path className="l" d="M6.500 21v-7.500a5.500 5.500 0 0 1 11 0V21Z" />
    </>
  ),
  level: (
    <>
      <rect className="l" x="3.500" y="13" width="4.500" height="7.500" rx="1.500" />
      <rect x="9.750" y="8.500" width="4.500" height="12" rx="1.500" />
      <rect className="l" x="16" y="3.500" width="4.500" height="17" rx="1.500" />
    </>
  ),
  home: (
    <>
      <path className="l" d="M4.500 10.500 12 4l7.500 6.500V20h-15Z" />
      <path d="M9.500 20v-6h5v6Z" />
    </>
  ),
  dot: <circle cx="12" cy="12" r="6.500" />,
};

export type GlyphName = keyof typeof GLYPH;

/**
 * The icon category of an option, picked from the fixed set by its signed code (never by its text, which
 * may be in any language); a code that names no category gets the neutral dot (owner decision 24).
 */
const CODE_HINTS: readonly [string, readonly string[]][] = [
  ["none", ["none", "no", "yok", "never", "hicbiri"]],
  ["other", ["other", "baska", "diger", "else"]],
  ["unknown", ["unknown", "bilmiyorum"]],
  ["medicine", ["drug", "drugs", "medicine", "medicines", "medication", "ilac", "pill", "tablet", "penicillin", "antibiotic", "aspirin"]],
  ["food", ["food", "gida", "yiyecek", "nut", "nuts", "milk", "egg", "fish", "meal"]],
  ["plant", ["pollen", "polen", "plant", "grass", "tree", "dust", "mold", "flower"]],
  ["insect", ["insect", "bocek", "bee", "wasp", "sting"]],
  ["animal", ["animal", "hayvan", "pet", "cat", "dog", "fur"]],
  ["time", ["day", "days", "week", "weeks", "month", "months", "year", "years", "hour", "hours", "today", "yesterday", "morning", "night", "evening", "sudden", "gradual", "constant", "intermittent"]],
  ["body", ["head", "chest", "abdomen", "back", "arm", "leg", "neck", "throat", "left", "right", "upper", "lower", "side"]],
  ["level", ["mild", "moderate", "severe", "light", "heavy", "low", "high", "less", "more", "better", "worse"]],
  ["home", ["home", "work", "school", "rest", "exercise", "activity", "outside", "inside"]],
];

export function glyphFor(code: string): string {
  const parts = code.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  for (const [name, words] of CODE_HINTS) if (parts.some((p) => words.includes(p))) return name;
  return "dot";
}

export function Glyph({ name }: { name: string }) {
  return (
    <svg className="sg-gl" viewBox="0 0 24 24" aria-hidden="true" focusable="false" data-glyph={name in GLYPH ? name : "dot"}>
      {GLYPH[name] ?? GLYPH.dot}
    </svg>
  );
}

/** The chosen answer's check (RB-68 round 10): a filled accent disc with a white check and a white rim, never a bubble. */
export function CheckBadge() {
  return (
    <svg className="sg-mk" viewBox="0 0 28 28" aria-hidden="true" focusable="false" data-mark="check">
      <circle cx="14" cy="14" r="13" fill="#fff" />
      <circle cx="14" cy="14" r="11" fill="var(--sg-accent)" />
      <path d="m8.8 14.3 3.4 3.3 7-7.1" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** The Önvizit mark (squircle, speech bubble, check) in one flat colour: the tick of every selection and of a done station. */
export function Tick({ className = "sg-mk", color = "#1A66E0" }: { className?: string; color?: string }) {
  return (
    <svg className={className} viewBox="0 0 40 40" aria-hidden="true" focusable="false" data-mark="onvizit">
      <path d="M20 1.5c10.6 0 18.5 2.9 18.5 18.5S30.6 38.5 20 38.5 1.5 35.600 1.500 20 9.400 1.500 20 1.500Z" fill={color} />
      <path d="M12.500 11.500h15a3.500 3.500 0 0 1 3.500 3.500v8a3.500 3.500 0 0 1-3.500 3.500h-7.300l-4.600 3.900c-.5.4-1.100 0-1.100-.6v-3.300h-2a3.500 3.500 0 0 1-3.500-3.500v-8a3.500 3.500 0 0 1 3.500-3.500Z" fill="#fff" />
      <path d="m15.600 19.200 2.900 2.800 5.900-5.900" fill="none" stroke={color} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
