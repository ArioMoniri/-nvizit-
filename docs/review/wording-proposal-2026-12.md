# Wording proposal for speech, December 2026 (proposal only)

**Status: proposal, not signed. Nothing in `content/packs/` or `content/phrases/` was changed.** The packs
are clinically signed ([content/packs/SIGNOFF.md](../../content/packs/SIGNOFF.md), revision 5). Every row
below needs the clinical owner's approval before it is applied. The machine-readable form is
[wording-proposal-2026-12.yaml](wording-proposal-2026-12.yaml); `scripts/apply_wording_proposal.py` applies
it (dry run by default, see *How to apply*).

## Why

The booth speaks every question aloud (ElevenLabs `eleven_v4`, voice Derya). The owner finds the wording
robotic. Revision 3 already moved the packs to warm `siz` Turkish; what is left is mostly *written* Turkish
that does not *sound* right: long noun chains ("vücudunuzun herhangi bir yerinde"), form words
("Diğer", "geçerli olan", "Birden fazla seçebilirsiniz" after an abstract lead), digits on screen and
parentheses in labels that are read back, "Peki," opening many questions, and a few texts whose grammar
lets the meaning slip (a question particle bound to only one of two conditions, a negative question on a red
flag, a clarify text narrower than its question).

This review is scoped to wording. Structural changes (merging items, new answer kinds) are in
[question-quality-2026-12.md](question-quality-2026-12.md) and are only referenced here.

## Counts

| | Entries (pack × text) | Unique texts |
| --- | --- | --- |
| Spoken texts reviewed (question, help, option, clarify, RED script, triage) | 394 | 264 |
| Labels and section/module/group titles reviewed | 181 | |
| Proposed changes | 186 | 108 |
| of which risk `low` | 30 | |
| of which risk `review` (clinical owner decides) | 12 | 12 |
| Booth phrases reviewed / proposed changes | 28 / 18 | |

Entries count every pack separately: the GREEN/YELLOW triage text sits in all 26 department packs and the
generic RED script in 17, so one rewrite there is many entries.

## Writing rules used

- Short, one idea per sentence; the question first, an explanation (if any) as a second sentence.
- Spoken, not written Turkish: verbs instead of noun chains ("soğuk ter ya da nefes darlığı oldu mu" →
  "soğuk soğuk terlediniz mi, ya da nefesiniz daraldı mı"), active voice ("Bir doktor size … söyledi mi?"),
  everyday words ("büyük abdest", "santim", "tutulmak"), `siz` form, never childish.
- No medical jargon, no advice, no diagnosis. The RED opening "Lütfen hemen görevliye haber verin" is fixed.
- TTS prosody: commas where a nurse would pause, no parentheses, slashes or abbreviations, numbers as words
  ("sıfır ile on arasında", "yirmi dakika"), the question word next to the verb, at most one question mark.
- "Peki," removed from question openings: the booth's acknowledgement phrases already make the transition,
  and the same lead word on every question is what makes it sound scripted.
- Same meaning. Where a rewrite could change what a "yes" means, the row is marked `review`.

**Risk column.** `none`: same meaning, only form. `low`: same clinical intent, wording shifts (a gloss, an
example, a clearer conjunction); a reviewer should read it. `review`: the answer could change for some
patients (scope widens or a polarity/conjunction is fixed); the clinical owner must decide. **RF** marks a red
flag item; red flags stay explicit yes/no questions in every proposal.

## The ten most important rewrites

| # | Pack · item | Current | Proposed | Why it matters | Risk |
| --- | --- | --- | --- | --- | --- |
| 1 | `kardiyoloji` · `chest_pain_present` question | Göğsünüzde ağrı, baskı ya da sıkışma gibi bir his var mı? | Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? | 'var mı' asks only about now: a patient whose pain comes and goes (pain-free at the booth) can say 'hayır' and close the chest-pain module with two red flags. 'oluyor mu' covers both. Scope widens: clinical sign-off required. | review |
| 2 | `common_cocuk` · `child_dehydration` question **RF** | Çocuğunuz her zamankinden çok daha az çiş yapıyor mu, ya da ağzı çok kuru ve ağlarken gözyaşı gelmiyor mu? | Çocuğunuz her zamankinden çok daha az çiş yapıyor mu, ya da ağzı kupkuru olup gözyaşı olmadan mı ağlıyor? | The signed text ends in a negative question ('gözyaşı gelmiyor mu?'): 'Evet' can be heard as 'no tears' or 'tears come', which is dangerous on a red flag. The proposal is phrased positively and keeps 'dry mouth AND no tears'. Answer behaviour changes, so the owner must confirm. | review |
| 3 | `common` · `onset_amount` question | Yaklaşık ne kadar önce başladı? Sadece sayıyı söylemeniz yeterli. | Yaklaşık kaç gün, hafta, ay ya da yıl oldu? Sayıyı söylemeniz yeterli. | 'Sadece sayıyı söylemeniz yeterli' made no sense on its own (the staging feedback). Naming the units reminds the patient what to count. Lasting fix: one duration question (question-quality merge 1). | low |
| 4 | `dahiliye` · `abd_sudden_severe` question **RF** | Karın ağrınız birden başladı ve çok mu şiddetli? | Karın ağrınız birden başlayan, çok şiddetli bir ağrı mı? | In the signed text the question particle binds only to 'şiddetli' ('başladı ve çok mu şiddetli'). The proposal binds both conditions (sudden AND very severe) to one question, as in gastroenteroloji. If the owner wants 'or', that is a separate decision (question-quality). | low |
| 5 | `kardiyoloji` · `syncope` clarify **RF** | Son günlerde birden yere düşüp kendinizi kaybettiğiniz oldu mu? | Son günlerde bir an için kendinizi kaybettiğiniz oldu mu? Yere düşmemiş olsanız bile. | The signed clarify says 'yere düşüp' and narrows the main question (fainting while seated drops out). The proposal returns to the main question's meaning. Red flag: sign-off required. | review |
| 6 | `common` · `current_medicines` clarify | Her gün veya sık sık içtiğiniz bir ilaç var mı? | Her gün ya da sık sık kullandığınız bir ilaç var mı? İğne, sprey ya da krem de olabilir. | The signed clarify says 'içtiğiniz' (that you swallow) and narrows the main question: insulin, inhalers and creams drop out. The proposal restores the meaning of the main question; scope widens, so the clinical owner must confirm. | review |
| 7 | `noroloji` · `sudden_one_side_weakness` question **RF** | Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma oldu mu? | Vücudunuzun tek tarafında birden güçsüzlük ya da uyuşma oldu mu? Yüzünüzde, kolunuzda ya da bacağınızda olabilir. | The signed text can be heard as 'one side of your arm'. The proposal puts the one-sided condition first and lists the places in a second sentence. Red flag: stays yes/no. | low |
| 8 | `dahiliye` · `blood_vomit_stool` question **RF** | Kusmuğunuzda kan veya dışkınızda kan ya da kapkara renk gördünüz mü? | Kustuğunuzda kan geldi mi, ya da dışkınız kanlı veya simsiyah oldu mu? | 'Kusmuğunuzda kan veya dışkınızda kan ya da kapkara renk' is a long noun chain. All three findings (bloody vomit, bloody stool, black stool) kept. Red flag: stays yes/no. | low |
| 9 | `common` · `severity` question | Şu anda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz demek. | Şikâyetiniz şu anda ne kadar şiddetli? Sıfır ile on arasında bir sayı söyleyin. Sıfır hiç yok, on ise dayanılmaz demek. | Adds the subject (the old text had none and sounded detached after the previous question). Numbers as words; one sentence says how to answer. | none |
| 10 | `common` · `pain_qualities` option `yanici` | Yanıcı | Yanar gibi | 'Yanıcı' means flammable in Turkish; wrong word. | none |

## Flagged for clinical review

These can change who answers "yes" (questions, clarify texts) or what the clinician reads (labels). Each needs
an explicit decision by the owner: approve, reject (`status: rejected` in the YAML) or edit:

- `common` `diabetes` (label): The parenthesis and the term ('Diyabet') stumble in the spoken read-back. The label also appears in the clinician summary; owner to decide.
- `common` `height_cm` (label): '(beyan)' means nothing to the patient and is read aloud. 'Self-reported' belongs in a clinician-only field.
- `common` `weight_kg` (label): '(beyan)' means nothing to the patient and is read aloud. 'Self-reported' belongs in a clinician-only field.
- `common` `gravida` (label): Parenthesised term is read aloud. Changes the clinician label.
- `common` `parite` (label): Parenthesised term is read aloud. Changes the clinician label.
- `common` `abortus` (label): Parenthesised term is read aloud. Changes the clinician label.
- `common` `dc_count` (label): 'D&C' is spelled out letter by letter by TTS. Changes the clinician label.
- `common` `current_medicines` (clarify): The signed clarify says 'içtiğiniz' (that you swallow) and narrows the main question: insulin, inhalers and creams drop out. The proposal restores the meaning of the main question; scope widens, so the clinical owner must confirm.
- `common_cocuk` `child_dehydration` (question): The signed text ends in a negative question ('gözyaşı gelmiyor mu?'): 'Evet' can be heard as 'no tears' or 'tears come', which is dangerous on a red flag. The proposal is phrased positively and keeps 'dry mouth AND no tears'. Answer behaviour changes, so the owner must confirm.
- `kardiyoloji` `chest_pain_present` (question): 'var mı' asks only about now: a patient whose pain comes and goes (pain-free at the booth) can say 'hayır' and close the chest-pain module with two red flags. 'oluyor mu' covers both. Scope widens: clinical sign-off required.
- `kardiyoloji` `syncope` (clarify): The signed clarify says 'yere düşüp' and narrows the main question (fainting while seated drops out). The proposal returns to the main question's meaning. Red flag: sign-off required.
- `ortopedi` `hot_swollen_joint` (question): The signed 've' requires all three findings; a patient with two says 'hayır'. 'ya da' makes the yellow rule fire more often. The owner must choose the intent (question-quality).

Also for the owner, not proposed as text (cannot be fixed by wording alone):

- `ortopedi.cannot_bear_weight`: the rule fires on "hayır" while the question asks about the leg *and* the arm;
  split by `pain_location` (question-quality review). Kept as is.
- `uroloji.urinary_retention`: a negative ability question on a red flag. Turkish answers it "Evet, yapamıyorum",
  but some patients answer the opposite way. Recommend the engine reads back RED answers before alerting
  ("Yani şu anda hiç idrar yapamıyorsunuz, doğru mu?").
