# Protocol packs (DSL v2)

> **Every pack in this directory requires clinical sign-off before the first pilot.**
> This covers all patient-facing wording (`text_tr`, `help_tr`, option texts, clarify templates,
> RED scripts, triage texts), every rule, and every number. Nothing here has been reviewed by a
> physician yet.

The packs are compiled and validated by `onvizit_protocols` (`packages/protocols`). The API loads
them with `PackRegistry.load(Path("content/packs"))`; a pack that fails validation stops the service
from starting.

## Files

| File | Kind | Content |
|---|---|---|
| `common.yaml` | `common` | Core T0 questions every department includes: main complaint, onset, severity, age, sex, pregnancy (age/sex gated), allergies, current medicines, and the severe-bleeding red flag |
| `kardiyoloji.yaml` | `department` | Chest pain at rest > 20 min, chest pain with sweating or breathlessness, fainting |
| `dahiliye.yaml` | `department` | Blood in vomit or stool, sudden severe abdominal pain |
| `noroloji.yaml` | `department` | Sudden one-sided weakness, sudden speech difficulty, worst/sudden headache |
| `gogus_hastaliklari.yaml` | `department` | Severe breathlessness at rest, coughing blood |
| `ortopedi.yaml` | `department` | Cold/numb injured limb, new bladder/bowel control problem with back pain |
| `genel.yaml` | `department` | General fallback (unknown department codes resolve here); self-harm screening |

The file name must equal `pack_id`. Department packs list the common packs they use in `includes`.

## Authoring rules

- **Language.** Turkish, B1 level, `siz` form, one question per screen (at most one `?`), open and
  easy wording. No diagnosis or treatment language: the patient is asked, never told what they have
  or what to do medically. Tests in `packages/protocols/tests/test_content_packs.py` check these.
- **Verbatim text.** Questions and RED scripts are shown and spoken exactly as written. The compiler
  expands numbers and units to words (`20 dakika` → `yirmi dakika`) only for the TTS clip and hashes
  that normalised form; the screen shows `text_tr` byte for byte.
- **Tiers.** `T0` core, always asked. `T1` important, always asked once active. `T2` detail, asked
  while the time budget, fatigue cap and T2 coverage target allow. Budget and "Yoruldum, bitir" only
  ever drop T2.
- **Red flags.** `red_flag: true` items must be `T0` or `T1`, never `multi_choice`, never in a
  `multi_select` group, never skippable. Each needs a `red_rules` entry pointing at a `red_scripts`
  text that starts with "Lütfen hemen görevliye haber verin".
- **Modules and triggers.** Items with `module:` are asked only after a trigger activates the module
  (for example, chest-pain details after "Göğsünüzde ağrı ... var mı?" = Evet).
- **Precedence.** `{before: a, after: b}` means `b` waits until `a` is answered or can no longer be
  asked. Cycles are rejected.
- **Clarify templates.** Shown after the patient taps "Anlamadım". Same verbatim rules.
- **Predicates.** `all`, `any`, `not`, or `item` with one operator: `eq`, `ne`, `in` (string values,
  quoted: write `"yes"`, not bare `yes`), `contains` (multi-choice), `answered`, and the numeric
  `gte`/`gt`/`lte`/`lt`. Unknown items or option codes are compile errors.

## Numbers and sign-off

Every cap, weight and threshold is a signed value:

```yaml
time_cap_s: {value: 600, signoff: "TODO: requires clinical sign-off"}
```

That exact `signoff` string is the only TODO form allowed in the repository
(`scripts/ci/no_placeholders.sh`). When a physician signs a value, replace the string with a record:

```yaml
time_cap_s: {value: 600, signoff: {by: "<physician id>", role: "<speciality>", at: "2027-01-15"}}
```

`PackRegistry.unsigned_values()` lists every value still waiting for sign-off (pack, path, value);
the ops console shows that list. Only `min`/`max` input bounds and `dsl_version` may be plain numbers.

## Checking a change

```bash
cd packages/protocols
.venv/bin/pytest tests/test_content_packs.py tests/properties -q
```

Any edit changes the compiled pack hash (`registry.pack_hash(department)`), which is recorded with
every session and every signed document.
