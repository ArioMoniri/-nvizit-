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

## Round 10: the size key in the top band, values shown (signed words of decision 129)

- The size controls have a round key of their own in the top band, next to the history key, named with the
  owner-signed "Yazı ve resim boyutu" (decision 129, `textSize.both`; its − and + read "Yazıları ve resimleri
  küçültün" / "Yazıları ve resimleri büyütün"). It opens a small sheet with the two rows: "Yazı ve resim boyutu"
  (the text and the pictures together) and "Konuşma hızı". The rows stay in the summary sheet as well. The
  Arabic, English and Russian words for `textSize.both` are still drafts awaiting their sign-off.
- Each row shows its value: steps that grow toward the + key (mirrored in Arabic, where + stands on the left), the
  current ones in ink. The speech rate also names its stop with the signed RB-31 names ("Yavaş", "Sakin",
  "Önerilen", "Hızlı", "Çok hızlı"). The text size has no stop names until the owner signs them.
- The answer grid's keyboard card and key reuse the signed "Yazarak yanıtla" (`stage.typeAnswer`).
- A card with no picture and no category shows the first letter of its signed name on a neutral disc; "Hiçbiri",
  "Diğer" and "Bilmiyorum" keep their neutral marks, drawn on the same disc at the pictures' size.