- `kardiyoloji.cp_radiation` is single choice: pain spreading to the arm *and* the jaw cannot be recorded.
- Label changes (`Diyabet (şeker hastalığı)`, `(gravida)`, `(D&C)`, `(beyan)` …) are proposed because labels are
  read back to the patient; they are also the clinician's label. A separate clinician label field would remove
  the conflict (engine change).

## Yes/no screening questions

Every `yes_no` item stays `yes_no` in this proposal: the script only changes text, never `kind`, so no rule,
trigger or option code changes. Within that limit the questions were softened ("oluyor mu", "hiç", verbs
instead of noun lists, explanations moved to a second sentence).

**Must stay explicit yes/no (safety).** Never grouped, merged into multi-select, or filled from free text:

- `common`: `severe_bleeding`
- `common_genel`: `self_harm_thoughts`
- `common_cocuk`: `severe_bleeding`, `child_lethargy`, `child_breathing_difficulty`, `child_dehydration`, `child_seizure`
- `beyin_cerrahisi`: `sudden_one_side_weakness`, `bladder_bowel_change`
- `dahiliye`: `blood_vomit_stool`, `abd_sudden_severe`
- `dermatoloji`: `rash_with_mouth_eye_sores`, `sudden_face_swelling`
- `dis_hekimligi`: `face_neck_swelling_airway`
- `enfeksiyon_hastaliklari`: `fever_stiff_neck`, `fever_non_fading_rash`
- `gastroenteroloji`: `blood_vomit_stool`, `abd_sudden_severe`
- `genel_cerrahi`: `severe_pain_rigid_abdomen`, `vomiting_blood`
- `gogus_hastaliklari`: `breathless_at_rest`, `coughing_blood`
- `goz_hastaliklari`: `sudden_vision_loss`, `painful_red_eye_vision`, `chemical_eye_injury`
- `kadin_dogum`: `preg_vaginal_bleeding`, `preg_severe_abdominal_pain`, `preg_reduced_movements`, `preg_fluid_leak`
- `kalp_damar_cerrahisi`: `cold_painful_limb`, `tearing_chest_back_pain`
- `kardiyoloji`: `cp_rest_20min`, `cp_sweat_breath`, `syncope`
- `kulak_burun_bogaz`: `breathing_difficulty_noisy`, `cannot_swallow_saliva`
- `noroloji`: `sudden_one_side_weakness`, `sudden_speech_difficulty`, `worst_headache`
- `ortopedi`: `limb_cold_numb`, `bladder_bowel_change`
- `psikiyatri`: `harm_to_others`
- `tibbi_onkoloji`: `fever_after_chemo`
- `uroloji`: `urinary_retention`, `sudden_testicular_pain`
- Not red flags but feeding a RED rule or opening a red-flag module, so also kept explicit: `pregnancy`
  (common, common_cocuk), `infant_under_3_months`, `child_fever`, `recent_chemotherapy`, `chest_pain_present`,
  `headache_present`, `abdominal_pain` (dahiliye), `fever_present` (dahiliye, enfeksiyon_hastaliklari),
  `recent_injury` (ortopedi), `cannot_bear_weight` (polarity).

**Softer, grouped or open forms (structural; not in the YAML, need a DSL/rule change and sign-off).** All are
clinically equivalent only if the listed rule is rewritten to read the new item:

| Pack | Items | Proposed form | Rule impact | Risk |
| --- | --- | --- | --- | --- |
| `common` | `chronic_illness`, `chronic_illness_list`, `diabetes`, `hypertension` | One multi-select: "Bir doktor size daha önce bunlardan birini söyledi mi?" (question-quality merge 3) | None read them | low |
| `common` | `allergies` + `allergy_list`, `current_medicines` + `medicine_list`, `previous_surgery` + `surgery_list` | Yes/no kept, with "Varsa adını da söyleyebilirsiniz." so one reply fills both (reply facts) | Triggers unchanged | low |
| `common` | `onset`, `onset_unit`, `onset_amount` | Open: "Şikâyetiniz ne zamandır var?" parsed into a duration (merge 1) | `t_onset_detail` derived from the duration | review |
| `dahiliye` | `weight_loss`, `fatigue` | Multi-select: "Son zamanlarda bunlardan hangileri oldu?" | None read them | low |
| `gogus_hastaliklari` | `night_sweats`, `weight_loss` (and `fever`) | Multi-select "Son zamanlarda bunlardan hangileri oldu? Ateş, gece terleme, kendiliğinden kilo verme." | `y_fever_dyspnea` reads `fever`: needs `contains` | review |
| `kardiyoloji` | `palpitations`, `exertional_dyspnea`, `leg_swelling` | Multi-select "Bunlardan hangileri oluyor?" | `y_palpitations_dyspnea` needs `contains` on both; tiers differ (T1/T2) | review |
| `noroloji` | `numbness_tingling`, `memory_change` | Multi-select "Son zamanlarda bunlardan hangilerini fark ettiniz?" | None read them | low |
| `ortopedi` | `night_pain`, `morning_stiffness` | Multi-select "Ağrınızla ilgili bunlardan hangileri oluyor?" | None read them | low |
| `dahiliye` | `fever_days` | Open duration ("Ateşiniz ne zamandır var?") | `y_long_fever` reads days: parser must give days | review |

## Shared texts (many packs)

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `GREEN` | triage | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. | Sorularımız bu kadar, çok teşekkür ederiz. Lütfen sıranızı bekleyin. Sıranız gelince sizi çağıracağız. | Says it is over first; three short sentences, one idea each. Same meaning. | none |
|  | | *in 26 packs* | | | |
| `YELLOW` | triage | Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız. | Sorularımız bu kadar, çok teşekkür ederiz. Lütfen sıranızı bekleyin. Sıranız gelince sizi çağıracağız. | Must stay identical to GREEN (the patient must not hear the green/yellow difference). | none |
|  | | *in 26 packs* | | | |
| `RED` | triage | Lütfen hemen görevliye haber verin. Size hemen yardımcı olacağız. | (keep) | Fixed opening, short and calm. | – |
|  | | *in 26 packs* | | | |
| `s_red_<pack>` | RED script | Lütfen hemen görevliye haber verin. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin. | Lütfen hemen görevliye haber verin. Merak etmeyin, bir görevli hemen yanınıza gelecek. Bu arada oturup dinlenin. | 'Birisi' is vague; 'bir görevli' says who comes. 'Merak etmeyin' gives the warmth of the bleeding script. Fixed opening kept. | none |
|  | | *in 17 packs* | | | |

Pack-specific RED scripts (`s_red_bleeding`, `s_red_child`, `s_red_self_harm`, `s_red_harm_others`) are in
their pack tables below.

## Per pack

Shared texts above are not repeated. Labels and titles are listed only where a change is proposed; every
other label, section, module and group title was read and kept.

