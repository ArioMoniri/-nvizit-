# Sign-off revision 33: the body map's words (owner decisions 135 and 142)

The approved body-map design (decision 135, prototype r8 with the redrawn hands) is in the booth
(`apps/patient-web/src/stage/BodyMap.tsx`, `src/stage/bodymap/`). Every word it shows is a signed one: the region
names of the signed localisation overlay (decision 123), its `ui` words, and, for the finer parts of the hand and
the words around them, the block `body_map_words` of `content/overlays/localisation_tr.yaml`, which is signed on its
own (its own `approved_sha256`, not part of the overlay's hash, so the signed region list is unchanged).

## Status

- **Hand words (section 1): signed by the clinical owner on 2026-12-22, owner decision 142**; their Arabic
  in the formal plural address (owner decision 146, the Arabic "siz", on the AI-draft basis: "AI translation, to
  be reviewed by a native speaker", `review: ai_draft_native_review_pending`) (recorded on the
  owner-decisions log of the form-fill branch; it reaches main with PR 308). The signature is **not yet recorded in
  the overlay**: this change ships the block with `approved: false`, so the booth still shows the signed broader names.
  Recording a signature belongs to the owner's sign-off step, not to the code change. To switch the words on, set in
  `content/overlays/localisation_tr.yaml`, block `body_map_words`, exactly:

  ```yaml
    approved: true
    signoff: {role: clinician, at: "2026-12-22", decision: 142}
    approved_sha256: 61dce1f6511d5c91af5395a0cd777d1e74f6997544c3f5b75e6979122fe2c7cd
  ```

  (`onvizit_protocols.localisation.body_map_words_sha256` of the words below; a changed word changes it.)
- **The other map words (section 2): not drafted in the overlay, awaiting a later round.** Until then the map
  shows the signed fallback given beside each.

## 1. The hand (decision 142; Arabic formal plural, decision 146), Turkish and Arabic

The finer parts record as the booth's signed regions (the prototype's ROLLUP): the doctor's record, Öykü and
Yakınma are unchanged.

| Code (both sides) | Türkçe | العربية | Records as | Until signed the map shows |
|---|---|---|---|---|
| `el_parmak2` | İşaret parmağı | السبابة | `parmaklar` | Sağ / Sol elin parmakları |
| `el_parmak3` | Orta parmak | الإصبع الوسطى | `parmaklar` | Sağ / Sol elin parmakları |
| `el_parmak4` | Yüzük parmağı | البنصر | `parmaklar` | Sağ / Sol elin parmakları |
| `el_parmak5` | Serçe parmak | الخنصر | `parmaklar` | Sağ / Sol elin parmakları |
| `el_tenar` | Başparmak kökü | قاعدة الإبهام | `basparmak` | Sağ / Sol başparmak |
| `el_hipotenar` | Avucun serçe parmak tarafı | جانب الكف من جهة الخنصر | `el_avuc` | Sağ / Sol avuç içi |

| Key | Türkçe | العربية | Where | Until signed |
|---|---|---|---|---|
| `bm_thumb_side` | Başparmak tarafı | جهة الإبهام | the hand views' thumb edge | no edge word |
| `bm_little_side` | Serçe parmak tarafı | جهة الخنصر | the hand views' little-finger edge | no edge word |
| `bm_your_right_hand` | Sağ eliniz | يدكم اليمنى | a finer hand part's chip | the region name alone |
| `bm_your_left_hand` | Sol eliniz | يدكم اليسرى | a finer hand part's chip | the region name alone |
| `bm_child_right_hand` | Çocuğunuzun sağ eli | يد طفلكم اليمنى | the same, a parent answering | the region name alone |
| `bm_child_left_hand` | Çocuğunuzun sol eli | يد طفلكم اليسرى | the same, a parent answering | the region name alone |

English and Russian were not part of decision 142: those sessions keep the signed broader names.

## 2. Awaiting a later round (prototype wording, not in the overlay)

