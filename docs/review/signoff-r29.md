# Sign-off draft: sim round 29 (S1, S2, L1)

**Status: signed 2026-12-22 by the clinical owner (clinician role), revision 29, decision 130: S1 and S2 (the shorter line "Yanıtlanmadı: {yanitlar}"). L1 and the optional read-back line not signed.** (Historical draft text follows.) The shipped signed packs, reader words and the
booth's signed gating stay in use until the clinical owner signs. `content/packs/SIGNOFF.md` is left for the
owner: no row, no hash and no signature is recorded here. The revision number is given when it is signed.

Found in sim round 29 (`docs/handoff/sim-review-r29.md`, PR #273). The code-only fixes of the same round
(told injury vs a repeated "düşmedim" behind a switch, the 0–10 loop after "orta"/"hafif", the noroloji
diabetes question after "no long-term illness", contact details in the stored free text) are in the
round-29 fixes PR; this file lists only what needs the owner.

## To sign

| # | What | Now (shipped) | Proposed (draft) |
| --- | --- | --- | --- |
| S1 | Booth switch `booth_service.R29_TOLD_INJURY_KEPT` (code, default **off**) | A sprain or blow told in the story ("dizim burkuldu", "bileğimi burktum", "incittim", "çarptım"), then "düşmedim" at the told-check "Anlattığınıza göre: Yakın zamanda yaralanma: Evet. Doğru mu?": the "düşmedim" is not read and the check is asked again (revision 28). A later "Bilmiyorum" is recorded as the patient's unknown: `recent_injury` = `unknown`, the injury module (`limb_cold_numb`, `severe_bleeding`, `fall_head_strike`, `cannot_bear_weight`) is never opened (P27) | Switch **on**: after at least one unread "düşmedim" at that check, a "Bilmiyorum" keeps the told injury as the answer (`recent_injury` = `yes`, marked `told_kept`, `uncertain`, and checked again in the end check), so the limb red flags follow. Never when a reply denies the injury itself with a signed recent-injury verb in the signed negative ("burkmadım", "dizim burkulmadı", "incinmedi", "çarpmadım", "incitmedim": revision 24 W4 / revision 28 V1 verbs, no new word); never without a told injury verb in the story; never for a told fall ("düştüm": "düşmedim" still contradicts it); a plain "Hayır" stays the patient's own no |
| S2 | A doctor line for a YELLOW raised by an unanswered red flag (pack text, Turkish, staff only) | The eight rules below have no `staff_note_tr`: the staff see the level and the rule id; the red flag is listed only among "Şu konularda bilmediğini söylüyor: …" next to the sibling counts (P37; adults P5, P13, P19, P28) | Add `staff_note_tr: "Yanıtlanmamış uyarı belirtisi: {yanitlar}"` to each rule. `{yanitlar}` is the signed slot of pack revision 16 (sign-off item 2, filled by `staff_view._matched_answers_tr`): the signed label of each red flag left unknown, with "(bilinmiyor)" |
| L1 | Reader word for `child_dehydration` (carried from revision 28, not signed then) | "çişi normal, su içiyor" is not read ×3, then `unknown` (YELLOW since revision 28 P1) | as drafted in `docs/review/signoff-r28-ped.md` L1, unchanged |

### S1: why it needs the owner

With the switch on, the booth records a "yes" the patient did not say at that question: the told value of the
story stands in for their "Bilmiyorum". `recent_injury` is read by a signed YELLOW rule (ortopedi
`y_injury_blood_thinner`) and a signed staff line (`d_fall_hip_no_weight`), and it opens the injury and
bleeding modules. That is a change to how a told fact becomes an answer (P2), so it is not switched on
without a signature. Escalation only: it asks more red flags and can only add a YELLOW, never lower one; the
patient sees the value in the end check and can correct it there.

Optional, needs words (not drafted as text to sign here): the review's read-back that names the told event on
an unread "düşmedim" ("Düşmediniz, anladım. Dizinizi burktuğunuzu söylediniz, doğru mu?"). With it the
patient gets a cue before any "Bilmiyorum"; it is a new patient-facing line (clip, en/ar/ru).

Built and tested off and on: `services/api/tests/test_r29_flow.py` (S1 tests),
`packages/protocols/tests/test_r29_safety.py` (`injury_denied`). To switch on after signing: set
`R29_TOLD_INJURY_KEPT = True` and keep the tests' "on" cases as the shipped ones.

### S2: the rules and the line as the staff would see it

| Rule | Pack file (departments) | Example as rendered |
| --- | --- | --- |
| `y_child_red_flag_unknown` | `common_cocuk.yaml` (pediatri) | Yanıtlanmamış uyarı belirtisi: Sıvı kaybı belirtileri (bilinmiyor) |
| `y_red_flag_unknown` | each department pack that has it (18: beyin_cerrahisi, dahiliye, dermatoloji, dis_hekimligi, endokrinoloji, enfeksiyon_hastaliklari, gastroenteroloji, genel_cerrahi, gogus_hastaliklari, goz_hastaliklari, kadin_dogum, kalp_damar_cerrahisi, kardiyoloji, kulak_burun_bogaz, noroloji, ortopedi, tibbi_onkoloji, uroloji) | Yanıtlanmamış uyarı belirtisi: Yaralı uzuvda soğukluk veya his kaybı (bilinmiyor) (ortopedi); … Ani konuşma güçlüğü (bilinmiyor), Hayatının en şiddetli baş ağrısı (bilinmiyor) (noroloji) |
| `y_allergy_reaction_unknown` | `common.yaml` (every adult department) | Yanıtlanmamış uyarı belirtisi: Yüzde, dudakta veya dilde ani şişlik (bilinmiyor) |
| `y_self_harm_unknown` | `common_genel.yaml` | Yanıtlanmamış uyarı belirtisi: Kendine zarar verme düşüncesi (bilinmiyor) |
| `y_harm_to_others_unknown` | `psikiyatri.yaml` | Yanıtlanmamış uyarı belirtisi: Başkasına zarar verme düşüncesi (bilinmiyor) |
| `y_cp_ddx_red_flag_unknown` | `ddx_chest_pain.yaml` | Yanıtlanmamış uyarı belirtisi: Birden başlayan, yırtılır gibi göğüs ya da sırt ağrısı (bilinmiyor) |
| `y_ha_ddx_red_flag_unknown` | `ddx_headache.yaml` | Yanıtlanmamış uyarı belirtisi: Bir dakika içinde en şiddetli hâline ulaşan baş ağrısı (bilinmiyor) |
| `y_abd_ddx_red_flag_unknown` | `ddx_abdominal_pain.yaml` | Yanıtlanmamış uyarı belirtisi: Karın ağrısıyla bayılma ya da ayağa kalkınca bayılacak gibi olma (bilinmiyor) |

The examples were rendered with the shipped `_matched_answers_tr` over the shipped rules. The owner may prefer
the shorter "Yanıtlanmadı: {yanitlar}" ("Yanıtlanmadı: Sıvı kaybı belirtileri (bilinmiyor)"); either is one
line per rule, the same words in every pack.

Safety: no rule's `when` changes, no level changes, nothing patient-facing (staff notes are Turkish, never
shown, spoken or translated, never triage). When signed, every pack hash above changes (the signed table of
`content/packs/SIGNOFF.md`) and the en/ar/ru `source_sha256` of the edited packs is re-pinned (no translated
text changes).

## Checked, nothing to sign

- **"çişi normal" (item 5 of the round's fix list).** The signed two-part reading (revision 24 U1) already
  reads "çişi normal" as a denial of the urine part ("normal" is one of its signed fine words). A checked "no"
  needs the other part denied too, with signed words: "ağzı da ıslak" (revision 24 W5) or "ağlayınca gözyaşı
  geliyor" (revision 28 L2). "çişi normal" alone leaves the mouth-and-tears part unanswered, so it is not read,
  by design. "çişi normal, su içiyor" needs L1 above; no unsigned reader word was added.
- **The 0–10 loop after "orta"/"hafif" (N12)** is fixed in code with the signed words only: the reply is read
  with the signed options and aliases of `severity_verbal` (pack revision 20, sign-off item 8), recorded as the
  signed "Bilmiyorum" on the 0–10 item (which opens the verbal question, `t_severity_verbal`), and the word is
  kept as the told verbal severity, checked at the end. No new word.