### `common`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `chief_complaint` | question | Sizi bugün buraya ne getirdi? Kendi sözlerinizle kısaca anlatabilirsiniz. | Bugün sizi buraya ne getirdi? Kendi sözlerinizle anlatabilirsiniz. | 'Bugün' first is the natural stress. 'Kısaca' dropped: it tells the patient to hold back (see the question-quality review). | none |
| `chief_complaint` | help | Sizi en çok ne rahatsız ediyorsa onunla başlayın, acele etmeyin. | En çok neyden rahatsızsanız, oradan başlayın. Acele etmeyin. | Two ideas, two sentences; the comma gives a spoken pause. | none |
| `onset` | question | Peki, bu şikâyet ne zaman başladı? | Bu şikâyetiniz ne zaman başladı? | 'Peki,' at the start of many questions sounds scripted; the booth acknowledgements already do the transition. | none |
| `onset` | option `today` | Bugün | (keep) | Short and clear. | – |
| `onset` | option `few_days` | Birkaç gün önce | (keep) | Short and clear. | – |
| `onset` | option `weeks` | Birkaç hafta önce | (keep) | Short and clear. | – |
| `onset` | option `months` | Birkaç ay önce ya da daha da önce | Birkaç ay önce ya da daha eskiden | 'daha da önce' stumbles when spoken; 'daha eskiden' is natural. Same range (months and years). | none |
| `severity` | question | Şu anda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz demek. | Şikâyetiniz şu anda ne kadar şiddetli? Sıfır ile on arasında bir sayı söyleyin. Sıfır hiç yok, on ise dayanılmaz demek. | Adds the subject (the old text had none and sounded detached after the previous question). Numbers as words; one sentence says how to answer. | none |
| `age_years` | question | Kaç yaşındasınız? | (keep) | Short and natural. | – |
| `sex` | question | Cinsiyetiniz nedir? | (keep) | 'Kadın mısınız, erkek mi?' would exclude the third option; the current text is more inclusive. | – |
| `sex` | option `kadin` | Kadın | (keep) | Clear. | – |
| `sex` | option `erkek` | Erkek | (keep) | Clear. | – |
| `sex` | option `belirtmek_istemiyorum` | Belirtmek istemiyorum | (keep) | Clear. | – |
| `pregnancy` | question | Şu anda hamile olma ihtimaliniz var mı? | (keep) | Natural and direct; safety question, stays an explicit yes/no. | – |
| `pregnancy` | help | Bunu, yapılacak tetkiklerin sizin için güvenli olması için soruyoruz. | Bunu, yapılacak tetkikler sizin için güvenli olsun diye soruyoruz. | The old text has two 'için' in a row; 'olsun diye' is spoken Turkish. | none |
| `allergies` | question | Herhangi bir ilaca, yiyeceğe ya da başka bir şeye alerjiniz var mı? | Bir ilaca, yiyeceğe ya da başka bir şeye alerjiniz var mı? | 'Herhangi bir' is form language; removing it shortens the sentence without changing it. | none |
| `allergy_list` | question | Neye alerjiniz var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz. | Neye alerjiniz var? Aklınıza gelen her şeyi söyleyebilirsiniz. | 'söyleyebilir ya da yazabilirsiniz' repeats on every free-text question; the booth intro (voice_or_type) already says it. | none |
| `current_medicines` | question | Her gün ya da düzenli kullandığınız bir ilaç var mı? | (keep) | 'kullandığınız' is kept on purpose: injections, inhalers and creams count ('içtiğiniz' would narrow it). | – |
| `medicine_list` | question | Hangi ilaçları kullanıyorsunuz? Hatırladığınız kadarını söylemeniz yeterli. | (keep) | Natural; 'Hatırladığınız kadarı' lowers the burden. | – |
| `medicine_list` | help | Kutusu yanınızdaysa, ilacın adını üzerinden okuyabilirsiniz. | İlacın kutusu yanınızdaysa, adını üzerinden okuyabilirsiniz. | Subject ('ilacın kutusu') first; easier to follow when heard. | none |
| `severe_bleeding` **RF** | question | Şu anda vücudunuzun herhangi bir yerinde durmayan bir kanama var mı? | Şu anda vücudunuzda durmayan bir kanama var mı? | 'vücudunuzun herhangi bir yerinde' is a long noun chain; 'vücudunuzda' means the same. Red flag: stays yes/no. | none |
| `onset_unit` | question | Peki, bunu gün, hafta, ay ya da yıl olarak düşünürsek hangisi? | Şikâyetiniz başlayalı günler mi oldu, haftalar mı, aylar mı, yoksa yıllar mı? | The old text ('... olarak düşünürsek hangisi?') is abstract. The new one turns the options into a natural question; 'başlayalı' keeps the meaning (time since onset). Structural fix: question-quality merge 1. | low |
| `onset_unit` | option `gun` | Gün | (keep) | Short as an answer. | – |
| `onset_unit` | option `hafta` | Hafta | (keep) | Short as an answer. | – |
| `onset_unit` | option `ay` | Ay | (keep) | Short as an answer. | – |
| `onset_unit` | option `yil` | Yıl | (keep) | Short as an answer. | – |
| `onset_amount` | question | Yaklaşık ne kadar önce başladı? Sadece sayıyı söylemeniz yeterli. | Yaklaşık kaç gün, hafta, ay ya da yıl oldu? Sayıyı söylemeniz yeterli. | 'Sadece sayıyı söylemeniz yeterli' made no sense on its own (the staging feedback). Naming the units reminds the patient what to count. Lasting fix: one duration question (question-quality merge 1). | low |
| `pain_present` | question | Şu anda vücudunuzun herhangi bir yerinde ağrı var mı? | Şu anda vücudunuzda ağrıyan bir yer var mı? | Shorter and closer to speech; same meaning. | none |
| `pain_score` | question | Ağrınıza 0 ile 10 arasında kaç puan verirsiniz? 0 hiç ağrı yok, 10 ise dayanılmaz demek. | Ağrınıza sıfır ile on arasında kaç puan verirsiniz? Sıfır hiç ağrı yok, on ise dayanılmaz demek. | Numbers as words. No time frame added on purpose ('şu anda' would change the meaning). | none |
| `pain_frequency` | question | Ağrınız sürekli mi, yoksa gelip gidiyor mu? | (keep) | Natural and short. | – |
| `pain_frequency` | option `aralikli` | Gelip gidiyor | (keep) | Natural. | – |
| `pain_frequency` | option `surekli` | Sürekli | (keep) | Natural. | – |
| `pain_sites` | question | Ağrınız nerede? Birden fazlasını seçebilirsiniz. | Neresi ağrıyor? Birden fazla yer seçebilirsiniz. | Spoken form, question word first. 'en çok' not added on purpose (it would contradict multi-select). | none |
| `pain_sites` | option `bas` | Baş | (keep) | Short everyday word. | – |
| `pain_sites` | option `boyun` | Boyun | (keep) | Short everyday word. | – |
| `pain_sites` | option `sirt` | Sırt | (keep) | Short everyday word. | – |
| `pain_sites` | option `gogus` | Göğüs | (keep) | Short everyday word. | – |
| `pain_sites` | option `bel` | Bel | (keep) | Short everyday word. | – |
| `pain_sites` | option `karin` | Karın | (keep) | Short everyday word. | – |
| `pain_sites` | option `sag_kol` | Sağ kol | (keep) | Short everyday word. | – |
| `pain_sites` | option `sol_kol` | Sol kol | (keep) | Short everyday word. | – |
| `pain_sites` | option `sag_bacak` | Sağ bacak | (keep) | Short everyday word. | – |
| `pain_sites` | option `sol_bacak` | Sol bacak | (keep) | Short everyday word. | – |
| `pain_sites` | option `tum_vucut` | Tüm vücut | Her yerim | Spoken form. Same clinical meaning; first person differs from the other options on screen, owner to confirm. | low |
| `pain_sites` | option `ameliyat_yeri` | Ameliyat yeri | Ameliyat olduğum yer | Makes clear whose operation. | none |
| `pain_sites` | option `diger` | Diğer | Başka bir yer | 'Diğer' is form language. | none |
| `pain_qualities` | question | Ağrınızı en iyi hangileri anlatıyor? Birden fazlasını seçebilirsiniz. | Ağrınız nasıl bir ağrı? Size uyanları seçebilirsiniz. | Open and warm; 'en iyi hangileri anlatıyor' is form language. | none |
| `pain_qualities` | option `kunt` | Künt | Künt, sızlar gibi | 'Künt' alone is hard; 'sızlar gibi' is the everyday word. The code (clinician label) is unchanged. | low |
| `pain_qualities` | option `yanici` | Yanıcı | Yanar gibi | 'Yanıcı' means flammable in Turkish; wrong word. | none |
| `pain_qualities` | option `batici` | Batıcı | Batar gibi | Spoken form. | none |
| `pain_qualities` | option `derin` | Derin | Derinden gelen | 'Derin' alone is vague. | none |
| `pain_qualities` | option `keskin` | Keskin | Keskin, bıçak gibi | The simile makes it concrete; overlap with 'saplanır gibi' to be checked by the clinician. | low |
| `pain_qualities` | option `yayilan` | Yayılan | Başka yere yayılıyor | Clearer as a verb. | none |
| `pain_qualities` | option `hassasiyet` | Hassasiyet | Dokununca acıyor | 'Hassasiyet' is abstract; 'dokununca acıyor' is the clinical meaning (tenderness). | low |
| `pain_qualities` | option `dolgunluk` | Dolgunluk | Dolgunluk, şişkinlik hissi | 'Şişkinlik' is the everyday word; close but not identical, owner to confirm. | low |
| `pain_qualities` | option `zonklayici` | Zonklayıcı | Zonklar gibi | Spoken form. | none |
| `pain_qualities` | option `saplanici` | Saplanıcı | Saplanır gibi | Spoken form. | none |
| `pain_qualities` | option `sikistirici` | Sıkıştırıcı | Sıkıştırır gibi | Spoken form. | none |
| `pain_qualities` | option `diger` | Diğer | Başka türlü | 'Diğer' is form language. | none |
| `chronic_illness` | question | Daha önce bir doktorun size söylediği, uzun süredir devam eden bir sağlık sorununuz var mı? | Uzun zamandır süren bir sağlık sorununuz var mı? Bir doktorun size daha önce söylediği bir sorunu düşünün. | The long noun chain is split: question first, explanation second. The 'a doctor told you' condition is kept in the second sentence. | low |
| `chronic_illness_list` | question | Bu sağlık sorunlarının adını söyleyebilir misiniz? Hatırladığınız kadarı yeterli. | Bu sağlık sorunları neler? Hatırladığınız kadarı yeterli. | 'adını söyleyebilir misiniz' is indirect; a direct question is more natural. | none |
| `diabetes` | label | Diyabet (şeker hastalığı) | Şeker hastalığı | The parenthesis and the term ('Diyabet') stumble in the spoken read-back. The label also appears in the clinician summary; owner to decide. | **review** |
| `diabetes` | question | Size daha önce şeker hastalığı olduğu söylendi mi? | Bir doktor size daha önce şeker hastası olduğunuzu söyledi mi? | Active instead of passive ('söylendi mi'); more natural when spoken. Same meaning. | none |
| `hypertension` | question | Size daha önce yüksek tansiyonunuz olduğu söylendi mi? | Bir doktor size daha önce tansiyonunuzun yüksek olduğunu söyledi mi? | Active voice; 'tansiyonum yüksek' is the everyday phrase. | none |
| `previous_surgery` | question | Daha önce ameliyat oldunuz mu? | Daha önce hiç ameliyat oldunuz mu? | 'hiç' softens the question in speech; same meaning. | none |
| `surgery_list` | question | Hangi ameliyatları oldunuz? Hatırladığınız kadarını söylemeniz yeterli. | Ne ameliyatları oldunuz? Hatırladığınız kadarı yeterli. | Slightly shorter and more everyday. | none |
| `fall_risk` | question | Bunlardan sizin için geçerli olan var mı? Birden fazlasını seçebilirsiniz. | Günlük hayatta bunlardan size uyan var mı? Birden fazlasını seçebilirsiniz. | Gives context ('günlük hayatta'); 'geçerli olan' is form language. | none |
| `fall_risk` | option `yurume_guclugu` | Yürürken zorlanıyorum | (keep) | First person, natural. | – |
| `fall_risk` | option `gorme_guclugu` | Görmekte zorlanıyorum | (keep) | First person, natural. | – |
| `fall_risk` | option `yardimci_cihaz` | Baston, yürüteç ya da tekerlekli sandalye kullanıyorum | (keep) | First person, natural. | – |
| `fall_risk` | option `dusme_oykusu` | Son bir yıl içinde düştüm | Son bir yılda düştüğüm oldu | Spoken form; 'içinde' is redundant. | none |
| `fall_risk` | option `hicbiri` | Hiçbiri | (keep) | First person, natural. | – |
| `blood_group` | question | Kan grubunuzu biliyor musunuz? Biliyorsanız listeden seçebilirsiniz. | (keep) | Natural; 'Bilmiyorum' option for those who do not know. | – |
| `blood_group` | option `a_rh_pozitif` | A Rh pozitif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `blood_group` | option `a_rh_negatif` | A Rh negatif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `blood_group` | option `b_rh_pozitif` | B Rh pozitif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `blood_group` | option `b_rh_negatif` | B Rh negatif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `blood_group` | option `ab_rh_pozitif` | AB Rh pozitif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `blood_group` | option `ab_rh_negatif` | AB Rh negatif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `blood_group` | option `sifir_rh_pozitif` | Sıfır Rh pozitif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `blood_group` | option `sifir_rh_negatif` | Sıfır Rh negatif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `blood_group` | option `bilmiyorum` | Bilmiyorum | (keep) | Clear. | – |
| `height_cm` | label | Boy (beyan) | Boy | '(beyan)' means nothing to the patient and is read aloud. 'Self-reported' belongs in a clinician-only field. | **review** |
| `height_cm` | question | Boyunuz yaklaşık kaç santimetre? | Boyunuz yaklaşık kaç santim? Örneğin yüz yetmiş. | 'santim' is everyday; the example shows the form of the answer. Unit (santimetre) unchanged. | none |
| `weight_kg` | label | Kilo (beyan) | Kilo | '(beyan)' means nothing to the patient and is read aloud. 'Self-reported' belongs in a clinician-only field. | **review** |
| `weight_kg` | question | Kilonuz yaklaşık kaç kilogram? | Yaklaşık kaç kilosunuz? | Everyday phrase; 'kilonuz kaç kilogram' repeats itself. | none |
| `lmp_days_ago` | question | Son adet kanamanız yaklaşık kaç gün önce başladı? | Son adetiniz yaklaşık kaç gün önce başladı? | Everyday 'adet' instead of 'adet kanaması'; same meaning. | none |
| `gravida` | label | Gebelik sayısı (gravida) | Gebelik sayısı | Parenthesised term is read aloud. Changes the clinician label. | **review** |
| `gravida` | question | Şimdiye kadar toplam kaç kez hamile kaldınız? Şu anki gebelik varsa onu da sayın. | Şimdiye kadar kaç kez hamile kaldınız? Şu an hamileyseniz onu da sayın. | 'toplam' and 'şu anki gebelik varsa' simplified; same counting rule. | none |
| `parite` | label | Doğum sayısı (parite) | Doğum sayısı | Parenthesised term is read aloud. Changes the clinician label. | **review** |
| `parite` | question | Kaç kez doğum yaptınız? | (keep) | Short and everyday. | – |
| `abortus` | label | Düşük sayısı (abortus) | Düşük sayısı | Parenthesised term is read aloud. Changes the clinician label. | **review** |
| `abortus` | question | Kaç kez düşük yaptınız? | (keep) | Short and everyday. | – |
| `dc_count` | label | Küretaj sayısı (D&C) | Küretaj sayısı | 'D&C' is spelled out letter by letter by TTS. Changes the clinician label. | **review** |
| `dc_count` | question | Kaç kez küretaj oldunuz? | (keep) | 'Küretaj' is widely known. | – |
| `ectopic_count` | question | Kaç kez dış gebelik geçirdiniz? | (keep) | 'Dış gebelik' is widely known. | – |
| `living_children` | question | Kaç yaşayan çocuğunuz var? | Hayatta olan kaç çocuğunuz var? | 'Kaç yaşayan çocuğunuz' sounds inverted; gentler and more natural order. | none |
| `father_blood_group` | question | Bebeğin babasının kan grubunu biliyor musunuz? Biliyorsanız listeden seçebilirsiniz. | (keep) | Natural. | – |
| `father_blood_group` | option `a_rh_pozitif` | A Rh pozitif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `father_blood_group` | option `a_rh_negatif` | A Rh negatif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `father_blood_group` | option `b_rh_pozitif` | B Rh pozitif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `father_blood_group` | option `b_rh_negatif` | B Rh negatif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `father_blood_group` | option `ab_rh_pozitif` | AB Rh pozitif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `father_blood_group` | option `ab_rh_negatif` | AB Rh negatif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `father_blood_group` | option `sifir_rh_pozitif` | Sıfır Rh pozitif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `father_blood_group` | option `sifir_rh_negatif` | Sıfır Rh negatif | (keep) | Must match the blood group card. 'Rh' should be read via a TTS pronunciation entry (engine, not wording). | – |
| `father_blood_group` | option `bilmiyorum` | Bilmiyorum | (keep) | Clear. | – |
| `severe_bleeding` **RF** | clarify | Şu anda kanayan ve kanaması durmayan bir yeriniz var mı? | (keep) | Concrete and short. | – |
| `current_medicines` | clarify | Her gün veya sık sık içtiğiniz bir ilaç var mı? | Her gün ya da sık sık kullandığınız bir ilaç var mı? İğne, sprey ya da krem de olabilir. | The signed clarify says 'içtiğiniz' (that you swallow) and narrows the main question: insulin, inhalers and creams drop out. The proposal restores the meaning of the main question; scope widens, so the clinical owner must confirm. | **review** |
| `allergies` | clarify | Bir ilaç veya yiyecek size hiç kaşıntı, kızarıklık ya da nefes darlığı yaptı mı? | (keep) | Explains with concrete reactions; good. | – |
| `s_red_bleeding` | RED script | Lütfen hemen görevliye haber verin. Merak etmeyin, size hemen yardım edeceğiz. | (keep) | Fixed opening and a calming second sentence; no medical advice. | – |

