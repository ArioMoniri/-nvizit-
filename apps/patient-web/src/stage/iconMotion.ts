/**
 * Tap movements of the answer tiles' pictures (`stage.icon_animations`, default off; icon-animations.md
 * lists them for the owner). Each picture makes one short movement when its tile is tapped:
 *  - transform only (translate, rotate, scale), run by the Web Animations API on the compositor: no layout,
 *    no filter, no mask, no re-render and no remount of the picture, so it holds 60 fps on the kiosk;
 *  - at most 400 ms; never under reduced motion (the caller checks); no sound;
 *  - gentle on the symptoms of being unwell: nothing shakes, spins or bounces hard there (a sick bag softly
 *    puffs, a basin settles), so the movement never reads as mockery or makes a dizzy patient feel worse.
 * Every picture moves: a picture with no movement of its own settles softly (`settle`).
 */
export type IconMotion =
  | "clink"
  | "pour"
  | "roll"
  | "pop"
  | "settle"
  | "tilt"
  | "puff"
  | "pulse"
  | "flicker"
  | "swing"
  | "lift"
  | "breathe"
  | "drop"
  | "hover"
  | "squeeze"
  | "drive"
  | "turn";

type Frames = (s: number) => Keyframe[];
const k = (offset: number, transform: string): Keyframe => ({ offset, transform });
const NONE = "none";

/** The movements: keyframes (s = 1 left-to-right, -1 right-to-left), duration and pivot. */
export const MOTIONS: Readonly<Record<IconMotion, { ms: number; origin: string; frames: Frames }>> = {
  // the glass leans over to the next one, touches, rings back once and stands again
  clink: { ms: 380, origin: "50% 92%", frames: (s) => [k(0, NONE), k(0.4, `translateX(${9 * s}%) rotate(${14 * s}deg)`), k(0.52, `translateX(${6 * s}%) rotate(${8 * s}deg)`), k(0.66, `translateX(${7 * s}%) rotate(${11 * s}deg)`), k(1, NONE)] },
  // the glass tips toward the pour, rights itself and settles under the weight of the drink
  pour: { ms: 400, origin: "50% 100%", frames: (s) => [k(0, NONE), k(0.35, `translateY(-2%) rotate(${-10 * s}deg)`), k(0.7, `rotate(${2 * s}deg)`), k(0.85, "scale(1.02, 0.98)"), k(1, NONE)] },
  // a roll rolls a little forward, as the paper comes off it, and back
  roll: { ms: 380, origin: "50% 100%", frames: (s) => [k(0, NONE), k(0.45, `translateX(${7 * s}%) rotate(${12 * s}deg)`), k(0.75, `translateX(${5 * s}%) rotate(${8 * s}deg)`), k(1, NONE)] },
  // one small hop up and down (a tablet popping out, a jar lid)
  pop: { ms: 320, origin: "50% 100%", frames: () => [k(0, NONE), k(0.4, "translateY(-7%) scale(1.06)"), k(0.7, "translateY(1%) scale(0.99)"), k(1, NONE)] },
  // lifted a touch and set down softly: the default, and the gentle one for unwell symptoms
  settle: { ms: 300, origin: "50% 100%", frames: () => [k(0, NONE), k(0.4, "translateY(-4%)"), k(0.75, "translateY(0.5%) scale(1.01, 0.985)"), k(1, NONE)] },
  // a small tilt and back (a card, a pen, a bottle)
  tilt: { ms: 340, origin: "50% 80%", frames: (s) => [k(0, NONE), k(0.45, `rotate(${-6 * s}deg)`), k(1, NONE)] },
  // a soft breath in: the sick bag, a pillow, a towel
  puff: { ms: 320, origin: "50% 100%", frames: () => [k(0, NONE), k(0.45, "scale(1.05, 1.04)"), k(1, NONE)] },
  // a gentle beat (a heart, a glow, a display waking)
  pulse: { ms: 360, origin: "50% 50%", frames: () => [k(0, NONE), k(0.3, "scale(1.06)"), k(0.55, "scale(0.99)"), k(0.8, "scale(1.03)"), k(1, NONE)] },
  // a flame flickers up once and settles
  flicker: { ms: 320, origin: "50% 100%", frames: () => [k(0, NONE), k(0.25, "scaleY(1.05)"), k(0.5, "scaleY(0.98)"), k(0.75, "scaleY(1.03)"), k(1, NONE)] },
  // hanging things swing from the top (a shirt on its hanger, a sign, a stethoscope)
  swing: { ms: 380, origin: "50% 0%", frames: (s) => [k(0, NONE), k(0.3, `rotate(${7 * s}deg)`), k(0.6, `rotate(${-4 * s}deg)`), k(0.85, `rotate(${2 * s}deg)`), k(1, NONE)] },
  // lifted a few pixels and laid down again (gloves, a box, a cup)
  lift: { ms: 320, origin: "50% 100%", frames: () => [k(0, NONE), k(0.45, "translateY(-6%)"), k(1, NONE)] },
  // one slow, small breath (lungs, organ models)
  breathe: { ms: 400, origin: "50% 60%", frames: () => [k(0, NONE), k(0.5, "scale(1.04)"), k(1, NONE)] },
  // droplets fall a touch and flatten as they land
  drop: { ms: 340, origin: "50% 100%", frames: () => [k(0, NONE), k(0.3, "translateY(-3%)"), k(0.7, "translateY(3%) scale(1.02, 0.97)"), k(1, NONE)] },
  // a bee hovers a little loop
  hover: { ms: 380, origin: "50% 50%", frames: (s) => [k(0, NONE), k(0.25, `translate(${2 * s}%, -4%) rotate(${-3 * s}deg)`), k(0.5, `translate(${-2 * s}%, -5%) rotate(${3 * s}deg)`), k(0.75, `translate(${s}%, -2%)`), k(1, NONE)] },
  // a clamp tightens once
  squeeze: { ms: 320, origin: "50% 50%", frames: () => [k(0, NONE), k(0.45, "scale(0.95, 1.01)"), k(1, NONE)] },
  // a car moves forward a little and comes back
  drive: { ms: 380, origin: "50% 100%", frames: (s) => [k(0, NONE), k(0.45, `translateX(${6 * s}%)`), k(0.7, `translateX(${-1 * s}%)`), k(1, NONE)] },
  // a dial turns (the pill dial pack)
  turn: { ms: 360, origin: "50% 50%", frames: (s) => [k(0, NONE), k(0.5, `rotate(${-12 * s}deg)`), k(1, NONE)] },
};

