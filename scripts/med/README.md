# Medical Directorate gates (owner decision 205)

Test sentences and probes the two Directorate reviewers run on every reader or pack change before they approve it.
They contain only made-up test sentences: no patient data, no names.

## Reader gates (run from the repository root of the sha under review)

    scripts/med/run_gates.sh > /tmp/gates-<sha>.txt
    diff /tmp/gates-<approved sha>.txt /tmp/gates-<sha>.txt

- `offneg.py`: every yes/no red flag and RED-rule input (about 350 items) x off-topic negations that carry a label word
  as a modifier («kan şekerim yok», «ilaç alerjim yok», «ağrı kesici almadım» …), the bare forms («kan mafi», «kan yok»),
  and an `INV` block of loss-of-function red flags where a negated function affirms the flag («hiç çiş yapmıyor»,
  «birden göremiyorum», «bacağımı hissetmiyorum», «idrarım yok», «oynamıyor hiç» …).
  **Pass:** `inversions toward-no 0`, `controls failed 0` (plain denials stay no; a bare «hissetmiyorum» / «görmüyorum» gives no reading), and `toward-no` no higher than the last approved sha (the only allowed case is
  «kan sulandırıcı kullanmıyorum» -> no on on_blood_thinner).
- The other `*.py` files are probe sets (litotes, self-harm phrasing, pre-eclampsia inputs, rev 38/40 child items,
  blood thinner, missed dose, off-topic "vardı" stories, control denials). **Pass:** compared with the last approved sha,
  no reading moves toward "no" on a red flag or a RED-rule input, and no on-topic yes is lost.
- `bare_m2.py` (second reviewer's gate): label words x «X yok / X mafi / X yoktur / hayır X yok»; usage
  `python scripts/med/bare_m2.py items.json out.json` from the repository root, then compare two runs.

## Pack gates (run anywhere in the repository)

    python3 scripts/med/union.py <side A ref> <side B ref> <candidate ref>     # red flags and RED/YELLOW rules lost or changed
    python3 scripts/med/unknown.py <side A ref> <side B ref> <candidate ref>   # unknown-rule and RED-rule leaves lost
    python3 scripts/med/tiers.py <side A ref> <side B ref> <candidate ref>     # red-flag tier, text and RED script changes

**Pass:** nothing lost except what a signed decision retires (e.g. decision 201: child_bilious_vomit into child_green_vomit).

## Rule
A change that moves any red-flag or RED-input reading toward "no", or removes or weakens a red flag, a RED rule, an
unknown rule or a red confirmation, is refused (MEDICAL-DIRECTORATE.md, safety floor).