### `common_genel`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `self_harm_thoughts` **RF** | question | Bu soruyu herkese soruyoruz. Son zamanlarda kendinize zarar vermeyi ya da hayatınıza son vermeyi düşündüğünüz oldu mu? | (keep) | Carefully written, with a normalising opener. Red flag: stays an explicit yes/no. | – |
| `self_harm_thoughts` **RF** | help | Yanıtınızı yalnızca sizinle ilgilenecek sağlık ekibi görür. İsterseniz bunu bir görevliyle yüz yüze de konuşabilirsiniz. | (keep) | Privacy and the face-to-face option; good. | – |
| `fever` | question | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? | (keep) | 'ateşlenmek' is natural; now and recent in one question. | – |
| `general_symptoms` | question | Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz. | Son zamanlarda bunlardan birini fark ettiniz mi? Birden fazlasını seçebilirsiniz. | Gives context; 'sizde var' is form language. 'Son zamanlarda' adds a time frame (same as the question-quality proposal). | low |
| `general_symptoms` | option `fatigue` | Halsizlik | (keep) | Everyday word. | – |
| `general_symptoms` | option `weight_change` | İstemeden kilo değişikliği | Kendiliğinden kilo verme ya da alma | 'İstemeden kilo değişikliği' is a noun chain; same meaning. | none |
| `general_symptoms` | option `sleep` | Uyku sorunu | (keep) | Everyday word. | – |
| `general_symptoms` | option `appetite` | İştah değişikliği | (keep) | Everyday word. | – |
| `general_symptoms` | option `none` | Hiçbiri | (keep) | Everyday word. | – |
| `self_harm_thoughts` **RF** | clarify | Son zamanlarda canınıza kıymayı veya kendinizi incitmeyi düşündünüz mü? | (keep) | Everyday equivalent ('canınıza kıymak'); good. | – |
| `s_red_self_harm` | RED script | Bunu bizimle paylaştığınız için teşekkür ederiz. Lütfen hemen görevliye haber verin. Size yardımcı olacak biri hemen yanınıza gelecek. Yalnız değilsiniz. | (keep) | Carefully written support text. | – |

### `common_cocuk`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `chief_complaint` | question | Çocuğunuzu bugün buraya ne getirdi? Kendi sözlerinizle kısaca anlatabilirsiniz. | Bugün çocuğunuzla neden geldiniz? Kendi sözlerinizle anlatabilirsiniz. | 'Çocuğunuzu ne getirdi' sounds translated; this is how a parent is asked. 'Kısaca' dropped. | none |
| `chief_complaint` | help | Çocuğunuzu en çok ne rahatsız ediyorsa onunla başlayın, acele etmeyin. | Çocuğunuzu en çok ne rahatsız ediyorsa, oradan başlayın. Acele etmeyin. | Two ideas, two sentences. | none |
| `onset` | question | Peki, çocuğunuzun bu şikâyeti ne zaman başladı? | Çocuğunuzun bu şikâyeti ne zaman başladı? | 'Peki,' repetition removed. | none |
| `onset` | option `today` | Bugün | (keep) | Short and clear. | – |
| `onset` | option `few_days` | Birkaç gün önce | (keep) | Short and clear. | – |
| `onset` | option `weeks` | Birkaç hafta önce | (keep) | Short and clear. | – |
| `onset` | option `months` | Birkaç ay önce ya da daha da önce | Birkaç ay önce ya da daha eskiden | Same as the adult pack. | none |
| `severity` | question | Sizce çocuğunuzun şikâyeti şu anda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz demek. | Sizce çocuğunuzun şikâyeti şu anda ne kadar şiddetli? Sıfır ile on arasında bir sayı söyleyin. Sıfır hiç yok, on ise dayanılmaz demek. | Numbers as words; one sentence says how to answer. | none |
| `age_years` | question | Çocuğunuz kaç yaşında? Bir yaşından küçükse sıfır diyebilirsiniz. | (keep) | Has the under-one explanation; good. | – |
| `sex` | question | Çocuğunuzun cinsiyeti nedir? | Çocuğunuz kız mı, erkek mi? | How a parent is naturally asked. 'Belirtmek istemiyorum' stays on screen but is not spoken; owner to confirm. | low |
| `sex` | option `kadin` | Kız | (keep) | Clear. | – |
| `sex` | option `erkek` | Erkek | (keep) | Clear. | – |
| `sex` | option `belirtmek_istemiyorum` | Belirtmek istemiyorum | (keep) | Clear. | – |
| `infant_under_3_months` | question | Bebeğiniz üç aylıktan küçük mü? | (keep) | Short; the infant-fever red rule reads it, so it stays an explicit yes/no. | – |
| `child_fever` | question | Çocuğunuzun ateşi var mı, ya da son günlerde ateşlendi mi? | (keep) | Natural; the infant-fever red rule reads it, so it stays an explicit yes/no. | – |
| `pregnancy` | question | Çocuğunuzun şu anda hamile olma ihtimali var mı? | (keep) | Sensitive question, measured wording. | – |
| `pregnancy` | help | Bunu, yapılacak tetkiklerin çocuğunuz için güvenli olması için soruyoruz. | Bunu, yapılacak tetkikler çocuğunuz için güvenli olsun diye soruyoruz. | Same fix as the adult pack. | none |
| `allergies` | question | Çocuğunuzun herhangi bir ilaca, yiyeceğe ya da başka bir şeye alerjisi var mı? | Çocuğunuzun bir ilaca, yiyeceğe ya da başka bir şeye alerjisi var mı? | 'herhangi bir' removed. | none |
| `allergy_list` | question | Neye alerjisi var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz. | Neye alerjisi var? Aklınıza gelen her şeyi söyleyebilirsiniz. | Same as the adult pack. | none |
| `current_medicines` | question | Çocuğunuzun her gün ya da düzenli kullandığı bir ilaç var mı? | (keep) | 'kullandığı' kept on purpose (syrups, sprays, creams). | – |
| `medicine_list` | question | Hangi ilaçları kullanıyor? Hatırladığınız kadarını söylemeniz yeterli. | (keep) | Natural. | – |
| `medicine_list` | help | Kutusu yanınızdaysa, ilacın adını üzerinden okuyabilirsiniz. | İlacın kutusu yanınızdaysa, adını üzerinden okuyabilirsiniz. | Same as the adult pack. | none |
| `severe_bleeding` **RF** | question | Şu anda çocuğunuzun vücudunun herhangi bir yerinde durmayan bir kanama var mı? | Şu anda çocuğunuzda durmayan bir kanama var mı? | 'çocuğunuzun vücudunun herhangi bir yerinde' is a three-link noun chain. Red flag: stays yes/no. | none |
| `child_lethargy` **RF** | question | Çocuğunuz her zamankinden çok daha uykulu ve gevşek mi, ya da onu uyandırmakta zorlanıyor musunuz? | (keep) | 'gevşek' is a clinical sign (floppy); 'halsiz' would weaken it. Red flag. | – |
| `child_breathing_difficulty` **RF** | question | Çocuğunuz nefes almakta zorlanıyor mu, ya da nefes alırken kaburgaların arası içeri çekiliyor mu? | (keep) | Concrete, observable sign; good. Red flag. | – |
| `child_dehydration` **RF** | question | Çocuğunuz her zamankinden çok daha az çiş yapıyor mu, ya da ağzı çok kuru ve ağlarken gözyaşı gelmiyor mu? | Çocuğunuz her zamankinden çok daha az çiş yapıyor mu, ya da ağzı kupkuru olup gözyaşı olmadan mı ağlıyor? | The signed text ends in a negative question ('gözyaşı gelmiyor mu?'): 'Evet' can be heard as 'no tears' or 'tears come', which is dangerous on a red flag. The proposal is phrased positively and keeps 'dry mouth AND no tears'. Answer behaviour changes, so the owner must confirm. | **review** |
| `child_seizure` **RF** | label | Nöbet (kasılma veya titreme) | Kasılma ya da titreme nöbeti | The parenthesis stumbles in the spoken read-back. | low |
| `child_seizure` **RF** | question | Bugün çocuğunuzda bilinç kaybıyla birlikte kasılma ya da titreme nöbeti oldu mu? | Bugün çocuğunuz kendinden geçip kasılma ya da titreme nöbeti geçirdi mi? | 'bilinç kaybıyla birlikte' sounds technical; 'kendinden geçip' is everyday. Loss of consciousness AND jerking/shaking kept. | low |
| `severe_bleeding` **RF** | clarify | Şu anda çocuğunuzun kanayan ve kanaması durmayan bir yeri var mı? | (keep) | Concrete. | – |
| `s_red_child` | RED script | Lütfen hemen görevliye haber verin. Birisi hemen yanınıza gelecek. Lütfen çocuğunuzun yanından ayrılmayın. | Lütfen hemen görevliye haber verin. Merak etmeyin, bir görevli hemen yanınıza gelecek. Lütfen çocuğunuzun yanından ayrılmayın. | 'bir görevli' instead of 'Birisi'; 'Merak etmeyin' adds warmth. Fixed opening kept. | none |

