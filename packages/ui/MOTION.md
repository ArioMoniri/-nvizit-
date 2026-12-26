# Önvizit motion principles

Motion explains change; it never decorates. The booth should feel like a calm person talking with you,
the ops console like a quiet instrument panel.

## Tokens

| Token | Value | Use |
|---|---|---|
| `--dur-1` | 120 ms | hover, press, colour changes, reduced-motion crossfades |
| `--dur-2` | 220 ms | small state changes: selection, segmented thumb, toasts, word fade-in |
| `--dur-3` | 420 ms | larger moves: progress fill, card/question transitions, completion draw |
| `--ease-out` | `cubic-bezier(.2,.8,.2,1)` | default for anything entering or settling |
| `--ease-in-out` | `cubic-bezier(.4,0,.2,1)` | loops (breathing orb, skeleton shimmer) |
| `--ease-spring` | `cubic-bezier(.34,1.36,.64,1)` | one small overshoot for confirmations (thumb, check pop) |
| `--ease-spring` at `--dur-3` | 420 ms | stands in for a physical spring (≈ stiffness 380 / damping 34) on question slides |

## Implementation: CSS first, no animation runtime

The package ships **no animation library**. Every transition is a CSS transition or `@keyframes` driven by
`data-state` / `data-dir` attributes, so the booth's motion costs nothing beyond the component itself (the whole
booth set — VoiceOrb, Typewriter, ChatBubble, ProgressHonest, AnswerButton, QuestionStage, AlarmTakeover,
SuccessMark — is ≈ 5.5 kB gzip). Exit animations use an internal `usePresence` hook that keeps a closing node mounted
for its exit duration, then unmounts it. Reduced motion collapses all `--dur-*` to 0 in CSS, so the same code path
simply cuts.

The JS side is the `motion` token object (`src/tokens.ts`) and `usePrefersReducedMotion` from `@onvizit/ui/motion`.

## Rules

1. Every transition lasts 120–420 ms. Nothing loops except *live state* indicators (orb, caret, skeleton, typing dots).
2. One thing moves at a time. Stagger lists by 40 ms max; never stagger more than 6 items.
3. Movement distance ≤ 48 px. Scale changes ≤ 3 %. No bounce on anything clinical.
4. Progress never animates backwards (`ProgressHonest` keeps the high-water mark per `resetKey`).
5. **Reduced motion** (`prefers-reduced-motion: reduce` or `<html data-motion="reduce">`): all `--dur-*` become 0,
   loops stop, slides become a 120 ms crossfade, the orb no longer scales with the mic level
   (state colour + label still change), the typewriter shows text at once, completion marks appear fully drawn.
6. Colour change is never the only cue; motion is never the only cue either. Every animated state also has a label.

## Choreography

### Question advance (booth)
`QuestionStage` keyed by question id.
1. 0 ms — selected answer confirms (see below).
2. ~420 ms after the tap the app advances. Outgoing content: fade + slide 32 px against the direction, `--dur-2`, `--ease-out`.
3. Incoming content: from 48 px in the direction of travel, scale .98 → 1, blur 2 px → 0, `--ease-spring` over `--dur-3`,
   opacity over `--dur-2`. Both layers share one grid cell, so the card frame itself does not move (shared-element
   feel); the leaving layer is `inert` and removed after 420 ms.
4. Progress ring fills to the new value over `--dur-3`.
5. Typewriter starts revealing the next prompt as words arrive (≈ 55 ms per word, faster when catching up).
Back navigation mirrors the direction (`direction={-1}`). Reduced motion: 120 ms crossfade only.

### Answer selection confirm
`AnswerButton selected`: border and tint switch over `--dur-2`; one scale beat 1 → 1.02 → 1 (~300 ms, `--ease-out`);
the check badge pops in with `--ease-spring`. Press feedback: scale .985 while held. Reduced motion: instant tint, no scale.

### RED takeover
`AlarmTakeover` and `QuestionStage immediate`: **no playful motion, no delay**. The takeover replaces the screen on the
same frame, takes focus, announces as `alertdialog`. No slide, no fade-in, no spring, no orb animation, no sound-synced
pulse. Exit (after staff resolve) is a plain cut. RED is only ever used here and on alarm badges.