| Key | Türkçe | العربية | Until signed the map shows |
|---|---|---|---|
| `bm_foot_top`, `bm_foot_sole` | Üstü · Tabanı | الأعلى · الباطن | the two views, named by the signed regions "Sağ ayağın üstü", "Sağ ayak tabanı" |
| `bm_foot_inner`, `bm_foot_outer` | İç yan · Dış yan | الداخل · الخارج | the inner and outer side views are drawn but not offered |
| `bm_tag_top`, `bm_tag_sole`, `bm_tag_inner`, `bm_tag_outer` | Üstten bakış · Tabanı, ayak izi gibi · İç yan, başparmak tarafı · Dış yan, serçe parmak tarafı | من الأعلى · الباطن، مثل أثر القدم · الجانب الداخلي، جهة الإبهام · الجانب الخارجي، جهة الخنصر | the signed region name beside the glyph |
| `bm_foot_inner_edge`, `bm_foot_outer_edge` | İç, başparmak · Dış, serçe parmak | الداخل، جهة الإبهام · الخارج، جهة الخنصر | no edge word |
| `bm_palm`, `bm_back_of_hand` | Avuç içi · Elin üstü | راحة اليد · ظهر اليد | "Sağ avuç içi", "Sağ elin üstü" (signed) |
| `bm_which` | Hangisi? | أيّها؟ | the choices without a title |
| `bm_undo` | Geri al | تراجع | no undo key (the region can be tapped again) |
| `bm_kept` | {region} zaten seçili | {region} مختار بالفعل | "{region} seçildi" (signed) |
| `bm_child_right_side`, `bm_child_left_side` | Çocuğunuzun sağı · Çocuğunuzun solu | يمين طفلك · يسار طفلك | "Sağ tarafta", "Sol tarafta" (signed) |

The foot views' finer parts (inner and outer ankle, the front and the middle of the top of the foot, the big toe and
the other toes, the front of the sole, the arch, the outer edge, the Achilles) are drawn and record as the signed foot
regions (`ayak_bilegi`, `ayak_ustu`, `ayak_parmak`, `taban`, `topuk`); their prototype names (r4 to r7) were never
signed and are not shown.

## 3. Changes to the approved drawing made while porting (review)

- The two sides of the neck (`boyun_yan_sag`, `boyun_yan_sol`, signed, offered by the neck question) had no place on
  r8: the front of the neck is now cut in three along the front edge of each sternocleidomastoid.
- The middle of the low back (`bel_orta`, signed; the signed question asks "Ortada mı?") had no place on r8: it is a
  key beside the map, and "which one?" on the spine offers it between the two sides (a band wide enough for a 56 px
  target does not fit the waist on a phone).
- The sole's outer edge recorded as the top of the foot (`ayak_dis_kenar` → `ayak_ustu`), so a tap on the sole read
  "Sağ ayağın üstü": on the sole it is now part of the sole (`taban`).
- The face lines moved a few units (the brow 3 higher, the under-eye line 1.5 and the cheek | jaw line 6 lower, the
  front of the ear 4 further out, the nose 2 wider), the middle of the upper back 2 wider, so every target keeps
  56 px on a 390 × 844 phone inside the booth's frame (tests/e2e/bodyMapCoverage.spec.ts).
- Regions a question does not offer are drawn greyed and are not tappable; a part of the hand, the foot, the head or
  the abdomen that is not offered records as the offered whole part ("Sağ el", "Bütün baş") and fills as that whole.

## 4. The Arabic body-map lines in the formal plural (owner decision 146), ready to apply

Decision 146: the Arabic body-map lines address the patient in the formal plural (the Arabic "siz"), on the
AI-draft basis (`review: ai_draft_native_review_pending`). The 28 lines and their plural forms are those of
`docs/review/signoff-r34-languages.md` §6 (PR 314). They are signed words of
`content/overlays/localisation_tr.yaml` (`ui.map_invite`, `ui.told_check`, `ui.your_right`, `ui.your_left`, the
Arabic `question`, `question_child` and `question_relative` of the head, face, abdomen, arm, hand, leg, foot, skin
and body areas) and of `content/overlays/body_map_modes_tr.yaml` (`kramer.question`, `burns.question`): a changed
word changes those files' `approved_sha256`, so they change together with the recorded signature (the overlay's
`signoff` and hash under decision 146), in the sign-off step, not in this code change; until then the booth keeps
the signed singular wording. The map itself has no Arabic of its own beyond them: the hand words of section 1 are
already in the plural (يدكم اليمنى، يدكم اليسرى، يد طفلكم اليمنى، يد طفلكم اليسرى).