### `beyin_cerrahisi`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `sudden_one_side_weakness` **RF** | question | Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma oldu mu? | Vücudunuzun tek tarafında birden güçsüzlük ya da uyuşma oldu mu? Yüzünüzde, kolunuzda ya da bacağınızda olabilir. | Same as noroloji. Red flag. | low |
| `bladder_bowel_change` **RF** | question | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı? | Bel ağrınızla birlikte, idrarınızı ya da büyük abdestinizi tutmakta yeni bir zorluk başladı mı? | Same as ortopedi. Red flag. | low |

### `dahiliye`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `blood_vomit_stool` **RF** | question | Kusmuğunuzda kan veya dışkınızda kan ya da kapkara renk gördünüz mü? | Kustuğunuzda kan geldi mi, ya da dışkınız kanlı veya simsiyah oldu mu? | 'Kusmuğunuzda kan veya dışkınızda kan ya da kapkara renk' is a long noun chain. All three findings (bloody vomit, bloody stool, black stool) kept. Red flag: stays yes/no. | low |
| `fever_present` | question | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? | (keep) | Same text as the common 'fever'; natural. | – |
| `fever_max` | question | Ölçtüyseniz, ateşiniz en yüksek kaç dereceydi? | (keep) | Natural; the 'Ölçtüyseniz' condition is good. | – |
| `fever_days` | question | Ateşiniz kaç gündür sürüyor? | (keep) | Natural. | – |
| `abdominal_pain` | question | Karnınızda ağrı var mı? | Karnınız ağrıyor mu? | Everyday form (like 'Başınız ağrıyor mu?'); same meaning. | none |
| `abd_sudden_severe` **RF** | question | Karın ağrınız birden başladı ve çok mu şiddetli? | Karın ağrınız birden başlayan, çok şiddetli bir ağrı mı? | In the signed text the question particle binds only to 'şiddetli' ('başladı ve çok mu şiddetli'). The proposal binds both conditions (sudden AND very severe) to one question, as in gastroenteroloji. If the owner wants 'or', that is a separate decision (question-quality). | low |
| `digestive_symptoms` | question | Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz. | Bunlardan hangileri sizde oluyor? Birden fazlasını seçebilirsiniz. | 'oluyor' is softer and conversational. | none |
| `digestive_symptoms` | option `nausea` | Bulantı | (keep) | Everyday word. | – |
| `digestive_symptoms` | option `vomiting` | Kusma | (keep) | Everyday word. | – |
| `digestive_symptoms` | option `diarrhoea` | İshal | (keep) | Everyday word. | – |
| `digestive_symptoms` | option `constipation` | Kabızlık | (keep) | Everyday word. | – |
| `digestive_symptoms` | option `none` | Hiçbiri | (keep) | Everyday word. | – |
| `weight_loss` | question | Son birkaç ayda, uğraşmadığınız halde kilo verdiniz mi? | Son birkaç ayda, kendiliğinden kilo verdiniz mi? | 'uğraşmadığınız halde' is roundabout; 'kendiliğinden' means the same (unintentional). | none |
| `fatigue` | question | Son zamanlarda kendinizi her zamankinden yorgun hissediyor musunuz? | (keep) | Natural. | – |
| `urination_change` | question | Tuvalete çıkarken yanma oluyor mu, ya da çok sık mı tuvalete gidiyorsunuz? | İdrar yaparken yanma oluyor mu, ya da çok sık idrara çıkıyor musunuz? | 'Tuvalete çıkarken' does not say urine or stool; the label is 'İdrarda değişiklik'. The proposal ties the text back to the label. | low |
| `chronic_conditions` | question | Daha önce size bunlardan hangileri söylendi? Birden fazlasını seçebilirsiniz. | Bir doktor size daha önce bunlardan birini söyledi mi? Birden fazlasını seçebilirsiniz. | Active voice; same pattern as kardiyoloji. | none |
| `chronic_conditions` | option `diabetes` | Şeker hastalığı | (keep) | Everyday names. | – |
| `chronic_conditions` | option `hypertension` | Yüksek tansiyon | (keep) | Everyday names. | – |
| `chronic_conditions` | option `kidney` | Böbrek hastalığı | (keep) | Everyday names. | – |
| `chronic_conditions` | option `liver` | Karaciğer hastalığı | (keep) | Everyday names. | – |
| `chronic_conditions` | option `none` | Hiçbiri | (keep) | Everyday names. | – |
| `blood_vomit_stool` **RF** | clarify | Kustuğunuzda kan geldi mi, ya da tuvalette kan veya simsiyah dışkı gördünüz mü? | (keep) | Concrete and everyday. | – |

### `dermatoloji`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `rash_with_mouth_eye_sores` **RF** | question | Derinizdeki döküntüyle birlikte ağzınızda, gözlerinizde ya da cinsel bölgenizde yara veya su toplaması var mı? | Döküntünüzle birlikte ağzınızda, gözünüzde ya da cinsel bölgenizde yara veya su toplaması var mı? | 'Derinizdeki' removed; the signed text also assumes the rash. Red flag. | none |
| `sudden_face_swelling` **RF** | question | Yüzünüzde, dudaklarınızda ya da dilinizde aniden başlayan bir şişlik var mı? | (keep) | Concrete and short. Red flag. | – |

### `dis_hekimligi`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `face_neck_swelling_airway` **RF** | question | Yüzünüzde ya da boynunuzda şişlikle birlikte yutmakta veya nefes almakta zorluk var mı? | Yüzünüzde ya da boynunuzda şişlik varken, yutkunmakta ya da nefes almakta zorlanıyor musunuz? | Noun chain turned into a verb; 'varken' keeps both conditions (swelling AND difficulty). Red flag. | low |

### `endokrinoloji`

Only the shared triage texts; its questions come from `common` and `common_genel`.

### `enfeksiyon_hastaliklari`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `fever_present` | question | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? | (keep) | Shared text; natural. | – |
| `fever_stiff_neck` **RF** | question | Ateşinizle birlikte ense sertliği, yani başınızı öne eğerken zorlanma var mı? | Ateşinizle birlikte enseniz sertleşti mi, yani başınızı öne eğmekte zorlanıyor musunuz? | 'ense sertliği ... zorlanma var mı' is a noun chain; verbs read more naturally. Same explanation. Red flag. | low |
| `fever_non_fading_rash` **RF** | question | Ateşinizle birlikte, üzerine bastırınca solmayan morumsu bir döküntü var mı? | (keep) | Observable description ('bastırınca solmayan'); good. Red flag. | – |

### `fiziksel_tip_rehabilitasyon`

Only the shared triage texts; its questions come from `common` and `common_genel`.

### `gastroenteroloji`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `blood_vomit_stool` **RF** | question | Kusmuğunuzda kan veya dışkınızda kan ya da kapkara renk gördünüz mü? | Kustuğunuzda kan geldi mi, ya da dışkınız kanlı veya simsiyah oldu mu? | Same as dahiliye. Red flag. | low |
| `abd_sudden_severe` **RF** | question | Karnınızda birden başlayan çok şiddetli bir ağrı var mı? | (keep) | Clear, both conditions together. Red flag. | – |

### `genel`

Only the shared triage texts; its questions come from `common` and `common_genel`.

### `genel_cerrahi`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `severe_pain_rigid_abdomen` **RF** | question | Karnınızda çok şiddetli bir ağrı var mı ve karnınız tahta gibi sert mi? | Karnınızda çok şiddetli bir ağrıyla birlikte, karnınız tahta gibi sertleşti mi? | Two question particles ('var mı ve ... mi') reduced to one predicate; both conditions (severe pain AND rigid abdomen) kept. Red flag. | low |
| `vomiting_blood` **RF** | question | Kan kustunuz mu, ya da kusmuğunuz kahve telvesi gibi koyu muydu? | (keep) | 'kahve telvesi gibi' is a known, concrete description. Red flag. | – |

