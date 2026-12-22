# RB-68: patient sizes, words to sign (2026-12-22)

The patient changes the size herself with one control; the answer pictures grow with the text (`apps/patient-web/src/lib/textSize.ts`).

Already signed and reused, nothing new: "Yazı boyutu" (the group), "Yazıyı küçült", "Yazıyı büyüt" (`textSize.*`,
the chat view's toggle) and "Konuşma hızı" with its slower and faster buttons (RB-31). These sit in the summary
sheet: the text size from today, three stops (as designed, large, larger). The choice lasts for the patient's
session only, and `resetBooth()` wipes it (RB-66).

## One control for text and pictures (round 9)

The owner asked for ONE size control that changes the text and the pictures together. The summary sheet shows
one row: "Yazı boyutu" with − and + (signed words) and three dots for the stop; the pictures follow the text.
The separate picture control and its draft words ("Resim boyutu", "Resimleri küçült", "Resimleri büyüt") are
removed. Names for the three stops, or a new row label naming both text and pictures, wait for the owner's
words; until they are signed the row keeps "Yazı boyutu".

## Admin defaults (Settings › Mascot and sound, live)

- `stage.text_size_default`: `normal` / `large` / `larger`, the stage's text size before the patient changes it.
- `stage.icon_size_default`: the smallest picture size; the pictures follow the text above it.
