# Sign-off draft: pediatric unknown red flags and dehydration reader words (sim review r28 R2)

**Status: signed 2026-12-22 by the clinical owner (clinician role), revision 28, decision 128: P1, L2 and V1 ("incit"). L1 not signed.** (Historical draft note follows.) Nothing below is active. The shipped signed
`content/packs/common_cocuk.yaml` 0.1.5 (sha256 `65e39b0e8ef02b215e86bfacfa299c5d0b94d0a3660becffd4a8c99778146918`) and
the signed reader words of revision 24 stay in use until the clinical owner signs. `content/packs/SIGNOFF.md` is
left for the owner: no row, no hash and no signature is recorded here. The revision number is given when it is
signed.

Found in sim round 28 (`docs/handoff/sim-review-r28.md`, R2): in pediatri a child red flag left `unknown` raises no
YELLOW unless it is the stiff neck or the rash, and "çişi normal, su içiyor" to the dehydration red flag was not
read three times, so it ended `unknown` with nothing raised (P34; P16 the same for lethargy). With a severity under 8
that child goes GREEN with an unanswered dehydration red flag. The adult packs list their red flags in
`y_red_flag_unknown`.

## To sign (word for word)

| # | What | Old | New (draft) |
| --- | --- | --- | --- |
| P1 | `common_cocuk` YELLOW rule `y_child_red_flag_unknown` (pack 0.1.5 → 0.1.6) | `child_stiff_neck` or `child_non_fading_rash` = `unknown` | also `child_dehydration`, `child_lethargy`, `child_breathing_difficulty`, `child_seizure` = `unknown` (any one) |
| L1 | Reader word for `child_dehydration` ("… daha az çiş yapıyor mu, ya da ağzı çok kuru ve ağlarken gözyaşı gelmiyor mu?") | "su içiyor" not read | "su" / "suyu" / "suyunu" / "sıvı" / "sıvıyı" with "içiyor" / "içiyo" / "içebiliyor" denies the second part ("ağzı çok kuru ve ağlarken gözyaşı gelmiyor"). With the first part denied too ("çişi normal, su içiyor") it is a **checked** "no". Negated ("su içmiyor") never denies; "su içiyor" alone (the urine part unsaid) is no reading |
| L2 | Reader word for the same item | "ağlayınca gözyaşı geliyor" is read as a checked **yes** (its words "gözyaşı" and "gel…" match the red-flag part; over-triage, safe side) | "gözyaşı" / "gözyaşları" with "geliyor" / "geliyo" / "akıyor" / "akıyo" denies the tears part: "çişi normal, ağlayınca gözyaşı geliyor" is a checked "no"; "gözyaşı gelmiyor" stays a yes |

Clinical note for L1: drinking well does not by itself say the mouth is wet or that tears come. If L1 is not wanted,
P1 alone still makes "çişi normal, su içiyor" safe: after three unread replies the item ends `unknown` and P1 raises
the YELLOW.

Not proposed: `severe_bleeding` `unknown` (no adult pack lists it in `y_red_flag_unknown` either). No new red flag,
no RED rule changed, no patient-facing text, so no clip and no translation text changes (the i18n `source_sha256`
of `common_cocuk` is re-pinned when P1 is signed).

## Where the draft is

- P1: `docs/review/signoff-r28-ped/common_cocuk.yaml`, the whole pack at 0.1.6 with the four rule lines added. It is
  outside `content/packs/`, so neither the API nor the clip build reads it. On signing it replaces
  `content/packs/common_cocuk.yaml` (without its draft header), and the new hash goes into `SIGNOFF.md`.
- L1, L2: `onvizit_protocols.item_vocab.R28_PART_OPPOSITES`, read only while `R28_WORDS_SIGNED` is `True` (it is
  `False`); on signing the flag is removed, as revision 24 removed `R25_WORDS_SIGNED`.
- Tests: `packages/protocols/tests/test_r28_safety.py` (the shipped pack and reader unchanged; the draft pack
  compiles and each of the four unknowns is YELLOW at severity 5; L1 and L2 with the flag on).

## Also needs a word sign-off (not pediatric)

- W4 has no "incit…" verb: "ayağımı incittim" in the story tells no recent injury today (the signed verbs are
  "burk", "incin", "sakatlan", "carp"). Adding "incit" would be a new signed reader word.
