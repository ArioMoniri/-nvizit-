# Booth review 2026-12-23 (#440 code, #442, #444, #446, #447)

Before/after at 1080x1920 (kiosk-portrait), 1920x1080 (kiosk-landscape) and 390x844 (phone), device scale 2,
fixture test data only (tests/e2e/boothReview.spec.ts with REVIEW_SHOTS set).

- `*-error-banner`: #447, the retry on the error banner (before: no button shape; after: a 56 px pill).
- `*-presence`: #447, "Hâlâ burada mısınız?" (before: "Devam ediyorum" had no background; after: real buttons).
- `before/*-history`, `after/*-tools`: #442, the round slot beside the journey. Before, it opened
  "Görüşme geçmişi", a second list of the answers. After, the journey bar is the one way to the answers and
  the slot opens the question page's "Konuşma hızı −/+" and "Yoruldum, burada bitirelim".
- `*-notepad-early`, `*-notepad`: #440, the summary. Before, a small card in her hands with the question-page
  tools under it. After (decision 210), her `notepad_turn` clip plays, then the sharp `notepad_full` still fills the
  screen on the page colour with the summary written on its page, clear of her fingers. The close button shows
  from the first frame.
- `after/*-facts`: the end check on the stage. The facts list scrolls and "Evet, hepsi doğru" stays in view
  under it (it was hidden on the phone).
- `*-top`, `*-question`: the question page (on the phone the round controls were off-screen before).
