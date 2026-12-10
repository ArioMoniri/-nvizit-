# Önvizit motion principles

Motion explains change; it never decorates. The booth should feel like a calm person talking with you,
the clinician and ops consoles like a quiet instrument panel.

## Tokens

| Token | Value | Use |
|---|---|---|
| `--dur-1` | 120 ms | hover, press, colour changes, reduced-motion crossfades |
| `--dur-2` | 220 ms | small state changes: selection, segmented thumb, toasts, word fade-in |
| `--dur-3` | 420 ms | larger moves: progress fill, card/question transitions, completion draw |
| `--ease-out` | `cubic-bezier(.2,.8,.2,1)` | default for anything entering or settling |
| `--ease-in-out` | `cubic-bezier(.4,0,.2,1)` | loops (breathing orb, skeleton shimmer) |
| `--ease-spring` | `cubic-bezier(.34,1.36,.64,1)` | one small overshoot for confirmations (thumb, check pop) |
| `motion.spring` (JS) | stiffness 380, damping 34 | framer-motion (`motion/react`) shared-element slides; settles ≈ 380 ms |

JS mirrors live in `tokens.motion` and `@onvizit/ui/motion` (`questionVariants`, `riseVariants`,
`confirmTransition`, `usePrefersReducedMotion`).

## Rules

1. Every transition lasts 120–420 ms. Nothing loops except *live state* indicators (orb, caret, skeleton, typing dots).
2. One thing moves at a time. Stagger lists by 40 ms max; never stagger more than 6 items.
3. Movement distance ≤ 48 px. Scale changes ≤ 3 %. No bounce on anything clinical.
4. Progress never animates backwards (`ProgressHonest` keeps the high-water mark per `resetKey`).
5. **Reduced motion** (`prefers-reduced-motion: reduce` or `<html data-motion="reduce">`): all `--dur-*` become 0,
   loops stop, slides become a 120 ms crossfade (`questionVariants(true)`), the orb no longer scales with the mic level
   (state colour + label still change), the typewriter shows text at once, completion marks appear fully drawn.
6. Colour change is never the only cue; motion is never the only cue either. Every animated state also has a label.

## Choreography

### Question advance (booth)
`QuestionStage` keyed by question id.
1. 0 ms — selected answer confirms (see below).
2. ~420 ms after the tap the app advances. Outgoing content: fade + slide 32 px against the direction, `--dur-2`, `--ease-out`.
3. Incoming content: from 48 px in the direction of travel, scale .98 → 1, blur 2 px → 0, spring (≈ 380 ms), opacity over `--dur-2`.
   The card frame itself does not move (shared-element feel); its height animates with layout spring.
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

### Data surfaces (clinician / ops)
Skeleton shimmer 1.6 s while loading; content replaces it without a slide. KPI link cards lift 2 px on hover.
Toasts enter with the spring from 16 px below; alarm toasts do not auto-dismiss. Charts do not animate on data refresh.
