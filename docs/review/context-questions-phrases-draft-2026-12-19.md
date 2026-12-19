# Previous-visit context questions: wording for sign-off (RB-46)

Status: DRAFT, NOT SIGNED. Pending clinician sign-off. Nothing in `content/` was changed. These lines are new
clinical wording written after the owner's sign-off of 2026-12-19 (decision 80 covers only the lines that
existed then), so they are NOT loaded for patients until approved.

The draft is `packages/protocols/tests/fixtures/context_questions_tr.draft.yaml`. After sign-off it is copied
to `content/phrases/context_questions_tr.yaml` with `status: signed`. Until then a staging or production install
asks no context question at all (not even the medicine ones); only a test or development install may use the
draft.

`{name}` is a medicine name exactly as written in the previous-visit context. `{span}` is the words of the
context the question is about, exactly as written. `{said}` is the patient's own words.

## Questions the colleague asks

| Key | Text |
| --- | --- |
| `medicine_still_used` | {name} kullanmaya devam ediyor musunuz? |
| `followup_on_mention` | Daha önce {span} not edilmiş. Bununla ilgili bir değişiklik oldu mu? |
| `past_condition_relation` | Daha önce {span} not edilmiş. Bu durum hâlâ devam ediyor mu? |
| `relation` | Bunun bugünkü şikâyetinizle bir ilgisi olduğunu düşünüyor musunuz? Kendi sözlerinizle anlatabilirsiniz. |
| `open_medicines` | Daha önce kullandığınız ilaçlarda değişiklik oldu mu? |
| `open_conditions` | Daha önceki sağlık sorunlarınızda bir değişiklik oldu mu? |

## The answer to "why are you asking me this?"

Bu bilgi hastanedeki kaydınızda geçiyor. Güncel olup olmadığını doktorunuza iletmek için soruyoruz. İsterseniz
bu soruyu geçebilirsiniz.

## Words a model-worded question may use besides the frame words and its span

şu, an, anda, hâlâ, halen, sürüyor, mu, var, mı, mi, mü, ile, için, sonra, sonrasında, nasıl, peki

## Record lines

The doctor's note and the patient story state a confirmed answer with these fixed lines (both voices are in
the draft file). Doctor's voice, medicines:

- Önceki kayıttaki {name}: kullanmaya devam ettiğini belirtti.
- Önceki kayıttaki {name}: artık kullanmadığını belirtti.
- Önceki kayıttaki {name} için hastanın sözü: “{said}”.
- Önceki kayıttaki {name}: kullanıp kullanmadığını bilmiyor.

Patient's voice, medicines:

- Kaydımdaki {name} ilacını kullanmaya devam ediyorum.
- Kaydımdaki {name} ilacını artık kullanmıyorum.
- Kaydımdaki {name} ilacı için şunu söyledim: “{said}”.
- Kaydımdaki {name} ilacını kullanıp kullanmadığımı bilmiyorum.

The lines for conditions, other mentions, the relation to today's complaint and the open questions follow the
same pattern and are listed in the draft file.

## What the clinician is asked to decide

1. The six question frames and the "why" line above.
2. The record lines in both voices.
3. The word list for model-worded questions.
4. The sentence rules that keep a context sentence from being asked (denied, stopped or replaced items, an
   allergy or side effect, another person's history, advice, an instruction): `onvizit_protocols.context_questions`.
