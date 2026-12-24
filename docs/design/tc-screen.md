# The T.C. number screen (booth)

Owner decisions 156 (the orb logo), 168 (booth errors), 190 (the T.C. screen and design pass). Code:
`apps/patient-web/src/stage/StageOnboarding.tsx`, `src/stage/TcSlots.tsx`, `src/brand/OrbTcFill.tsx`,
`src/brand/orbFillSchedule.ts`, `src/app/tc.css`; tests `tests/e2e/tcScreen.spec.ts`, `tests/e2e/orbTcFill.spec.ts`.

## Layout
- One centred column, as wide as the keypad. It holds Viva's greeting (centred), the 11 digit slots, the "Randevunuza
  bakıyorum" line and the keypad (or, after a refusal, the state card that takes the tray). The spacing scales with
  the screen (`clamp()`), with no dead bands.
- Portrait and square: Viva above the column, the whole stack centred. Landscape: Viva on the inline start, the
  column centred, top to bottom too, in the room beside her.
- The Önvizit logo and the Vivax logo stand on one top line on the same baseline. On a wide portrait screen they
  sit at the column's edges. On landscape and square screens the Vivax logo moves to this top line, level with
  Önvizit (decision 190). The Vivax logo itself is unchanged.
- The keypad's panel is a clean squircle (`OrbHalo shape="panel"`): one radius, one subtle edge light, a slowly
  turning tint.

## The number
- 11 rounded slots grouped 3-3-3-2. The digits show as typed (decision 190, as decision 9), also when a refused
  number is kept for a correction. Viva covers her eyes while the number is typed.
- The next slot has a caret and a glow, and filled slots are tinted. A digit pops in, and a wrong number (its
  length, its check digit, no appointment) shakes the row once. Reduced motion: neither.
- A screen reader hears "T.C. kimlik numarası. n/11 hane girildi". After a refusal it also hears the signed line
  of decision 166 with the last two digits. The slots themselves are presentational.
- A refusal is #363's state card in the tray (decision 168); the calm screen handles what the patient cannot fix.

## The colourful Ö
- The Ö of the Önvizit logo becomes a small glass with colour inside. It rocks a few degrees (a damped spring).
  The liquid sloshes the other way a beat later, with waves on its surface that calm, and its hues turn. It rises
  to the brim, the dots fill last, and it settles into the still logo, all in 2.5 s. Only `transform` and
  `opacity` animate.
- When: once on arrival (after the welcome orb), then once every 25–40 s at random while the screen is idle. It
  never plays within 10 s of a key, never while the lookup, a refusal or Viva's hand-over-eyes gesture is
  showing, and never on any other screen (none in the pre-visit, decision 156).
- Reduced motion, or a slow screen (the frame guard): the still logo. Reduced transparency: no glow. It is
  decorative and adds no words.
- Placement: in the logo's own corner, never over the keypad, the slots, the state card or Viva's face, at
  360×640, 768×1024, 960×960, 1280×800, 1920×1080 and 1080×1920 (tested).