### `gogus_hastaliklari`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `breathless_at_rest` **RF** | question | Şu anda otururken bile nefes almakta çok zorlanıyor musunuz? | (keep) | Concrete and short. Red flag. | – |
| `coughing_blood` **RF** | question | Öksürürken ağzınızdan kan geldi mi? | (keep) | Short, everyday. Red flag. | – |
| `cough_present` | question | Öksürüğünüz var mı? | (keep) | Short. | – |
| `cough_weeks` | question | Öksürüğünüz kaç haftadır sürüyor? | (keep) | Natural. | – |
| `sputum` | question | Öksürünce balgam çıkıyorsa, rengi nasıl? | Öksürünce balgam çıkıyor mu, çıkıyorsa ne renk? | Condition first, then colour; 'ne renk' is everyday. | none |
| `sputum` | option `none` | Balgam çıkmıyor | (keep) | Short. | – |
| `sputum` | option `clear` | Beyaz ya da renksiz | (keep) | Short. | – |
| `sputum` | option `coloured` | Sarı ya da yeşil | (keep) | Short. | – |
| `fever` | question | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? | (keep) | Shared text; natural. | – |
| `exertional_dyspnea` | question | Yürürken ya da merdiven çıkarken nefesiniz daralıyor mu? | (keep) | Natural. | – |
| `smoking` | question | Sigara içiyor musunuz? | (keep) | Short. | – |
| `smoking` | option `current` | Evet, içiyorum | (keep) | Natural. | – |
| `smoking` | option `former` | Eskiden içerdim | Eskiden içerdim, bıraktım | Says plainly that they quit. | none |
| `smoking` | option `never` | Hiç içmedim | (keep) | Natural. | – |
| `night_sweats` | question | Geceleri ter içinde uyandığınız oluyor mu? | (keep) | Natural. | – |
| `weight_loss` | question | Son birkaç ayda, uğraşmadığınız halde kilo verdiniz mi? | Son birkaç ayda, kendiliğinden kilo verdiniz mi? | 'uğraşmadığınız halde' is roundabout; 'kendiliğinden' means the same (unintentional). | none |
| `exposure` | question | İşte ya da evde bunlardan hangileriyle sık sık karşılaşıyorsunuz? Birden fazlasını seçebilirsiniz. | (keep) | Natural; has context ('işte ya da evde'). | – |
| `exposure` | option `dust` | Toz | (keep) | Short. | – |
| `exposure` | option `chemicals` | Kimyasal maddeler | Tarım ilacı, boya gibi kimyasallar | Concrete examples help rural patients recognise it; code and scope unchanged. | low |
| `exposure` | option `animals` | Kuş veya başka hayvanlar | (keep) | Short. | – |
| `exposure` | option `none` | Hiçbiri | (keep) | Short. | – |
| `breathless_at_rest` **RF** | clarify | Hiç hareket etmeden otururken bile nefes almak size çok zor geliyor mu? | (keep) | Natural. | – |

### `goz_hastaliklari`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `sudden_vision_loss` **RF** | question | Bir ya da iki gözünüzde aniden görme kaybı oldu mu? | Gözlerinizden birinde ya da ikisinde, aniden görme kaybı oldu mu? | 'Bir ya da iki gözünüzde' stumbles in speech; the comma gives a pause. Red flag. | none |
| `painful_red_eye_vision` **RF** | question | Gözünüzde ağrı ve kızarıklıkla birlikte görmenizde bir değişiklik var mı? | (keep) | Clear. Red flag. | – |
| `chemical_eye_injury` **RF** | question | Gözünüze kimyasal bir madde, örneğin çamaşır suyu ya da kireç çözücü kaçtı mı? | Gözünüze çamaşır suyu, kireç çözücü gibi kimyasal bir şey kaçtı mı? | Examples first; 'örneğin' worked like a parenthesis. Red flag. | none |

### `hematoloji`

Only the shared triage texts; its questions come from `common` and `common_genel`.

### `kadin_dogum`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `preg_vaginal_bleeding` **RF** | question | Şu anda vajinanızdan kanama var mı? | Şu anda alttan, yani vajinadan kanamanız var mı? | 'alttan kanama' is how pregnant women say it; the anatomical word stays as the explanation so it is not confused with rectal bleeding. Red flag: stays yes/no. | low |
| `preg_severe_abdominal_pain` **RF** | question | Karnınızda çok şiddetli bir ağrı var mı? | (keep) | Short. Red flag. | – |
| `preg_reduced_movements` **RF** | question | Bebeğinizin hareketleri her zamankinden belirgin şekilde azaldı mı? | Bebeğiniz her zamankinden çok daha az mı hareket ediyor? | The baby is the subject; 'çok daha' instead of 'belirgin şekilde'. Red flag. | low |
| `preg_reduced_movements` **RF** | help | Bebeğinizin hareketlerini henüz hissetmiyorsanız Bilmiyorum diyebilirsiniz. | Bebeğin hareketlerini henüz hissetmiyorsanız, bilmiyorum diyebilirsiniz. | The comma gives a pause; the answer word is lower case inside the sentence. | none |
| `preg_fluid_leak` **RF** | question | Vajinanızdan su gibi bir sıvı geliyor mu? | Alttan, yani vajinadan su gibi bir sıvı geliyor mu? | Everyday 'alttan' first, the anatomical word as the explanation; same meaning. Red flag: stays yes/no. | low |

### `kalp_damar_cerrahisi`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `cold_painful_limb` **RF** | question | Kolunuzda ya da bacağınızda aniden başlayan ağrıyla birlikte soğukluk, solukluk veya uyuşma var mı? | Kolunuzda ya da bacağınızda ani bir ağrıyla birlikte soğukluk, solgunluk ya da uyuşma var mı? | 'aniden başlayan ağrıyla' shortened; 'solgunluk' is everyday. Same findings. Red flag. | none |
| `tearing_chest_back_pain` **RF** | question | Göğsünüzde ya da sırtınızda aniden başlayan, yırtılır gibi çok şiddetli bir ağrı var mı? | (keep) | 'yırtılır gibi' is a known description. Red flag. | – |

### `kardiyoloji`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `chest_pain_present` | question | Göğsünüzde ağrı, baskı ya da sıkışma gibi bir his var mı? | Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? | 'var mı' asks only about now: a patient whose pain comes and goes (pain-free at the booth) can say 'hayır' and close the chest-pain module with two red flags. 'oluyor mu' covers both. Scope widens: clinical sign-off required. | **review** |
| `cp_rest_20min` **RF** | question | Göğüs ağrınız dinlenirken başladı ve 20 dakikadan uzun sürdü mü? | Göğüs ağrınız dinlenirken başlayıp yirmi dakikadan uzun sürdü mü? | '-ıp' reads both conditions in one flow; number as words. Both conditions (at rest AND over twenty minutes) kept. | none |
| `cp_rest_20min` **RF** | help | Otururken ya da yatarken başlayıp bir türlü geçmeyen bir ağrıyı düşünün. | (keep) | Concrete and natural. | – |
| `cp_sweat_breath` **RF** | question | Göğüs ağrınızla birlikte soğuk ter ya da nefes darlığı oldu mu? | Bu ağrıyla birlikte soğuk soğuk terlediniz mi, ya da nefesiniz daraldı mı? | Nouns turned into verbs ('soğuk soğuk terlemek' is the everyday idiom). Same condition: with the pain, sweating OR breathlessness. | low |
| `syncope` **RF** | question | Son günlerde bayıldığınız ya da kısa bir süre kendinizden geçtiğiniz oldu mu? | (keep) | 'kendinizden geçmek' is everyday; good. Red flag. | – |
| `cp_trigger` | question | Peki, göğüs ağrınız daha çok ne zaman geliyor? | Bu ağrı daha çok ne zaman geliyor? | 'Peki,' and the repeated 'göğüs ağrınız' removed (the module gives the context). | none |
| `cp_trigger` | option `exertion` | Yürürken ya da merdiven çıkarken | (keep) | Short. | – |
| `cp_trigger` | option `rest` | Dinlenirken | (keep) | Short. | – |
| `cp_trigger` | option `both` | Her ikisinde de | (keep) | Short. | – |
| `cp_trigger` | option `other` | Başka bir durumda | (keep) | Short. | – |
| `palpitations` | question | Kalbinizin çok hızlı ya da düzensiz attığını hissettiğiniz oluyor mu? | (keep) | 'hissettiğiniz oluyor mu' is already conversational. | – |
| `exertional_dyspnea` | question | Yürürken ya da merdiven çıkarken eskisinden daha çabuk nefes nefese kalıyor musunuz? | (keep) | 'nefes nefese kalmak' is everyday; good. | – |
| `cp_character` | question | Ağrınızı en iyi hangileri anlatıyor? Birden fazlasını seçebilirsiniz. | Bu ağrı nasıl bir ağrı? Size uyanları seçebilirsiniz. | Open and warm; same pattern as the common pain question. | none |
| `cp_character` | option `pressure` | Baskı veya sıkışma | Baskı ya da sıkışma gibi | Simile pattern. | none |
| `cp_character` | option `stabbing` | Batma | Batar gibi | Spoken form. | none |
| `cp_character` | option `burning` | Yanma | Yanar gibi | Spoken form. | none |
| `cp_character` | option `other` | Başka bir his | (keep) | Short. | – |
| `cp_radiation` | question | Ağrı başka bir yere de vuruyor mu? | (keep) | 'vuruyor' is everyday and clear. (Single choice is a structural problem: pain spreading to two places cannot be chosen; see below.) | – |
| `cp_radiation` | option `arm` | Kola | (keep) | Short. | – |
| `cp_radiation` | option `jaw` | Çeneye veya boyna | (keep) | Short. | – |
| `cp_radiation` | option `back` | Sırta | (keep) | Short. | – |
| `cp_radiation` | option `none` | Yayılmıyor | Hayır, yayılmıyor | More natural as a spoken answer. | none |
| `leg_swelling` | question | Ayak bileklerinizde ya da bacaklarınızda şişlik fark ettiniz mi? | (keep) | Natural. | – |
| `heart_history` | question | Daha önce size bunlardan hangileri söylendi? Birden fazlasını seçebilirsiniz. | Bir doktor size daha önce bunlardan birini söyledi mi? Birden fazlasını seçebilirsiniz. | Active voice; 'size bunlardan hangileri söylendi' is form language. | none |
| `heart_history` | option `hypertension` | Yüksek tansiyon | (keep) | Everyday names. | – |
| `heart_history` | option `diabetes` | Şeker hastalığı | (keep) | Everyday names. | – |
| `heart_history` | option `heart_attack` | Kalp krizi | (keep) | Everyday names. | – |
| `heart_history` | option `rhythm` | Kalp ritmi sorunu | (keep) | Everyday names. | – |
| `heart_history` | option `none` | Hiçbiri | (keep) | Everyday names. | – |
| `smoking` | question | Sigara içiyor musunuz? | (keep) | Short. | – |
| `smoking` | option `current` | Evet, içiyorum | (keep) | Natural. | – |
| `smoking` | option `former` | Eskiden içerdim | Eskiden içerdim, bıraktım | Says plainly that they quit. | none |
| `smoking` | option `never` | Hiç içmedim | (keep) | Natural. | – |
| `cp_rest_20min` **RF** | clarify | Hiç hareket etmeden dururken başlayan ve 20 dakikadan uzun süren bir göğüs ağrınız oldu mu? | Hiç hareket etmeden dururken başlayan, yirmi dakikadan uzun süren bir göğüs ağrınız oldu mu? | Number as words; comma instead of 've' gives a pause. | none |
| `syncope` **RF** | clarify | Son günlerde birden yere düşüp kendinizi kaybettiğiniz oldu mu? | Son günlerde bir an için kendinizi kaybettiğiniz oldu mu? Yere düşmemiş olsanız bile. | The signed clarify says 'yere düşüp' and narrows the main question (fainting while seated drops out). The proposal returns to the main question's meaning. Red flag: sign-off required. | **review** |