/** By picture (planned render names and the Fluent fallbacks still in use); anything else settles. */
const BY_ICON: Readonly<Record<string, IconMotion>> = {
  // v5 renders (icon-concepts-verified.md)
  "sick-bag-open": "puff",
  "toilet-roll-lock": "tilt",
  mosquito: "hover",
  softener: "tilt",
  "chem-flask": "tilt",
  battery: "pulse",
  "glasses-aura": "pulse",
  germs: "breathe",
  vise: "squeeze",
  "stand-marks": "settle",
  "glass-1": "pour",
  "glass-3": "clink",
  "glass-7": "clink",
  "glass-empty": "settle",
  // medicines
  tablets: "settle",
  medicine: "pop",
  capsules: "tilt",
  "insulin-pen": "tilt",
  syringe: "tilt",
  "pill-dial": "turn",
  // food and allergens
  salad: "settle",
  plate: "settle",
  peanuts: "settle",
  egg: "tilt",
  milk: "tilt",
  shrimp: "settle",
  fish: "settle",
  blossom: "tilt",
  herb: "tilt",
  "pet-bowl": "settle",
  cat: "swing",
  dog: "tilt",
  bee: "hover",
  gloves: "lift",
  ring: "tilt",
  lotion: "pop",
  detergent: "tilt",
  plaster: "lift",
  "rubbing-alcohol": "tilt",
  duster: "swing",
  // symptoms (gentle only)
  thermometer: "pulse",
  "sick-bag": "puff",
  "toilet-roll": "roll",
  prunes: "settle",
  top: "settle",
  droplets: "drop",
  heart: "pulse",
  lungs: "breathe",
  "ice-bag": "settle",
  pillow: "puff",
  bulb: "pulse",
  glasses: "tilt",
  microphone: "pulse",
  "moon-light": "pulse",
  match: "flicker",
  brain: "breathe",
  kidney: "breathe",
  liver: "breathe",
  // habits: the glass series, the smoking series
  "cig-lit": "flicker",
  "cig-out": "settle",
  ashtray: "settle",
  // position, activity, daily life
  bed: "puff",
  sofa: "puff",
  stairs: "settle",
  sneakers: "drive",
  chair: "settle",
  box: "lift",
  shirt: "swing",
  car: "drive",
  cane: "tilt",
  // who, why
  pad: "settle",
  "pregnancy-test": "tilt",
  stethoscope: "swing",
  iud: "swing",
  condom: "tilt",
  scale: "settle",
  water: "pour",
  "bp-monitor": "pulse",
  "glucose-meter": "pulse",
  "sign-woman": "swing",
  "sign-man": "swing",
};

/** Codes whose movement says something of their own (the drinking frequencies), over the picture's. */
const BY_CODE: Readonly<Record<string, IconMotion>> = {
  ara_sira: "pour", // one glass, a sip poured
  haftada_birkac: "clink", // three glasses: they clink
  her_gun: "clink", // seven glasses: they clink
};

/** The movement of a tapped picture: by its code first, then by the picture; every picture has one. */
export function motionFor(code: string, icon: string): IconMotion {
  return BY_CODE[code.toLowerCase()] ?? BY_ICON[icon] ?? "settle";
}

/**
 * Play a movement on the picture (Web Animations API, compositor-only). Marks it `data-anim` while it runs.
 * Returns the duration, so the caller can let a one-choice answer wait for it.
 */
export function playMotion(img: HTMLElement, motion: IconMotion): number {
  const m = MOTIONS[motion];
  const s = img.closest('[dir="rtl"]') ? -1 : 1;
  img.dataset.anim = motion;
  img.style.transformOrigin = m.origin;
  const done = () => {
    if (img.dataset.anim === motion) delete img.dataset.anim;
  };
  if (typeof img.animate === "function") {
    for (const a of img.getAnimations?.() ?? []) a.cancel();
    const a = img.animate(m.frames(s), { duration: m.ms, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" });
    a.onfinish = done;
    a.oncancel = done;
  } else {
    setTimeout(done, m.ms);
  }
  return m.ms;
}
