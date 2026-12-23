# Sign-off: pack revision 38: revisions 31 and 33 reconciled

**Status: signed by the owner in the clinician role on 2026-12-23 (owner decision 201), as proposed.** The pack hashes
are in the signed table of content/packs/SIGNOFF.md (revision 38). The owner's choices: the confirmation lines of
section 2 as drafted (in the packs now); children stay required (T1) in kadın doğum; `child_belly_pain` T1; the cue
"gozyasi yok" names `child_dry_mouth` (pediatri decision table 0.1.3); green vomit is asked once, by the always-asked
`child_green_vomit` (revision 31's `child_bilious_vomit` and its rule are retired); decisions 167 and 169 stay
nöroloji-only, FTR unchanged. The text below is the proposal as signed.

**Clips.** The four Turkish confirmation lines (362 characters) and their en/ar/ru lines need clips: 14 clips, 1,064
characters (the Russian relative's lines are the same text as the main ones). They are listed for rendering and are
not rendered here. Until they are, `services/inference/scripts/verify_manifest.py` reports the four Turkish lines as
missing, and the booth says them with on-demand speech. Under decision 202 (told confirmations spoken by Vida with
the pod's voice) they may be spoken live instead; that path is the Vida work.

Revision 31 (owner decisions 134 and 143, PR #307, on main) and revision 33 (decision 160, with revisions 36 and 37,
decisions 167 and 169, PR #350) were drafted apart: revision 33's branch was built on a main without revision 31.
Both are signed. Merged, they disagree in three places. Revision 38 is the merge with those three reconciled. Every
other change of both revisions is kept as signed.

## 1. `common`: the sister, brother and children counts

| | `siblings_sisters`, `siblings_brothers`, `children_any` |
| --- | --- |
| Revision 31 (D6, decision 134) | T2 (optional), asked of every adult, last, in the family block |
| Revision 33 (decision 151, signed in 160) | T1 and `doctor_completes`: asked only where a department's `tier_overrides` asks them (children block in kadin_dogum at T1; adult sibling counts nowhere) |
| **Proposed (rev 38)** | Decision 151 governs: `doctor_completes`, asked only in kadin_dogum (children, T1 as signed there). Revision 31's T2 stays as the default tier; no department reads it today |

Wording unchanged. Owner's choice: keep `children_any` at T1 in kadin_dogum (proposed, as revision 33 signed it), or
make it T2 there too (revision 31's D6 intent).

## 2. `common_cocuk` `child_dehydration`

| | Question | Told confirmation (decision 152) |
| --- | --- | --- |
| Revision 31 (L1 option b, decision 134; child form decision 143) | Split: `child_dehydration` "Çocuğunuz her zamankinden çok daha az çiş yapıyor mu?" (label "Az çiş yapma"; child: "Her zamankinden çok daha az çiş yapıyor musun?") and `child_dry_mouth` "Çocuğunuzun ağzı çok kuru mu, ya da ağlarken gözyaşı gelmiyor mu?", each RED | none |
| Revision 33 (decision 160) | The old two-part question, unsplit | "Çocuğunuzun her zamankinden çok daha az çiş yaptığını ya da ağzının çok kuru olduğunu ve ağlarken gözyaşı gelmediğini söylediniz. Doğru anladım mı?" |
| **Proposed (rev 38)** | Revision 31's split (the signed clinical fix) | Revision 33's line is dropped (it confirms the old question). New lines below, **not in the pack** until signed: meanwhile a told "yes" gets the generic told check |

New wording to sign (en/ar/ru on the AI-draft basis of decision 144, Arabic in the formal plural). The relative's
line is for a relative who is not the parent ("the child" instead of "your child"); no child item has had one so far,
so the owner may sign the main lines only.

| Item | | Line |
| --- | --- | --- |
| `child_dehydration` | tr | Çocuğunuzun her zamankinden çok daha az çiş yaptığını söylediniz. Doğru anladım mı? |
| | tr, relative | Çocuğun her zamankinden çok daha az çiş yaptığını söylediniz. Doğru anladım mı? |
| | en | You said your child is weeing much less than usual. Is that right? |
| | en, relative | You said the child is weeing much less than usual. Is that right? |
| | ar | ذكرتم أن طفلكم يتبول أقل بكثير من المعتاد. هل هذا صحيح؟ |
| | ar, relative | ذكرتم أن الطفل يتبول أقل بكثير من المعتاد. هل هذا صحيح؟ |
| | ru (and relative) | Вы сказали, что ребёнок мочится намного реже обычного. Это так? |
| `child_dry_mouth` | tr | Çocuğunuzun ağzının çok kuru olduğunu ya da ağlarken gözyaşı gelmediğini söylediniz. Doğru anladım mı? |
| | tr, relative | Çocuğun ağzının çok kuru olduğunu ya da ağlarken gözyaşı gelmediğini söylediniz. Doğru anladım mı? |
| | en | You said your child's mouth is very dry, or no tears come when they cry. Is that right? |
| | en, relative | You said the child's mouth is very dry, or no tears come when they cry. Is that right? |
| | ar | ذكرتم أن فم طفلكم جاف جدًا، أو أن دموعه لا تنزل عند البكاء. هل هذا صحيح؟ |
| | ar, relative | ذكرتم أن فم الطفل جاف جدًا، أو أن دموعه لا تنزل عند البكاء. هل هذا صحيح؟ |
| | ru (and relative) | Вы сказали, что у ребёнка очень сухой рот или нет слёз, когда он плачет. Это так? |

A child answering never gets a told confirmation (the child forms are signed for the questions only), so there is no
"sen" line. Once signed, the lines go into the pack and need clips.

## 3. `fiziksel_tip_rehabilitasyon`: the back-pain red flags

| | Revision 31 (N18, decision 134) | Revision 33 (decision 155, signed in 160) | **Proposed (rev 38)** |
| --- | --- | --- | --- |
| Module | `back_pain` | `back_pain_screen` | `back_pain_screen` (one module) |
| Trigger | `t_back_pain`: pain site "bel" | `t_back_pain_screen`: "bel", right leg or left leg | `t_back_pain_screen` (covers both) |
| Red flags (RED) | `bladder_bowel_change`, `saddle_anaesthesia` | the same two and `weakness_progressive` | all three |
| Other items | `leg_weakness`, `leg_numbness` (T1), YELLOW `y_leg_weakness` | none | kept |
| Told confirmations | none | for the three red flags | kept |
| RED script | `s_red_ftr` | `s_red_fiziksel_tip_rehabilitasyon` | `s_red_fiziksel_tip_rehabilitasyon` (both are the same signed text, so the same clip) |
| `y_red_flag_unknown` | the two red flags | the three red flags | once, the three |

Each RED rule (`r_bladder_bowel_change`, `r_saddle_anaesthesia`, `r_weakness_progressive`) is there once. Both
revisions gave the same outcome to each red flag ("yes" RED, "Bilmiyorum" YELLOW with the staff line), so neither
outcome was stricter. Tests check that every red flag and every RED rule of revision 31 and of revision 33 still exists
in every department and fires on the same answers (`packages/protocols/tests/test_signoff_r38.py`).

Decisions 167 and 169 only changed noroloji (back sites `sirt`/`bel`, `told_opens_only`). This screen was not changed
to match. Owner's choice: also open it on `sirt` and add `told_opens_only` here, or leave it as is (proposed).

## Also found (not one of the three)

pediatri now asks green vomit twice: revision 33's `child_green_vomit` "Çocuğunuz yeşil renkli kusuyor mu?" (every
child) and revision 31's `child_bilious_vomit` "Çocuğunuz yeşil renkte kustu mu?" (after a told belly ache). Both are
RED red flags and both are kept, so no red flag is dropped. Owner's choice: keep both, or keep one (for example
revision 33's, always asked) and retire the other in a later revision.

The pediatri told-flag alert row "hic idrar yapm", "bez kuru", "gozyasi yok" (content/decision/pediatri.yaml, signed)
still names `child_dehydration` only. After revision 31's split, "gözyaşı yok" belongs to `child_dry_mouth`. Both
items are always asked, so nothing is missed, but the told check lands on the urine question. Owner's choice: point
that cue at `child_dry_mouth` in a signed decision-table revision.

The merged flow showed one more interaction: revision 33's always-asked child red flags fill pediatri's question
budget, so revision 31's told belly-ache check (`child_belly_pain`, T2) waited until after the bleeding screen and
the core questions, and the belly red flags with it (they were still asked before the end). Proposed: `child_belly_pain`
T1 (was T2). It is still asked only when the story told it, because its module opens on its own value, and the
wording is unchanged. Its check is first again, as in revision 31.

## Versions

Packs both revisions edited move one step: `common` 0.1.18, `common_cocuk` 0.1.9, `dahiliye` 0.1.13,
`enfeksiyon_hastaliklari` 0.1.6, `fiziksel_tip_rehabilitasyon` 0.1.3, `pediatri` 0.1.4, `uroloji` 0.1.14. Every
department hash changes. The en/ar/ru translations are re-pinned. Apart from the lines in section 2, which are not in
the packs, no translated text is new.