### `kulak_burun_bogaz`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `breathing_difficulty_noisy` **RF** | question | Nefes almakta zorlanıyor musunuz, ya da nefes alırken ıslık gibi bir ses çıkıyor mu? | (keep) | Concrete ('ıslık gibi'). Red flag. | – |
| `cannot_swallow_saliva` **RF** | question | Tükürüğünüzü yutmakta zorlanıyor ya da ağzınızdan akıtıyor musunuz? | (keep) | Clear; 'akıtıyor' is observable. Red flag. | – |

### `nefroloji`

Only the shared triage texts; its questions come from `common` and `common_genel`.

### `noroloji`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `sudden_one_side_weakness` **RF** | question | Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma oldu mu? | Vücudunuzun tek tarafında birden güçsüzlük ya da uyuşma oldu mu? Yüzünüzde, kolunuzda ya da bacağınızda olabilir. | The signed text can be heard as 'one side of your arm'. The proposal puts the one-sided condition first and lists the places in a second sentence. Red flag: stays yes/no. | low |
| `sudden_speech_difficulty` **RF** | question | Birden konuşmakta ya da size söyleneni anlamakta zorlandığınız oldu mu? | (keep) | Natural and broad. Red flag. | – |
| `headache_present` | question | Başınız ağrıyor mu? | (keep) | Short. | – |
| `worst_headache` **RF** | question | Bu baş ağrısı birden başladı ve şimdiye kadar yaşadığınız en şiddetli baş ağrısı mı? | Bu baş ağrısı birden başlayan, hayatınızın en şiddetli baş ağrısı mı? | One predicate; 'hayatınızın en şiddetli' is the known phrase. Both conditions (sudden AND worst ever) kept. Red flag. | low |
| `headache_frequency` | question | Baş ağrınız ne kadar sık oluyor? | (keep) | Short. | – |
| `headache_frequency` | option `first_time` | İlk kez oluyor | (keep) | Short. | – |
| `headache_frequency` | option `monthly` | Ayda birkaç kez | (keep) | Short. | – |
| `headache_frequency` | option `weekly` | Haftada birkaç kez | (keep) | Short. | – |
| `headache_frequency` | option `daily` | Her gün | (keep) | Short. | – |
| `vision_change` | question | Gözlerinizde yeni başlayan bulanıklık, çift görme ya da görme kaybı oldu mu? | Görmenizde yeni başlayan bir sorun oldu mu? Bulanıklık, çift görme ya da görme kaybı gibi. | Shorter question, examples in a second sentence. 'gibi' makes the list illustrative, so scope widens slightly. | low |
| `seizure` | question | Yakın zamanda kasılma nöbeti geçirdiğiniz oldu mu? | (keep) | Natural. | – |
| `dizziness` | question | Başınız dönüyor mu, ya da dengenizi kaybettiğiniz oluyor mu? | (keep) | Natural. | – |
| `headache_features` | question | Baş ağrınız için hangileri doğru? Birden fazlasını seçebilirsiniz. | Baş ağrınız olduğunda bunlardan hangileri oluyor? Birden fazlasını seçebilirsiniz. | 'için hangileri doğru' is form language. | none |
| `headache_features` | option `throbbing` | Zonklayarak ağrıyor | (keep) | First person, natural. | – |
| `headache_features` | option `light` | Işık beni rahatsız ediyor | (keep) | First person, natural. | – |
| `headache_features` | option `nausea` | Midem bulanıyor | (keep) | First person, natural. | – |
| `headache_features` | option `none` | Hiçbiri | (keep) | First person, natural. | – |
| `numbness_tingling` | question | Ellerinizde ya da ayaklarınızda sık sık karıncalanma oluyor mu? | (keep) | Natural. | – |
| `memory_change` | question | Son zamanlarda eskisinden daha çok şey unuttuğunuzu fark ettiniz mi? | Son zamanlarda eskisine göre daha unutkan oldunuz mu? | Shorter; 'unutkan' is everyday. | none |
| `sudden_one_side_weakness` **RF** | clarify | Vücudunuzun bir tarafında, örneğin bir kolunuzda, birden güç kaybı veya his kaybı oldu mu? | (keep) | Concrete example; good. | – |
| `worst_headache` **RF** | clarify | Bu baş ağrısı birden başlayan ve şimdiye kadarki en kötü baş ağrınız mı? | (keep) | Natural. | – |

### `ortopedi`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `pain_location` | question | Peki, ağrınız ya da şikâyetiniz tam olarak nerede? | Ağrınız ya da şikâyetiniz tam olarak nerede? | 'Peki,' repetition removed. | none |
| `pain_location` | option `back` | Bel | (keep) | Short, everyday. | – |
| `pain_location` | option `neck` | Boyun | (keep) | Short, everyday. | – |
| `pain_location` | option `shoulder` | Omuz | (keep) | Short, everyday. | – |
| `pain_location` | option `knee` | Diz | (keep) | Short, everyday. | – |
| `pain_location` | option `hip` | Kalça | (keep) | Short, everyday. | – |
| `pain_location` | option `hand_wrist` | El veya el bileği | (keep) | Short, everyday. | – |
| `pain_location` | option `foot_ankle` | Ayak veya ayak bileği | (keep) | Short, everyday. | – |
| `pain_location` | option `other` | Başka bir yer | (keep) | Short, everyday. | – |
| `recent_injury` | question | Bu şikâyet bir düşme, çarpma ya da kazadan sonra mı başladı? | (keep) | Natural and concrete. | – |
| `limb_cold_numb` **RF** | question | Yaralanan kolunuzda ya da bacağınızda soğukluk, solukluk veya his kaybı var mı? | Yaralanan kolunuzda ya da bacağınızda soğukluk, solgunluk ya da his kaybı var mı? | 'solukluk' is rare; 'solgunluk' is everyday. Same three findings. Red flag. | none |
| `cannot_bear_weight` | question | Yaralanan bacağınıza basabiliyor ya da kolunuzu kullanabiliyor musunuz? | (keep) | Cannot be fixed by wording alone: the rule fires on 'hayır' and the question asks about leg AND arm together. Structural fix (two questions by location) is in the question-quality review. Stays an explicit yes/no. | – |
| `bladder_bowel_change` **RF** | question | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı? | Bel ağrınızla birlikte, idrarınızı ya da büyük abdestinizi tutmakta yeni bir zorluk başladı mı? | 'dışkı' is formal; 'büyük abdest' is the polite word known in every age group and in villages. Same condition. Red flag. | low |
| `leg_weakness` | question | Bacaklarınızda güçsüzlük ya da uyuşma var mı? | (keep) | Short. | – |
| `hot_swollen_joint` | question | Ağrıyan yer şiş, kızarık ve dokununca sıcak mı? | Ağrıyan yerde şişlik, kızarıklık ya da dokununca sıcaklık var mı? | The signed 've' requires all three findings; a patient with two says 'hayır'. 'ya da' makes the yellow rule fire more often. The owner must choose the intent (question-quality). | **review** |
| `night_pain` | question | Ağrınız geceleri sizi uykudan uyandırıyor mu? | (keep) | Natural. | – |
| `morning_stiffness` | question | Sabah kalktığınızda eklemleriniz yarım saatten uzun süre tutuk mu kalıyor? | Sabah kalktığınızda eklemleriniz yarım saatten uzun süre tutulmuş gibi mi kalıyor? | 'tutuk' is little known; 'tutulmak' ('boynum tutuldu') is everyday. Same duration. | none |
| `daily_limits` | question | Günlük işlerden hangilerini yaparken zorlanıyorsunuz? Birden fazlasını seçebilirsiniz. | (keep) | Natural. | – |
| `daily_limits` | option `walking` | Yürümek | (keep) | Short. | – |
| `daily_limits` | option `stairs` | Merdiven çıkmak | (keep) | Short. | – |
| `daily_limits` | option `dressing` | Giyinmek | (keep) | Short. | – |
| `daily_limits` | option `lifting` | Bir şey kaldırmak | (keep) | Short. | – |
| `daily_limits` | option `none` | Hiçbiri | (keep) | Short. | – |
| `bladder_bowel_change` **RF** | clarify | Bel ağrınız başladıktan sonra tuvaletinizi tutmakta zorlandığınız oldu mu? | (keep) | Everyday ('tuvaletinizi tutmak'). | – |

### `pediatri`

Only the shared triage texts; its questions come from `common_cocuk`.

### `plastik_cerrahi`

Only the shared triage texts; its questions come from `common` and `common_genel`.

### `psikiyatri`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `harm_to_others` **RF** | question | Son zamanlarda başka birine zarar vermeyi düşündüğünüz oldu mu? | (keep) | Measured, non-judgemental. Red flag. | – |
| `harm_to_others` **RF** | help | Yanıtınızı yalnızca sizinle ilgilenecek sağlık ekibi görür. | (keep) | Privacy note; good. | – |
| `s_red_harm_others` | RED script | Bunu bizimle paylaştığınız için teşekkür ederiz. Lütfen hemen görevliye haber verin. Size yardımcı olacak biri hemen yanınıza gelecek. | (keep) | Carefully written. | – |

### `romatoloji`

Only the shared triage texts; its questions come from `common` and `common_genel`.