### Summary approve
Primary button press (scale .97, `--dur-1`) → `SuccessMark` draws: ring stroke over `--dur-3`, check stroke
over `--dur-2` starting at 80 % of the ring, a single soft green bloom (900 ms, opacity .22 → 0). A polite `role="status"`
announces the label. No confetti, no repeat.

### Signature complete
While drawing, strokes render immediately (no smoothing lag). On acceptance (`SignaturePad complete`): dashed border
becomes solid green over `--dur-2`, the surface dims to 70 % and `SuccessMark` plays as above; inputs are disabled.

### Live voice (VoiceOrb)
`level` (0..1) drives the core scale (≤ +14 %) and halo (≤ +38 %) with 80–90 ms linear transitions so it tracks speech
without jitter. idle = 4.8 s breathing, thinking = slow sheen rotation + 1.8 s breathing, speaking = two staggered
ripples. The orb label (`aria-live="polite"`) states the mode in words.

### Data surfaces (ops)
Skeleton shimmer 1.6 s while loading; content replaces it without a slide. Drawer slides in from the right
(`--dur-3`, `--ease-out`) and out in `--dur-2`; the command palette scales from .98 in `--dur-2` and leaves in 120 ms. KPI link cards lift 2 px on hover.
Toasts enter from 16 px below with `--ease-spring`; alarm toasts do not auto-dismiss. Charts do not animate on data refresh.

### Entrance, sequence and swap (booth, v2)
Tokens (tokens.css): `--ease-emph` `cubic-bezier(.22,1,.36,1)`, `--ease-exit` `cubic-bezier(.4,0,1,1)`, `--blur-in` 6px,
`--rise` 10px, `--stagger` 40ms, `--seq-gap` 160ms, `--dur-fade` 120ms. Keyframes: `ov-enter`, `ov-swap-in`, `ov-swap-out`,
`ov-fade-in`.
- **Enter** = opacity + translateY(var(--rise)) + scale .98 + blur(var(--blur-in)) → none, `--dur-3`, `--ease-emph`.
  Booth surfaces never overshoot: in the patient app `--ease-spring` is remapped to `--ease-emph` on `.pw-shell`;
  `--ease-spring` stays for console toggles only (segmented thumb in ops).
- **Container first**: inline content starts `--dur-1` after its bubble or card. Stagger is `min(i,5) × --stagger (40ms)`.
- **Swap, never cut**: text or label changes = old `ov-swap-out` (`--dur-1`, `--ease-exit`) + new `ov-swap-in` (`--dur-2`)
  in one grid cell, with the width held.
- **State-driven sequences** (readback ticks, sign → signed): steps follow real state, one at a time, with a gap of
  `--seq-gap` 160ms. Each step ≤ `--dur-2`. **Approved exception to rule 2**: the six-item limit does not apply because
  the patient's own progress (reading, scrolling, speaking) paces them, not a timer. Never fake progress, and a sequence
  never gates an action (signing works with no row ticked).
- **Shared element**: a tapped chip becomes the patient's bubble through the View Transitions API (`pw-echo`), feature
  detected. Without it: the bubble enters from 8 px. Reduced motion: cut.
- **Discrete exits** use `@starting-style` + `transition-behavior: allow-discrete` (dialogs, sheets), with a keyframe fallback
  where `@starting-style` is unsupported.
- **Celebration**: only SuccessMark's soft burst plus one 600 ms green ring on the sign button. No confetti, except the one
  burst at the adult finish on the stage (owner, 2026-12-26, revising decisions 78/79): once, within 3 s, never after a
  red-flag fact or the RED core, never under reduced motion or low power; children keep their stars.
- **Reduced motion**: `--dur-*`, `--blur-in`, `--rise` and `--seq-gap` collapse to 0. Only opacity crossfades of at most
  `--dur-fade` (120 ms) remain. `data-perf="lite"` removes blur only.
- **Announce state, not motion**: every sequence ends in one polite `role="status"` message. The motion never carries meaning alone.
- **While the assistant speaks** nothing moves except the speaking indicator; the thinking orb is the only loop in the chat.
