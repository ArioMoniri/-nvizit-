# RB-68: patient sizes, words to sign (2026-12-22)

The patient changes the text size herself; the answer pictures grow with it (`apps/patient-web/src/lib/textSize.ts`).

Already signed and reused, nothing new: "Yazı boyutu" (the group), "Yazıyı küçült", "Yazıyı büyüt" (`textSize.*`,
the chat view's toggle) and "Konuşma hızı" with its slower and faster buttons (RB-31). These sit in the summary
sheet: the text size from today, three stops (as designed, large, larger). The choice lasts for the patient's
session only, and `resetBooth()` wipes it (RB-66).

## New words, NOT signed: shown only with `stage.icon_size_control` on (default off)

A separate picture-size control, for a patient who wants large pictures and normal text. Formal "siz" form:
the buttons are infinitives, like the signed "Yazıyı büyüt".

| Key | tr (to sign) | ar (draft) | en (draft) | ru (draft) |
|---|---|---|---|---|
| `textSize.pictures.group` | Resim boyutu | حجم الصور | Picture size | Размер картинок |
| `textSize.pictures.smaller` | Resimleri küçült | تصغير الصور | Smaller pictures | Мельче картинки |
| `textSize.pictures.larger` | Resimleri büyüt | تكبير الصور | Larger pictures | Крупнее картинки |

The Arabic, English and Russian lines are drafts that need native review, like the other RB-31 lines.

## Admin defaults (Settings › Mascot and sound, live)

- `stage.text_size_default`: `normal` / `large` / `larger`, the stage's text size before the patient changes it.
- `stage.icon_size_default`: the smallest picture size; the pictures follow the text above it.
- `stage.icon_size_control`: shows the separate picture control above (off until these words are signed).