### `tibbi_onkoloji`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `recent_chemotherapy` | question | Son bir ay içinde kemoterapi aldınız mı? | (keep) | 'kemoterapi' is the patient's own word. The trigger (including 'unknown') reads it, so it stays an explicit yes/no. | – |
| `fever_after_chemo` **RF** | question | Şu anda ateşiniz var mı, ya da titreyerek üşüyor musunuz? | (keep) | Natural ('titreyerek üşümek'). Red flag. | – |

### `uroloji`

| Item | Field | Current | Proposed | Reason | Meaning-change risk |
| --- | --- | --- | --- | --- | --- |
| `urinary_retention` **RF** | question | İdrar yapmak istediğiniz hâlde şu anda hiç yapamıyor musunuz? | (keep) | Negative ability question ('yapamıyor musunuz'): usually answered 'Evet, yapamıyorum', but can be confused. No positive phrasing sounds natural; recommend an engine read-back ('Yani şu anda hiç idrar yapamıyorsunuz, doğru mu?'). Red flag. | – |
| `sudden_testicular_pain` **RF** | question | Testislerinizden birinde aniden başlayan şiddetli bir ağrı var mı? | (keep) | 'testis' is the word used in clinics; everyday equivalents are crude or vague. Red flag. | – |

## Booth lead-in phrases (`content/phrases/ui_phrases_tr.yaml`)

**Proposed only, not applied.** The phrases are not in the signed pack hashes, but they are governed by
the same sign-off in practice:

- the en/ar/ru phrase translations are signed (SIGNOFF.md revision 5) and pinned to the Turkish text by
  `source_sha256` (`onvizit_protocols.phrases`). Changing any Turkish phrase makes all three stale: the API
  refuses a stale language and `test_phrases.py` fails until they are re-translated and re-signed;
- phrases without `review: pending` have rendered clips that `verify_manifest.py` requires;
- the 14 `review: pending` phrases are explicitly waiting for clinical review.

So the changes below go through the owner like the packs. When approved: edit the Turkish text, keep or set
`review: pending` until clips are rendered, re-translate the three files and refresh `source_sha256`,
re-sign, and update `test_turkish_assistant_lines_are_awaiting_review` (it pins `ack_short_1`).

| Phrase id | Current | Proposed | Reason | Risk |
| --- | --- | --- | --- | --- |
| `greeting` (pending review) | Merhaba, hoş geldiniz. | (keep) | Short and warm. | – |
| `how_it_works` (pending review) | Bugün neden geldiğinizle ilgili size birkaç soru soracağım. | Bugün neden geldiğinizi konuşacağız. Önce sizi dinleyeceğim, sonra birkaç soru soracağım. | Tells the patient the new flow (listen first, then questions). Two short sentences. | none |
| `voice_or_type` (pending review) | Cevaplarınızı söyleyebilir ya da yazabilirsiniz. Acele etmeyin. | Cevabınızı söyleyebilir ya da yazabilirsiniz. Acele etmenize gerek yok. | 'Acele etmeyin' sounds like an order; 'gerek yok' reassures. | none |
| `narrative_prompt` (pending review) | Sizi bugün buraya getiren şikâyeti kendi sözlerinizle kısaca anlatır mısınız? | Sizi dinliyorum. Bugün sizi buraya ne getirdi? Kendi sözlerinizle, acele etmeden anlatın. | 'kısaca' holds the patient back; 'Sizi dinliyorum' is a warm opener (short form of the question-quality proposal). | none |
| `ack_short_1` (pending review) | Anladım, teşekkürler. | Anlıyorum. | 'teşekkürler' after every answer sounds robotic; keep thanks in one of the three. | none |
| `ack_short_2` (pending review) | Peki, teşekkür ederim. | Tamam, teşekkür ederim. | Variety. | none |
| `ack_short_3` (pending review) | Tamam, not aldım. | Peki, not aldım. | Short and natural; 'Peki' moves here from the question openings. | none |
| `transition_questions` (pending review) | Şimdi size birkaç kısa soru soracağım. | Şimdi anlattıklarınızı tamamlamak için birkaç kısa soru soracağım. | Says why the questions come; same as the question-quality proposal. | none |
| `clarify` (pending review) | Biraz daha anlatabilir misiniz? | (keep) | Natural. | – |
| `confirm_prefix` (pending review) | Yani | (keep) | Part of the 'Yani …, doğru mu?' template; left alone so the template stays intact. | – |
| `closing` (pending review) | Sorularım bu kadar, teşekkür ederim. | (keep) | Natural. | – |
| `summary_intro` (pending review) | Şimdi söylediklerinizin kısa bir özetini göreceksiniz. Lütfen doğru olup olmadığına bakın. | Şimdi anlattıklarınızın kısa bir özetini göstereceğim. Lütfen doğru mu, bir bakın. | The booth speaks in the first person; spoken form instead of 'doğru olup olmadığına bakın'. | none |
| `fatigue_ok` (pending review) | Yorulduysanız sorun değil. İsterseniz burada bitirebiliriz. | (keep) | Warm and clear. | – |
| `staff_coming` (pending review) | Bir görevli birazdan yanınıza gelecek. Lütfen burada bekleyin. | (keep) | Short and clear. | – |
| `welcome` | Hoş geldiniz. Muayene öncesi birkaç soru soracağız. | Hoş geldiniz. Muayeneden önce size birkaç soru soracağız. | 'Muayene öncesi' is formal; 'Muayeneden önce' is spoken. | none |
| `push_to_talk` | Konuşmak için düğmeye basın ve cevabınızı söyleyin. | Konuşmak için düğmeye basın, sonra cevabınızı söyleyin. | Two steps split by a comma; a pause in TTS. | none |
| `not_heard` | Sizi duyamadım. Lütfen tekrar söyler misiniz? | Kusura bakmayın, sizi duyamadım. Bir daha söyler misiniz? | The apology adds warmth and puts the fault on the booth, not the patient. | none |
| `confirm_transcript` | Söylediklerinizi ekranda görüyorsunuz. Doğruysa onaylayın. | Söylediklerinizi ekrana yazdım. Doğruysa onaylayın. | The booth says what it did; 'ekranda görüyorsunuz' assumes. | none |
| `type_instead` | İsterseniz cevabınızı yazarak da verebilirsiniz. | (keep) | Natural. | – |
| `dont_know` | Bu soruyu bilmiyorsanız, Bilmiyorum diyebilirsiniz. | Cevabını bilmiyorsanız, bilmiyorum demeniz yeterli. | 'Bu soruyu bilmiyorsanız' is a wrong collocation (one knows the answer, not the question). | none |
| `answers_saved` | Teşekkür ederiz. Cevaplarınızı kaydettik. | (keep) | Short. | – |
| `review_intro` | Şimdi verdiğiniz bilgileri birlikte gözden geçireceğiz. | Şimdi verdiğiniz bilgilere birlikte bakalım. | 'gözden geçireceğiz' is formal. | none |
| `review_check` | Lütfen bu bilgilerin doğru olup olmadığını kontrol ediniz. | Lütfen bu bilgiler doğru mu, bir bakın. | 'kontrol ediniz' is official-letter language. | none |
| `read_aloud` | Lütfen özeti sesli olarak okuyun. | Lütfen özeti sesli okuyun. | 'olarak' is redundant. | none |
| `sign` | Lütfen ekrana imzanızı atın. | (keep) | Short. | – |
| `done` | İşleminiz tamamlandı. Lütfen bekleme alanına geçiniz. | Hepsi bu kadar, teşekkür ederiz. Lütfen bekleme alanına geçin. | 'İşleminiz tamamlandı' and '-iniz' are office language. | none |
| `fatigue` | Yorulduysanız ara verebilir ya da bitirebilirsiniz. | (keep) | Natural. | – |
| `few_more` | Birkaç önemli soru daha kaldı. | Son birkaç önemli soru kaldı. | Says the end is near; helps a tired patient. | none |

New phrases for the narrative flow (`narrative_continue_1`, `narrative_continue_2`, `narrative_done_ack`,
`follow_up_lead_in`) are proposed in the question-quality review; with these rules they would read:

| New phrase id | Proposed |
| --- | --- |
| `narrative_continue_1` | Anlıyorum. Eklemek istediğiniz başka bir şey var mı? |
| `narrative_continue_2` | Sizi rahatsız eden başka bir şey var mı? Yoksa bu kadar demeniz yeterli. |
| `narrative_done_ack` | Teşekkür ederim, hepsini not aldım. Şimdi doğru anlamış mıyım, birlikte bakalım. |
| `follow_up_lead_in` | {about_label} hakkında birkaç şey daha soracağım. |

## TTS and engine notes (no wording change)

- Numbers: the compiler already expands digits for the clip (`normalise_clip_text`); writing them as words
  makes the screen and the voice say the same thing.
- `Rh` in the blood-group options should be read via a pronunciation entry ("er-haş"), not by changing the
  text: the options must match the patient's blood-group card.
- Department name `Diş Hekimliği / Ağız ve Diş Sağlığı` contains a slash; if it is ever spoken, read only
  "Ağız ve Diş Sağlığı".
- After sign-off, regenerate `normalise_tr_lexicon.txt` (it is built from the signed text) and render the new
  clips; pending texts fall back to on-demand TTS until then.

## How to apply (after the owner signs)

1. The owner marks rejected entries `status: rejected` in the YAML (or edits `proposed`).
2. Dry run, which applies to a temporary copy, compiles every pack and prints the new hashes:
   `uv run python scripts/apply_wording_proposal.py` (add `--skip-review` to leave out every `review` row).
3. `uv run python scripts/apply_wording_proposal.py --apply` edits the packs in place, bumps each changed pack's
   `version` (patch), adds revision 6 to SIGNOFF.md as **pending, not signed** with the new hashes under
   *Pending re-signoff*, and marks `pack-wording-2026-12.md` as awaiting re-signoff. It never signs.
4. Re-translate the stale en/ar/ru pack files the script lists, render clips, then the owner signs (hashes
   move to the signed table, revision row gets the approver), as in SIGNOFF.md.

Checked on a throwaway copy: after `--apply` every pack compiles and every Turkish-side check in
`test_content_packs.py` passes (one question per screen, no diagnosis words, clip hashes, sign-off record).
What fails until step 4 is done is exactly the translation checks (en/ar/ru stale) and
`test_departments.py::test_summary_reads_onset_lmp_and_bmi_together`, which renders the English summary.
The script's own tests are in `scripts/tests/test_apply_wording_proposal.py`; one of them fails as soon as
the YAML no longer matches the signed packs, so the proposal cannot silently go stale.

