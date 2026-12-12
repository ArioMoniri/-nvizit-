# Conversational question bank: warm variants for every pack item, 2026-12-12 (proposal only)

> **Proposal only. Nothing signed; no content changed.**
> Nothing in `content/packs/**`, `content/phrases/**`, `apps/**`, the code or the tests was changed. Every line below waits for
> the owner's or clinician's decision, given as a new sign-off revision of [content/packs/SIGNOFF.md](../../content/packs/SIGNOFF.md).
> The ElevenLabs clips are approved separately, after the texts are signed.

## Why

The owner says the booth's questions "feel so alien / algorithmic", not like a person asking. For example, dahiliye
`abd_sudden_severe` today reads "Karın ağrınız birden başladı ve çok mu şiddetli?": two verbs and one question particle. It sounds like a form,
and it is not clear what "evet" answers. The owner chose **"Draft for approval"**: this document drafts warm, natural variants. The
owner or the clinician approves them as a new sign-off revision, and only then are they built and voiced. Every patient-facing
question stays signed clinical text. The LLM never generates patient-facing text, and the booth only *chooses* between signed
variants by a fixed rule (section 4).

Three things make the booth sound mechanical today, and this bank addresses each one:

1. **Item wording.** Some items hold two questions in one ("… var mı, ya da … mı?"), some use form-like words ("nedir",
   "geçerli olan", "belirgin şekilde"), and several multi-choice items open with a bare "Bunlardan hangileri …". These get a new **V1**.
2. **Re-asking what the patient already said.** Today a told item is asked cold after a fixed lead-in, "Anlattıklarınızdan not aldım: … Önemli
   olduğu için bir kez daha soruyorum." The patient hears this as "dedim ya" (sim reviews r3-r7). The new **V2** is a short check in one breath.
3. **Repetition between questions.** The same "X hakkında birkaç şey daha soracağım." is said before every module, and every follow-up repeats
   its full subject. The new **V3** short follow-ups and the **transition lines** (section 3) replace them.

Sources read: every pack in `content/packs/*.yaml` and their en/ar/ru translations; `content/packs/SIGNOFF.md` and `README.md`;
`apps/patient-web/src/i18n/tr.ts` (`booth2.guide`); `apps/patient-web/src/chat/model.ts` (`leadIns`, acks);
`content/phrases/ui_phrases_tr.yaml`; [clinical-signoff-r4-2026-12-11.md](clinical-signoff-r4-2026-12-11.md) (layout);
[sim-review-r7-2026-12-12.md](sim-review-r7-2026-12-12.md) (how patients reply: "dedim ya", "evet söyledim", "bel bu ne alakası var").

## At a glance

| | Count |
| --- | --- |
| Pack items covered (every item of every pack, 29 packs) | **142** |
| Items never asked (`derived_from: onset`; listed, no variant) | 4 |
| Asked items | 138 (of which red flags: 45) |
| V1 changed / kept as today's signed text | 67 / 71 |
| Items with a V2 (told check) | 58 (49 distinct Turkish texts) |
| Items with a V3 (short follow-up) | 28 (26 distinct Turkish texts) |
| Transition lines | 13 lines, 25 texts |
| New Turkish texts to sign and voice | **158** (section 5) |
| New en / ar / ru texts (V1 only, `draft: true`) | 53 / 56 / 51 |

## Contents

1. [Principles](#1-principles)
2. [Per-item bank](#2-per-item-bank)
3. [Transition lines](#3-transition-lines)
4. [Selection rule](#4-selection-rule)
5. [Clip impact](#5-clip-impact)
6. [How to sign](#6-how-to-sign)

---

## 1. Principles

Each line was read aloud, in the head, as a kind triage nurse would say it at the desk.

1. **Spoken, warm, plain Turkish**: about A2-B1 level, the "siz" form, and at most about 14 words per question sentence. Everyday words
   ("ağrı", "ateş", "nefes darlığı", "büyük tuvalet", "kendinden geçmek"); no form words ("bulunmakta mıdır", "mevcut mu", "nedir",
   "geçerli olan"). A few red flags stay longer than 14 words, because shortening them would drop a criterion. They are marked in the notes.
2. **One question per sentence**, never two in one. Today's "birden başladı ve çok mu şiddetli?" (two verbs, one particle) is reframed as
   one picture: "birden başlayan çok şiddetli bir ağrı var mı?". Where an item is an OR of two signs ("… mı, ya da … mı?"), the first sign
   is the question and the second is spelled out as an instruction: "… mı? X ise de evet deyin." This keeps the OR, keeps the yes/no
   polarity, and leaves one question mark per screen (the packs README rule).
3. **No jargon, no advice, no reassurance, no diagnosis words.** "endişelenmeyin", "merak etmeyin" and "sorun değil" are not used in any
   variant. "bilinç kaybı" becomes "kendinden geçmek" and "dışkı" becomes "büyük tuvalet" where that is gentler. "küretaj" is kept on purpose (see the item).
4. **Red flags stay unambiguous.** A variant must not soften or change the clinical meaning: every criterion, threshold, time word ("şu an",
   "birden", "20 dakika") and AND/OR grouping is kept, and **yes always means the flag** (for `urinary_retention`, yes means *cannot*
   pass urine; for ortopedi `cannot_bear_weight`, yes means *can*). By policy, **no red flag has a V3**: a short follow-up leans on context
   that a frightened patient may not hold. Where a reframe would risk the meaning, today's signed text is kept ("kept as today").
5. **Options, units, help, why and clarify texts are unchanged.** Only the question sentence (`text_tr`) gets variants. Where a V1 names an
   option aloud ("Bilmiyorum", "belirtmeyebilirsiniz"), the option itself stays as signed.
6. **Dignity.** Age, weight, sex and reproductive items are asked gently: "Tahmini söylemeniz yeterli", "Hiç olmadıysa sıfır
   diyebilirsiniz", "Hayatta olan kaç çocuğunuz var?", and the option not to state sex is named aloud. Self-harm and harm-to-others
   items are kept as today and get no V2, because a read-back there could feel like an accusation.
7. **V2 never presumes the answer.** It names the topic ("Ateşten bahsettiniz.") and then asks the full question, or asks "doğru anladım
   mı?" for a presence item, where yes still means present. It never adds a time word the item does not have. The brief's example
   "Ateşten bahsettiniz; şu an da var mı?" was **not** used: the fever items ask about now *or recent days*, and "şu an da" would
   narrow them. V2 carries no slot (no value is read back inside it), so every V2 can be a pre-rendered clip.

---

## 2. Per-item bank

How to read the tables:

- **V1 "first ask"** is the natural default. *kept as today* means today's signed text stays V1: no new text, no new clip.
- **V2 "already mentioned"** is a check used when the patient already told the item (told path). "—" means none, and then the booth keeps
  today's told lead-in followed by V1.
- **V3 "short follow-up"** is used only straight after one of the items named in *after*. "—" means none.
- Under the notes, **RED** marks a red flag. Each pack table is followed by the en/ar/ru drafts of every V1 that changed (`draft: true`, native-speaker
  review needed). V2 and V3 are Turkish only for now. The other languages keep V1 and today's lead-ins.
- Packs with no items of their own (endokrinoloji, fiziksel_tip_rehabilitasyon, genel, hematoloji, nefroloji, pediatri, plastik_cerrahi,
  romatoloji) only include `common`, `common_genel` or `common_cocuk`, and are covered there.

### 2.1 `common`

#### `common` · complaint (Şikâyetiniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `chief_complaint` | Sizi bugün buraya ne getirdi? Kendi sözlerinizle kısaca anlatabilirsiniz. | Sizi bugün buraya ne getirdi? Kendi sözlerinizle anlatabilirsiniz. | — | — | T0. Opening of the story. Only change: "kısaca" removed, because it hurries the patient. Not a red flag. |
| `onset` | Şikâyetiniz ne zamandır var? | *kept as today* | Ne zamandır olduğundan bahsettiniz. Bir kez daha sorayım: ne zamandır var? | — | T0. Today's signed text (revision 6) is already spoken and gives the "3 gündür" form the derivation reads, so it stays. V2 applies only if onset is ever asked with a told fact; today a told onset is checked at the end. |
| `onset_unit` | Peki, bunu gün, hafta, ay ya da yıl olarak düşünürsek hangisi? | — (never asked) | — | — | T1 · `derived_from: onset`: never asked, filled only from the onset answer. No variant. |
| `onset_amount` | Yaklaşık ne kadar önce başladı? Sadece sayıyı söylemeniz yeterli. | — (never asked) | — | — | T1 · `derived_from: onset`: never asked, filled only from the onset answer. No variant. |
| `severity` | Şikâyetiniz şu anda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz demek. | *kept as today* | — | Peki şu an ne kadar şiddetli? 0 hiç yok, 10 dayanılmaz demek. *(after `onset`)* | T0. The 0 and 10 anchors are unchanged ("hiç yok", "dayanılmaz"). The r7 m11 anchor issue is not in scope here. |

#### `common` · pain (Ağrınız)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `pain_present` | Şu anda vücudunuzun herhangi bir yerinde ağrı var mı? | Şu an herhangi bir yerinizde ağrı var mı? | Ağrıdan bahsettiniz. Şu an bir yerinizde ağrı var mı? | — | T1. Opens the `pain` module. "Şu an" is kept in both variants, as today's text has it. |
| `pain_score` | Ağrınıza 0 ile 10 arasında kaç puan verirsiniz? 0 hiç ağrı yok, 10 ise dayanılmaz demek. | Ağrınıza 0 ile 10 arasında kaç verirsiniz? 0 hiç yok, 10 dayanılmaz. | — | Peki ağrınıza kaç verirsiniz? 0 hiç yok, 10 dayanılmaz. *(after `pain_present`)* | T1 · module `pain`. Anchors kept: 0 is no pain, 10 is unbearable. "puan" and "demek" were dropped. |
| `pain_frequency` | Ağrınız sürekli mi, yoksa gelip gidiyor mu? | *kept as today* | — | Sürekli mi, yoksa gelip gidiyor mu? *(after `pain_score`)* | T1 · module `pain`. One either/or question. The options are unchanged. |
| `pain_sites` | Ağrınız nerede? Birden fazlasını seçebilirsiniz. | Ağrınız nerede? Birkaç yer varsa hepsini seçebilirsiniz. | — | Peki nerede ağrıyor? Birkaç yer varsa hepsini seçebilirsiniz. *(after `pain_score`, `pain_frequency`)* | T1 · module `pain`. The options are unchanged. |
| `pain_qualities` | Ağrınızı en iyi hangileri anlatıyor? Birden fazlasını seçebilirsiniz. | Ağrınız nasıl bir ağrı? Size uyanları seçebilirsiniz. | — | Nasıl bir ağrı? Size uyanları seçebilirsiniz. *(after `pain_sites`)* | T1 · module `pain`. The V3 text is shared with kardiyoloji `cp_character` (one clip). The options are unchanged. |

#### `common` · history (Sağlık bilgileriniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `age_years` | Kaç yaşındasınız? | *kept as today* | Yaşınızı söylemiştiniz. Doğru yazmak için bir kez daha sorayım: kaç yaşındasınız? | — | T0. V2 answers the r7 "dedim ya" age re-ask (P5). The number and unit are unchanged. |
| `sex` | Cinsiyetiniz nedir? | Cinsiyetinizi söyler misiniz? İsterseniz belirtmeyebilirsiniz. | — | — | T0. Dignity: "nedir" sounded like a form. The new text names the "Belirtmek istemiyorum" option aloud. The options are unchanged. |
| `pregnancy` | Şu anda hamile olma ihtimaliniz var mı? | Şu an hamile olabilir misiniz? Emin değilseniz Bilmiyorum diyebilirsiniz. | Hamilelikten bahsettiniz. Şu an hamile olabilir misiniz? | — | T0 · module `pregnancy`. Asks about the same possibility, and "yes" still means possible. Inviting "Bilmiyorum" is safe, because both yes and unknown lead to YELLOW `y_pregnancy_possible`. The help text is unchanged. |
| `chronic_illness` | Daha önce bir doktorun size söylediği, uzun süredir devam eden bir sağlık sorununuz var mı? | Doktorun size söylediği, uzun süredir devam eden bir sağlık sorununuz var mı? | Uzun süren bir sağlık sorunundan bahsettiniz. Doktorun söylediği böyle bir sorununuz var mı? | — | T1. "Daha önce" was dropped: the doctor-told frame and "uzun süredir" are kept. Opens `chronic_detail`. |
| `chronic_illness_list` | Bu sağlık sorunlarının adını söyleyebilir misiniz? Hatırladığınız kadarı yeterli. | *kept as today* | — | Peki, adlarını söyleyebilir misiniz? Hatırladığınız kadarı yeterli. *(after `chronic_illness`)* | T1 · module `chronic_detail`. Free text. Today's polite "söyleyebilir misiniz" is kept. |
| `diabetes` | Size daha önce şeker hastalığı olduğu söylendi mi? | Size hiç şeker hastalığınız olduğu söylendi mi? | Şekerden bahsettiniz. Size şeker hastalığı olduğu söylendi mi? | Peki, şeker hastalığınız olduğu söylendi mi? *(after `chronic_illness`, `chronic_illness_list`)* | T1. The "told" frame is kept: the question asks whether someone told the patient, not whether the patient thinks they have it. A V3 as short as "Peki, şeker?" was rejected because it would drop that frame. |
| `hypertension` | Size daha önce yüksek tansiyonunuz olduğu söylendi mi? | Size hiç yüksek tansiyonunuz olduğu söylendi mi? | Tansiyondan bahsettiniz. Size yüksek tansiyonunuz olduğu söylendi mi? | Peki, yüksek tansiyonunuz olduğu söylendi mi? *(after `diabetes`)* | T1. "yüksek" is kept in every variant ("tansiyon" alone could mean low). |
| `previous_surgery` | Daha önce ameliyat oldunuz mu? | Daha önce hiç ameliyat oldunuz mu? | Bir ameliyattan bahsettiniz. Daha önce ameliyat oldunuz mu? | Peki, hiç ameliyat oldunuz mu? *(after `hypertension`)* | T1. Opens `surgery_detail`. |
| `surgery_list` | Hangi ameliyatları oldunuz? Hatırladığınız kadarını söylemeniz yeterli. | Hangi ameliyatları oldunuz? Hatırladıklarınızı söylemeniz yeterli. | — | Hangi ameliyatlar? Hatırladıklarınız yeterli. *(after `previous_surgery`)* | T1 · module `surgery_detail`. Free text. |
| `fall_risk` | Bunlardan sizin için geçerli olan var mı? Birden fazlasını seçebilirsiniz. | Yürümek, görmek ya da düşmeyle ilgili bunlardan size uyan var mı? Birkaçını birden seçebilirsiniz. | — | — | T2. "geçerli olan" sounded like a form. The new text names the topic, so a listener without the screen knows what the options are about. Dignity: it does not mention age. The options are unchanged. |
| `blood_group` | Kan grubunuzu biliyor musunuz? Biliyorsanız listeden seçebilirsiniz. | Kan grubunuzu biliyor musunuz? Bilmiyorsanız Bilmiyorum diyebilirsiniz. | — | — | T2. Names the "Bilmiyorum" option. The options are unchanged. |
| `height_cm` | Boyunuz yaklaşık kaç santimetre? | *kept as today* | — | — | T2. Already short and plain. The unit "santimetre" is unchanged. |
| `weight_kg` | Kilonuz yaklaşık kaç kilogram? | Yaklaşık kaç kilosunuz? Tahmini söylemeniz yeterli. | — | Peki kilonuz yaklaşık kaç? *(after `height_cm`)* | T2. Dignity: an estimate is enough. The unit "kilogram" is unchanged on the screen. |
| `lmp_days_ago` | Son adet kanamanız yaklaşık kaç gün önce başladı? | Son âdetiniz yaklaşık kaç gün önce başladı? Tahmini söylemeniz yeterli. | — | — | T1 · module `obstetric`. "adet kanaması" becomes the everyday "âdet". The unit "gün" is unchanged. |
| `gravida` | Şimdiye kadar toplam kaç kez hamile kaldınız? Şu anki gebelik varsa onu da sayın. | Bugüne kadar kaç kez hamile kaldınız? Şu an hamileyseniz onu da sayın. | — | — | T2 · module `obstetric`. Same count: the current pregnancy is included. |
| `parite` | Kaç kez doğum yaptınız? | *kept as today* | — | — | T2 · module `obstetric`. Already plain. A V3 "Kaçı doğumla sonuçlandı?" was rejected because it changes what is counted. |
| `abortus` | Kaç kez düşük yaptınız? | Kaç kez düşük yaptınız? Hiç olmadıysa sıfır diyebilirsiniz. | — | — | T2 · module `obstetric`. Sensitive: the second sentence makes "none" easy to say. Same count. |
| `dc_count` | Kaç kez küretaj oldunuz? | Kaç kez küretaj oldunuz? Hiç olmadıysa sıfır diyebilirsiniz. | — | — | T2 · module `obstetric`. "küretaj" is kept on purpose: the everyday "kürtaj" usually means an abortion and would change what is counted. |
| `ectopic_count` | Kaç kez dış gebelik geçirdiniz? | Kaç kez dış gebelik geçirdiniz? Hiç olmadıysa sıfır diyebilirsiniz. | — | — | T2 · module `obstetric`. Same count. |
| `living_children` | Kaç yaşayan çocuğunuz var? | Hayatta olan kaç çocuğunuz var? | — | — | T2 · module `obstetric`. Dignity: "Kaç yaşayan çocuğunuz var?" sounded blunt. Still counts only living children. |
| `father_blood_group` | Bebeğin babasının kan grubunu biliyor musunuz? Biliyorsanız listeden seçebilirsiniz. | Bebeğin babasının kan grubunu biliyor musunuz? Bilmiyorsanız Bilmiyorum diyebilirsiniz. | — | — | T2 · module `obstetric`. Same pattern as `blood_group`. The options are unchanged. |

#### `common` · medications (İlaçlarınız ve alerjileriniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `allergies` | Herhangi bir ilaca, yiyeceğe ya da başka bir şeye alerjiniz var mı? | Bir ilaca, yiyeceğe ya da başka bir şeye alerjiniz var mı? | Alerjiden bahsettiniz. Bir şeye alerjiniz var mı? | — | T0. Only "Herhangi" was dropped. Opens `allergy_detail`. |
| `allergy_list` | Neye alerjiniz var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz. | Neye alerjiniz var? Aklınıza gelenleri söylemeniz yeterli. | — | Peki, neye alerjiniz var? *(after `allergies`)* | T1 · module `allergy_detail`. Free text. A typed answer still works: the input does not change. |
| `current_medicines` | Her gün ya da düzenli kullandığınız bir ilaç var mı? | *kept as today* | İlaçlarınızdan bahsettiniz. Düzenli kullandığınız bir ilaç var mı? | Peki, düzenli kullandığınız bir ilaç var mı? *(after `allergies`, `allergy_list`)* | T0. Today's text is already natural. Opens `medicine_detail`. |
| `medicine_list` | Hangi ilaçları kullanıyorsunuz? Hatırladığınız kadarını söylemeniz yeterli. | Hangi ilaçları kullanıyorsunuz? Hatırladıklarınızı söylemeniz yeterli. | — | Hangileri? Hatırladıklarınızı söylemeniz yeterli. *(after `current_medicines`)* | T1 · module `medicine_detail`. The V3 text is shared with the child pack (one clip). The help text is unchanged. |

#### `common` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `severe_bleeding` | Şu anda vücudunuzun herhangi bir yerinde durmayan bir kanama var mı? | Şu an vücudunuzda durmayan bir kanama var mı? | Kanamadan bahsettiniz. Şu an durmayan bir kanama var mı? | — | T0. **RED** `r_severe_bleeding`: yes = flag. "Şu an" and "durmayan" are kept. "Herhangi bir yerinde" is covered by "vücudunuzda". The why text is unchanged. |

**`common`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `chief_complaint` | What brings you here today? You can tell me in your own words. | ما الذي أتى بكم إلى هنا اليوم؟ يمكنكم أن تحكوا بكلماتكم الخاصة. | Что привело Вас сегодня к нам? Можете рассказать своими словами. |
| `sex` | Could you tell me your sex? You do not have to say if you prefer not to. | هل يمكنكم أن تخبرونا بجنسكم؟ ولكم ألا تذكروه إن شئتم. | Укажите, пожалуйста, Ваш пол. Если не хотите, можно не указывать. |
| `pregnancy` | Could you be pregnant at the moment? If you are not sure, you can say I don't know. | هل يمكن أن تكوني حاملًا الآن؟ إن لم تكوني متأكدة يمكنك أن تقولي لا أعرف. | Можете ли Вы сейчас быть беременны? Если не уверены, скажите «не знаю». |
| `allergies` | Are you allergic to any medicine, food or anything else? *(already signed)* | هل لديكم حساسية من دواء أو طعام أو أي شيء آخر؟ | Есть ли у Вас аллергия на лекарство, еду или что-то ещё? |
| `allergy_list` | What are you allergic to? Just tell me what comes to mind. | ممّ لديكم حساسية؟ يكفي أن تذكروا ما يخطر ببالكم. | На что у Вас аллергия? Достаточно назвать то, что вспомните. |
| `medicine_list` | Which medicines do you take? Just tell me the ones you remember. | ما الأدوية التي تتناولونها؟ يكفي أن تذكروا ما تتذكرونه. | Какие лекарства Вы принимаете? Достаточно назвать те, что помните. *(already signed)* |
| `severe_bleeding` | Right now, is there bleeding anywhere on your body that will not stop? *(already signed)* | هل يوجد الآن نزيف لا يتوقف في جسمكم؟ | Есть ли у Вас сейчас кровотечение, которое не останавливается? |
| `pain_present` | Do you have pain anywhere right now? | هل تشعرون الآن بألم في أي مكان؟ | Сейчас у Вас что-нибудь болит? |
| `pain_score` | From zero to ten, what number would you give your pain? Zero is none, ten is unbearable. | من صفر إلى عشرة، كم تعطون ألمكم؟ صفر لا ألم، وعشرة لا يُحتمل. | Как Вы оцените боль от нуля до десяти? Ноль — боли нет, десять — невыносимо. |
| `pain_sites` | Where is your pain? If it is in several places, you can choose them all. | أين تشعرون بالألم؟ إن كان في أكثر من مكان يمكنكم اختيارها كلها. | Где у Вас болит? Если в нескольких местах, можно выбрать все. |
| `pain_qualities` | What is your pain like? You can choose the ones that fit. | كيف هو ألمكم؟ يمكنكم اختيار ما ينطبق عليكم. | Какая у Вас боль? Выберите то, что подходит. |
| `chronic_illness` | Do you have a long-term health problem that a doctor has told you about? | هل لديكم مشكلة صحية مستمرة منذ وقت طويل أخبركم بها طبيب؟ | Есть ли у Вас давняя проблема со здоровьем, о которой Вам говорил врач? |
| `diabetes` | Have you ever been told that you have diabetes? *(already signed)* | هل قيل لكم يومًا إنكم مصابون بمرض السكري؟ | Вам когда-нибудь говорили, что у Вас сахарный диабет? |
| `hypertension` | Have you ever been told that you have high blood pressure? *(already signed)* | هل قيل لكم يومًا إن ضغط دمكم مرتفع؟ | Вам когда-нибудь говорили, что у Вас высокое давление? |
| `previous_surgery` | Have you ever had an operation? | هل أُجريت لكم عملية جراحية من قبل؟ *(already signed)* | Вам когда-нибудь делали операцию? |
| `surgery_list` | Which operations have you had? Just tell me the ones you remember. | ما العمليات التي أُجريت لكم؟ يكفي أن تذكروا ما تتذكرونه. | Какие операции Вам делали? Достаточно назвать те, что помните. *(already signed)* |
| `fall_risk` | Do any of these about walking, eyesight or falls apply to you? You can choose more than one. | هل ينطبق عليكم شيء من هذه الأمور المتعلقة بالمشي أو النظر أو السقوط؟ يمكنكم اختيار أكثر من واحد. | Подходит ли Вам что-то из этого о ходьбе, зрении или падениях? Можно выбрать несколько. |
| `blood_group` | Do you know your blood group? If not, you can say I don't know. | هل تعرفون فصيلة دمكم؟ إن لم تعرفوها يمكنكم أن تقولوا لا أعرف. | Вы знаете свою группу крови? Если нет, скажите «не знаю». |
| `weight_kg` | About how much do you weigh? A rough idea is enough. | كم وزنكم تقريبًا؟ يكفي رقم تقريبي. | Сколько Вы примерно весите? Достаточно приблизительно. |
| `lmp_days_ago` | About how many days ago did your last period start? A rough idea is enough. | منذ كم يوم تقريبًا بدأت آخر دورة شهرية لكِ؟ يكفي رقم تقريبي. | Примерно сколько дней назад начались последние месячные? Достаточно приблизительно. |
| `gravida` | How many times have you been pregnant? If you are pregnant now, count that too. | كم مرة حملتِ حتى الآن؟ إن كنتِ حاملًا الآن فاحسبي هذا الحمل أيضًا. | Сколько раз Вы были беременны? Если Вы беременны сейчас, посчитайте и эту беременность. |
| `abortus` | How many miscarriages have you had? If none, you can say zero. | كم مرة حدث لكِ إجهاض؟ إن لم يحدث يمكنكِ أن تقولي صفر. | Сколько у Вас было выкидышей? Если не было, скажите «ноль». |
| `dc_count` | How many times have you had a D and C, a scraping of the womb? If none, you can say zero. | كم مرة أُجري لكِ تجريف للرحم؟ إن لم يحدث يمكنكِ أن تقولي صفر. | Сколько раз Вам делали выскабливание матки? Если не было, скажите «ноль». |
| `ectopic_count` | How many ectopic pregnancies have you had? If none, you can say zero. | كم مرة حدث لكِ حمل خارج الرحم؟ إن لم يحدث يمكنكِ أن تقولي صفر. | Сколько у Вас было внематочных беременностей? Если не было, скажите «ноль». |
| `living_children` | How many of your children are living? | كم عدد أطفالكِ الأحياء؟ | Сколько у Вас живых детей? *(already signed)* |
| `father_blood_group` | Do you know the blood group of the baby's father? If not, you can say I don't know. | هل تعرفين فصيلة دم والد الطفل؟ إن لم تعرفيها يمكنكِ أن تقولي لا أعرف. | Вы знаете группу крови отца ребёнка? Если нет, скажите «не знаю». |

### 2.2 `common_cocuk`

#### `common_cocuk` · complaint (Şikâyetiniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `chief_complaint` | Çocuğunuzu bugün buraya ne getirdi? Kendi sözlerinizle kısaca anlatabilirsiniz. | Çocuğunuzu bugün buraya ne getirdi? Kendi sözlerinizle anlatabilirsiniz. | — | — | T0. As in the adult pack, "kısaca" removed. |
| `onset` | Çocuğunuzun bu şikâyeti ne zamandır var? | *kept as today* | — | — | T0. Signed in revision 7 (A4b). Already spoken. |
| `onset_unit` | Peki, bunu gün, hafta, ay ya da yıl olarak düşünürsek hangisi? | — (never asked) | — | — | T1 · `derived_from: onset`: never asked, filled only from the onset answer. No variant. |
| `onset_amount` | Yaklaşık ne kadar önce başladı? Sadece sayıyı söylemeniz yeterli. | — (never asked) | — | — | T1 · `derived_from: onset`: never asked, filled only from the onset answer. No variant. |
| `severity` | Sizce çocuğunuzun şikâyeti şu anda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz demek. | *kept as today* | — | Sizce şu an ne kadar şiddetli? 0 hiç yok, 10 dayanılmaz demek. *(after `onset`)* | T0. The anchors are unchanged. |
| `child_fever` | Çocuğunuzun ateşi var mı, ya da son günlerde ateşlendi mi? | Çocuğunuzun şu an ya da son günlerde ateşi var mı? | Ateşten bahsettiniz. Çocuğunuzun şu an ya da son günlerde ateşi var mı? | — | T0. Today's two-question text ("var mı, ya da … ateşlendi mi?") becomes one question that still covers now and recent days. Together with infant under three months it leads to RED. The brief's "şu an da var mı?" was not used, because it would drop recent fever. |

#### `common_cocuk` · history (Sağlık bilgileriniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `age_years` | Çocuğunuz kaç yaşında? Bir yaşından küçükse sıfır diyebilirsiniz. | *kept as today* | Yaşını söylemiştiniz. Çocuğunuz kaç yaşında? Bir yaşından küçükse sıfır deyin. | — | T0. Age opens `infant` (under 1) and `pregnancy` (12 and over). V2 keeps the zero hint. |
| `sex` | Çocuğunuzun cinsiyeti nedir? | Çocuğunuzun cinsiyetini söyler misiniz? | — | — | T0. "Kız mı, erkek mi?" was rejected because the option labels are "Kadın" and "Erkek" and would not match. The options are unchanged. |
| `infant_under_3_months` | Bebeğiniz üç aylıktan küçük mü? | *kept as today* | — | — | T0 · module `infant`. Already plain. Yes means under three months (it feeds the infant fever rule), so the polarity must not change. |
| `pregnancy` | Çocuğunuzun şu anda hamile olma ihtimali var mı? | *kept as today* | — | — | T0 · module `pregnancy`. Sensitive, asked to the parent. Today's wording and help text stay. No V2, because a told fact here is too delicate to read back. |

#### `common_cocuk` · medications (İlaçlarınız ve alerjileriniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `allergies` | Çocuğunuzun herhangi bir ilaca, yiyeceğe ya da başka bir şeye alerjisi var mı? | Çocuğunuzun bir ilaca, yiyeceğe ya da başka bir şeye alerjisi var mı? | Alerjiden bahsettiniz. Çocuğunuzun bir şeye alerjisi var mı? | — | T0. Only "herhangi" was dropped. |
| `allergy_list` | Neye alerjisi var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz. | Neye alerjisi var? Aklınıza gelenleri söylemeniz yeterli. | — | Peki, neye alerjisi var? *(after `allergies`)* | T1 · module `allergy_detail`. Free text. |
| `current_medicines` | Çocuğunuzun her gün ya da düzenli kullandığı bir ilaç var mı? | *kept as today* | İlaçlarından bahsettiniz. Düzenli kullandığı bir ilaç var mı? | Peki, düzenli kullandığı bir ilaç var mı? *(after `allergies`, `allergy_list`)* | T0. Already natural. |
| `medicine_list` | Hangi ilaçları kullanıyor? Hatırladığınız kadarını söylemeniz yeterli. | Hangi ilaçları kullanıyor? Hatırladıklarınızı söylemeniz yeterli. | — | Hangileri? Hatırladıklarınızı söylemeniz yeterli. *(after `current_medicines`)* | T1 · module `medicine_detail`. The V3 text is shared with the adult pack. |

#### `common_cocuk` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `severe_bleeding` | Şu anda çocuğunuzun vücudunun herhangi bir yerinde durmayan bir kanama var mı? | Çocuğunuzun şu an vücudunda durmayan bir kanama var mı? | Kanamadan bahsettiniz. Çocuğunuzda şu an durmayan bir kanama var mı? | — | T0. **RED**: yes = flag. "şu an" and "durmayan" are kept. |
| `child_lethargy` | Çocuğunuz her zamankinden çok daha uykulu ve gevşek mi, ya da onu uyandırmakta zorlanıyor musunuz? | Çocuğunuz her zamankinden çok daha uykulu ve gevşek mi? Onu uyandırmakta zorlanıyorsanız da evet deyin. | Uykululuktan bahsettiniz. Çocuğunuz her zamankinden çok daha uykulu ve gevşek mi? Uyandırmakta zorlanıyorsanız da evet deyin. | — | T0. **RED**: yes = flag. Today's text holds two questions ("… mi, ya da … zorlanıyor musunuz?"). The OR is now spelled out as "… da evet deyin". Same meaning and polarity, one question mark. 15 words, above the target; shortening it would drop a criterion. |
| `child_breathing_difficulty` | Çocuğunuz nefes almakta zorlanıyor mu, ya da nefes alırken kaburgaların arası içeri çekiliyor mu? | Çocuğunuz nefes almakta zorlanıyor mu? Nefes alırken kaburga araları içeri çekiliyorsa da evet deyin. | Nefesinden bahsettiniz. Çocuğunuz nefes almakta zorlanıyor mu? Kaburga araları içeri çekiliyorsa da evet deyin. | — | T0. **RED**: yes = flag. The same OR pattern as `child_lethargy`. |
| `child_dehydration` | Çocuğunuz her zamankinden çok daha az çiş yapıyor mu, ya da ağzı çok kuru ve ağlarken gözyaşı gelmiyor mu? | Çocuğunuz her zamankinden çok daha az çiş yapıyor mu? Ağzı çok kuruysa ve ağlarken gözyaşı gelmiyorsa da evet deyin. | — | — | T0. **RED**: yes = flag. **High meaning risk.** Today's text is A OR (B AND C), and the V1 keeps exactly that grouping ("kuruysa ve … gelmiyorsa"). The clinician must confirm the AND was intended. 19 words, above the target. V2 is "—" because it would be too long to speak, so a told fact keeps today's told lead-in with V1. |
| `child_seizure` | Bu hastalık sırasında çocuğunuzda bilinç kaybıyla birlikte kasılma ya da titreme nöbeti oldu mu? | Bu hastalık sırasında çocuğunuzun kendinden geçip kasıldığı ya da titrediği bir nöbet oldu mu? | Nöbetten bahsettiniz. Bu hastalık sırasında kendinden geçip kasıldığı ya da titrediği bir nöbet oldu mu? | — | T0. **RED**: yes = flag. **Meaning risk:** loss of consciousness must apply to both shaking and stiffening, so ordinary feverish shivering is not counted. "kendinden geçip … bir nöbet" binds both. The clinician should check that it does not read as "titredi mi" alone. "bilinç kaybı" became the everyday "kendinden geçmek". |

**`common_cocuk`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `chief_complaint` | What brings your child here today? You can tell me in your own words. | ما الذي أتى بطفلكم إلى هنا اليوم؟ يمكنكم أن تحكوا بكلماتكم الخاصة. | Что привело Вашего ребёнка сегодня к нам? Можете рассказать своими словами. |
| `sex` | Could you tell me your child's sex? | هل يمكنكم أن تخبرونا بجنس طفلكم؟ | Укажите, пожалуйста, пол ребёнка. *(already signed)* |
| `child_fever` | Does your child have a fever now, or have they had one in the last few days? | هل لدى طفلكم حمّى الآن أو في الأيام الأخيرة؟ | Есть ли у ребёнка температура сейчас или в последние дни? |
| `allergies` | Is your child allergic to any medicine, food or anything else? *(already signed)* | هل لدى طفلكم حساسية من دواء أو طعام أو أي شيء آخر؟ | Есть ли у ребёнка аллергия на лекарство, еду или что-то ещё? |
| `allergy_list` | What is your child allergic to? Just tell me what comes to mind. | ممّ لدى طفلكم حساسية؟ يكفي أن تذكروا ما يخطر ببالكم. | На что у ребёнка аллергия? Достаточно назвать то, что вспомните. |
| `medicine_list` | Which medicines does your child take? Just tell me the ones you remember. | ما الأدوية التي يتناولها طفلكم؟ يكفي أن تذكروا ما تتذكرونه. | Какие лекарства принимает ребёнок? Достаточно назвать те, что помните. *(already signed)* |
| `severe_bleeding` | Right now, is your child bleeding anywhere and it will not stop? | هل يوجد الآن نزيف لا يتوقف في جسم طفلكم؟ | Есть ли у ребёнка сейчас кровотечение, которое не останавливается? |
| `child_lethargy` | Is your child much sleepier and floppier than usual? If it is hard to wake them, please say yes too. | هل طفلكم أكثر نعاسًا وارتخاءً بكثير من المعتاد؟ إذا كنتم تجدون صعوبة في إيقاظه فقولوا نعم أيضًا. | Ребёнок намного более сонный и вялый, чем обычно? Если его трудно разбудить, тоже ответьте «да». |
| `child_breathing_difficulty` | Is your child having trouble breathing? If the skin between the ribs pulls in when they breathe, please say yes too. | هل يجد طفلكم صعوبة في التنفس؟ إذا كان الجلد بين الأضلاع ينسحب إلى الداخل عند التنفس فقولوا نعم أيضًا. | Ребёнку трудно дышать? Если при вдохе втягиваются промежутки между рёбрами, тоже ответьте «да». |
| `child_dehydration` | Is your child passing much less urine than usual? If their mouth is very dry and no tears come when they cry, please say yes too. | هل يتبوّل طفلكم أقل بكثير من المعتاد؟ إذا كان فمه جافًا جدًا ولا تنزل دموعه عند البكاء فقولوا نعم أيضًا. | Ребёнок мочится намного реже, чем обычно? Если во рту очень сухо и при плаче нет слёз, тоже ответьте «да». |
| `child_seizure` | During this illness, has your child had a fit where they passed out and went stiff or shook? | خلال هذا المرض، هل أصابت طفلكم نوبة فقد فيها وعيه مع تشنج أو ارتعاش؟ | Во время этой болезни у ребёнка был приступ, когда он терял сознание и его сводило или трясло? |

### 2.3 `common_genel`

#### `common_genel` · complaint (Şikâyetiniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `fever` | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? | Şu an ya da son günlerde ateşiniz var mı? | Ateşten bahsettiniz. Şu an ya da son günlerde ateşiniz var mı? | — | T1. One question for "now or recently" (today's text has two). The same text is used in dahiliye, enfeksiyon and göğüs (one clip). T1, no rule in this pack. |

#### `common_genel` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `self_harm_thoughts` | Bu soruyu herkese soruyoruz. Son zamanlarda kendinize zarar vermeyi ya da hayatınıza son vermeyi düşündüğünüz oldu mu? | *kept as today* | — | — | T0. **RED**: yes = flag. **Kept as today on purpose.** It is a validated, gentle screening form, and the clarify template already gives the plainer "canınıza kıymayı". V2 is "—": a read-back ("bundan bahsettiniz") could feel like an accusation or push the answer. Any change needs psychiatric review. |

#### `common_genel` · details (Ayrıntılar)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `general_symptoms` | Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz. | Son zamanlarda bunlardan hangilerini fark ettiniz? Birkaçını birden seçebilirsiniz. | — | — | T2. "Bunlardan hangileri sizde var?" was the most mechanical line in the packs. The options are unchanged. |

**`common_genel`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `fever` | Do you have a fever now, or have you had one in the last few days? | هل لديكم حمّى الآن أو في الأيام الأخيرة؟ | Есть ли у Вас температура сейчас или в последние дни? |
| `general_symptoms` | Which of these have you noticed lately? You can choose more than one. | أيٌّ من هذه لاحظتموه مؤخرًا؟ يمكنكم اختيار أكثر من واحد. | Что из этого Вы замечали в последнее время? Можно выбрать несколько. |

### 2.4 `beyin_cerrahisi` (includes `common`)

#### `beyin_cerrahisi` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `sudden_one_side_weakness` | Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma oldu mu? | Birden yüzünüzün, kolunuzun ya da bacağınızın bir yanında güçsüzlük ya da uyuşma oldu mu? | Güçsüzlükten bahsettiniz. Yüzünüzün, kolunuzun ya da bacağınızın bir yanında birden güçsüzlük ya da uyuşma oldu mu? | — | T0. **RED**: yes = flag. Moving "Birden" to the front stresses that the onset was sudden. One side, face, arm and leg are all kept. Same text as noroloji (one clip). |
| `bladder_bowel_change` | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı? | Bel ağrınızla birlikte idrarınızı ya da büyük tuvaletinizi tutmakta yeni bir zorluk başladı mı? | Tuvaletten bahsettiniz. Bel ağrınızla birlikte idrarı ya da büyük tuvaleti tutmakta yeni bir zorluk başladı mı? | — | T0. **RED**: yes = flag. "dışkı" became the everyday, gentler "büyük tuvalet". "yeni" and "birlikte" are kept. Outside scope: in this pack the item is unconditional, yet the text assumes back pain (today's text does too). |

**`beyin_cerrahisi`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `sudden_one_side_weakness` | Did weakness or numbness come on suddenly in one side of your face, arm or leg? | هل حدث فجأة ضعف أو خدر في جانب واحد من وجهكم أو ذراعكم أو ساقكم؟ | Внезапно появлялись слабость или онемение в одной половине лица, в руке или ноге? |
| `bladder_bowel_change` | Together with your back pain, has a new problem started with holding your urine or your bowels? | مع ألم الظهر، هل بدأت صعوبة جديدة في التحكم في البول أو البراز؟ | Вместе с болью в пояснице появились ли новые трудности с удержанием мочи или стула? |

### 2.5 `dahiliye` (includes `common`)

#### `dahiliye` · complaint (Şikâyetiniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `fever_present` | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? | Şu an ya da son günlerde ateşiniz var mı? | Ateşten bahsettiniz. Şu an ya da son günlerde ateşiniz var mı? | — | T0. Opens the `fever` module. The same text as `fever` (one clip). |
| `abdominal_pain` | Karnınızda ağrı var mı? | *kept as today* | Karın ağrısından bahsettiniz, doğru anladım mı? | — | T0. Opens `abdominal`, which holds a RED. V2 is a confirmation; yes still means pain. It adds no time word, so it cannot narrow the item. |

#### `dahiliye` · history (Sağlık bilgileriniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `chronic_conditions` | Daha önce size bunlardan hangileri söylendi? Birden fazlasını seçebilirsiniz. | Bir doktor size bunlardan hangilerini söyledi? Birkaçını birden seçebilirsiniz. | — | — | T1. The same text as kardiyoloji `heart_history` (one clip). The options are unchanged. |

#### `dahiliye` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `blood_vomit_stool` | Kusmuğunuzda kan veya dışkınızda kan ya da kapkara renk gördünüz mü? | Kusmuğunuzda ya da dışkınızda kan gördünüz mü? Dışkınız kapkara olduysa da evet deyin. | Bundan bahsettiniz, bir kez daha soruyorum. Kusmuğunuzda ya da dışkınızda kan gördünüz mü? Dışkınız kapkara olduysa da evet deyin. | — | T0. **RED**: yes = flag. Today's three-way OR (blood in vomit, blood in stool, black stool) is kept: the third is spelled out with "da evet deyin". The V2 lead is generic on purpose, because melena told as "kapkara" is not "kanama". Same text as gastroenteroloji. |
| `abd_sudden_severe` | Karın ağrınız birden başladı ve çok mu şiddetli? | Karnınızda birden başlayan çok şiddetli bir ağrı var mı? *(already signed elsewhere; no new clip)* | Karın ağrısından bahsettiniz. Birden başlayan çok şiddetli bir ağrı var mı? | — | T0 · module `abdominal`. **RED**: yes = flag. **This is the owner's example.** Today's text "birden başladı ve çok mu şiddetli?" is split into one picture: "birden başlayan çok şiddetli bir ağrı". It is byte-identical to the signed gastroenteroloji text, so it needs no new clip. AND (sudden and very severe) is preserved. |

#### `dahiliye` · details (Ayrıntılar)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `fever_max` | Ölçtüyseniz, ateşiniz en yüksek kaç dereceydi? | *kept as today* | — | Ölçtüyseniz en yüksek kaç dereceydi? *(after `fever_present`)* | T1 · module `fever`. The unit and the YELLOW `y_high_fever` threshold are unchanged. |
| `fever_days` | Ateşiniz kaç gündür sürüyor? | *kept as today* | — | Kaç gündür sürüyor? *(after `fever_max`)* | T1 · module `fever`. The V3 is used only straight after `fever_max`, so "it" means the fever. The YELLOW `y_long_fever` threshold is unchanged. |
| `digestive_symptoms` | Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz. | Mide ya da bağırsakla ilgili bunlardan hangileri oluyor? Birkaçını birden seçebilirsiniz. | — | — | T2. Names the topic. The options are unchanged. |
| `weight_loss` | Son birkaç ayda, uğraşmadığınız halde kilo verdiniz mi? | Son birkaç ayda, istemeden kilo verdiniz mi? | Kilo vermekten bahsettiniz. Son birkaç ayda istemeden kilo verdiniz mi? | — | T2. "uğraşmadığınız halde" became "istemeden" (the same meaning, everyday Turkish). The same text is used in göğüs. |
| `fatigue` | Son zamanlarda kendinizi her zamankinden yorgun hissediyor musunuz? | *kept as today* | Yorgunluktan bahsettiniz. Son zamanlarda her zamankinden daha yorgun musunuz? | Peki, son zamanlarda her zamankinden daha yorgun musunuz? *(after `weight_loss`)* | T2. Already natural. |
| `urination_change` | Tuvalete çıkarken yanma oluyor mu, ya da çok sık mı tuvalete gidiyorsunuz? | İdrar yaparken yanma ya da çok sık tuvalete gitme oluyor mu? | İdrardan bahsettiniz. İdrar yaparken yanma ya da çok sık tuvalete gitme oluyor mu? | — | T2. Two questions become one with "ya da". "Tuvalete çıkarken" was vague and became "İdrar yaparken". |

**`dahiliye`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `blood_vomit_stool` | Have you seen blood in your vomit or stool? If your stool has been pitch-black, please say yes too. | هل رأيتم دمًا في القيء أو البراز؟ إذا كان البراز أسود قاتمًا فقولوا نعم أيضًا. | Вы замечали кровь в рвоте или в стуле? Если стул был чёрным как дёготь, тоже ответьте «да». |
| `fever_present` | Do you have a fever now, or have you had one in the last few days? | هل لديكم حمّى الآن أو في الأيام الأخيرة؟ | Есть ли у Вас температура сейчас или в последние дни? |
| `abd_sudden_severe` | Do you have very strong tummy pain that started suddenly? *(already signed)* | هل لديكم ألم شديد جدًا في البطن بدأ فجأة؟ *(already signed)* | Есть ли у Вас очень сильная боль в животе, которая началась внезапно? *(already signed)* |
| `digestive_symptoms` | Which of these stomach or bowel problems do you have? You can choose more than one. | أيٌّ من مشكلات المعدة أو الأمعاء هذه لديكم؟ يمكنكم اختيار أكثر من واحد. | Что из этого бывает у Вас с желудком или кишечником? Можно выбрать несколько. |
| `weight_loss` | In the last few months, have you lost weight without meaning to? | هل خسرتم وزنًا خلال الأشهر القليلة الماضية دون أن تقصدوا ذلك؟ | За последние несколько месяцев Вы похудели, не стараясь этого? *(already signed)* |
| `urination_change` | Do you have burning when you pass urine, or do you go to the toilet very often? | هل لديكم حرقة عند التبوّل أو تذهبون إلى الحمّام كثيرًا جدًا؟ | Бывает ли жжение при мочеиспускании или очень частые походы в туалет? |
| `chronic_conditions` | Which of these has a doctor told you that you have? You can choose more than one. | أيٌّ من هذه أخبركم طبيب أنكم مصابون به؟ يمكنكم اختيار أكثر من واحد. | Что из этого Вам говорил врач? Можно выбрать несколько. |

### 2.6 `dermatoloji` (includes `common`)

#### `dermatoloji` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `rash_with_mouth_eye_sores` | Derinizdeki döküntüyle birlikte ağzınızda, gözlerinizde ya da cinsel bölgenizde yara veya su toplaması var mı? | *kept as today* | — | — | T0. **RED**: yes = flag. Kept as today. It is already plain, and "cinsel bölgenizde" is the gentle form; any shortening would drop a site. |
| `sudden_face_swelling` | Yüzünüzde, dudaklarınızda ya da dilinizde aniden başlayan bir şişlik var mı? | *kept as today* | Şişlikten bahsettiniz. Yüzünüzde, dudaklarınızda ya da dilinizde aniden başlayan bir şişlik var mı? | — | T0. **RED**: yes = flag. Kept as today; "aniden" is spoken Turkish too. |

### 2.7 `dis_hekimligi` (includes `common`)

#### `dis_hekimligi` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `face_neck_swelling_airway` | Yüzünüzde ya da boynunuzda şişlikle birlikte yutmakta veya nefes almakta zorluk var mı? | Yüzünüzde ya da boynunuzda şişlik varken yutkunmakta ya da nefes almakta zorlanıyor musunuz? | — | — | T0. **RED**: yes = flag. "şişlikle birlikte … zorluk var mı" became a spoken verb form. The AND (swelling with swallowing or breathing difficulty) is kept with "varken". |

**`dis_hekimligi`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `face_neck_swelling_airway` | With swelling in your face or neck, are you having trouble swallowing or breathing? | مع وجود تورّم في الوجه أو الرقبة، هل تجدون صعوبة في البلع أو التنفس؟ | При отёке лица или шеи Вам трудно глотать или дышать? |

### 2.9 `enfeksiyon_hastaliklari` (includes `common`)

#### `enfeksiyon_hastaliklari` · complaint (Şikâyetiniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `fever_present` | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? | Şu an ya da son günlerde ateşiniz var mı? | Ateşten bahsettiniz. Şu an ya da son günlerde ateşiniz var mı? | — | T0. Opens `fever_signs` (two REDs). The same text as `fever`. |

#### `enfeksiyon_hastaliklari` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `fever_stiff_neck` | Ateşinizle birlikte ense sertliği, yani başınızı öne eğerken zorlanma var mı? | Ateşinizle birlikte, başınızı öne eğmeyi zorlaştıran bir ense sertliği var mı? | — | — | T0 · module `fever_signs`. **RED**: yes = flag. The "yani" gloss became a relative clause, so stiffness is still defined by the difficulty bending forward. One question. |
| `fever_non_fading_rash` | Ateşinizle birlikte, üzerine bastırınca solmayan morumsu bir döküntü var mı? | *kept as today* | — | — | T0 · module `fever_signs`. **RED**: yes = flag. Kept as today. It is plain, and the press test must be stated in full. |

**`enfeksiyon_hastaliklari`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `fever_present` | Do you have a fever now, or have you had one in the last few days? | هل لديكم حمّى الآن أو في الأيام الأخيرة؟ | Есть ли у Вас температура сейчас или в последние дни? |
| `fever_stiff_neck` | Along with the fever, is your neck stiff so that bending your head forward is hard? | مع الحمّى، هل في رقبتكم تيبّس يصعّب عليكم ثني الرأس إلى الأمام؟ | Вместе с температурой есть ли скованность шеи, из-за которой трудно наклонить голову вперёд? |

### 2.11 `gastroenteroloji` (includes `common`)

#### `gastroenteroloji` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `blood_vomit_stool` | Kusmuğunuzda kan veya dışkınızda kan ya da kapkara renk gördünüz mü? | Kusmuğunuzda ya da dışkınızda kan gördünüz mü? Dışkınız kapkara olduysa da evet deyin. | Bundan bahsettiniz, bir kez daha soruyorum. Kusmuğunuzda ya da dışkınızda kan gördünüz mü? Dışkınız kapkara olduysa da evet deyin. | — | T0. **RED**: yes = flag. As in dahiliye (one clip). |
| `abd_sudden_severe` | Karnınızda birden başlayan çok şiddetli bir ağrı var mı? | *kept as today* | Karın ağrısından bahsettiniz. Birden başlayan çok şiddetli bir ağrı var mı? | — | T0. **RED**: yes = flag. Today's text is the model for the dahiliye rewrite and stays. |

**`gastroenteroloji`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `blood_vomit_stool` | Have you seen blood in your vomit or stool? If your stool has been pitch-black, please say yes too. | هل رأيتم دمًا في القيء أو البراز؟ إذا كان البراز أسود قاتمًا فقولوا نعم أيضًا. | Вы замечали кровь в рвоте или в стуле? Если стул был чёрным как дёготь, тоже ответьте «да». |

### 2.13 `genel_cerrahi` (includes `common`)

#### `genel_cerrahi` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `severe_pain_rigid_abdomen` | Karnınızda çok şiddetli bir ağrı var mı ve karnınız tahta gibi sert mi? | Karnınızda çok şiddetli bir ağrıyla birlikte tahta gibi bir sertlik var mı? | — | — | T0. **RED**: yes = flag. Today's text holds two questions ("var mı ve … sert mi?"). It becomes one picture with the AND kept: severe pain *with* board-like hardness. |
| `vomiting_blood` | Kan kustunuz mu, ya da kusmuğunuz kahve telvesi gibi koyu muydu? | Kan kustunuz mu? Kusmuğunuz kahve telvesi gibi koyu olduysa da evet deyin. | — | — | T0. **RED**: yes = flag. Two questions become one; the OR is spelled out. |

**`genel_cerrahi`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `severe_pain_rigid_abdomen` | Do you have very severe pain in your abdomen together with board-like hardness? | هل لديكم ألم شديد جدًا في البطن مع تصلّب يشبه الخشب؟ | Есть ли у Вас очень сильная боль в животе и при этом живот твёрдый, как доска? |
| `vomiting_blood` | Have you vomited blood? If your vomit looked dark like coffee grounds, please say yes too. | هل تقيّأتم دمًا؟ إذا كان القيء داكنًا مثل تفل القهوة فقولوا نعم أيضًا. | Была ли у Вас рвота кровью? Если рвота была тёмной, как кофейная гуща, тоже ответьте «да». |

### 2.14 `gogus_hastaliklari` (includes `common`)

#### `gogus_hastaliklari` · complaint (Şikâyetiniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `cough_present` | Öksürüğünüz var mı? | *kept as today* | Öksürükten bahsettiniz, doğru anladım mı? | — | T0. Opens `cough`. V2 is a confirmation; yes still means cough. |
| `fever` | Ateşiniz var mı, ya da son günlerde ateşlendiniz mi? | Şu an ya da son günlerde ateşiniz var mı? | Ateşten bahsettiniz. Şu an ya da son günlerde ateşiniz var mı? | — | T1. The same text as `fever` in common_genel. Feeds YELLOW `y_fever_dyspnea` (with `exertional_dyspnea`); yes still means fever now or recently. |
| `exertional_dyspnea` | Yürürken ya da merdiven çıkarken nefesiniz daralıyor mu? | *kept as today* | Nefes darlığından bahsettiniz. Yürürken ya da merdiven çıkarken nefesiniz daralıyor mu? | — | T1. Kept as today (plain). |

#### `gogus_hastaliklari` · history (Sağlık bilgileriniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `smoking` | Sigara içiyor musunuz? | *kept as today* | Sigaradan bahsettiniz. Sigara içiyor musunuz? | — | T1. The options are unchanged. V2 does not say "hâlâ", because that would assume the patient still smokes. |
| `exposure` | İşte ya da evde bunlardan hangileriyle sık sık karşılaşıyorsunuz? Birden fazlasını seçebilirsiniz. | *kept as today* | — | — | T2. Kept as today. It already names the topic (work or home). |

#### `gogus_hastaliklari` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `breathless_at_rest` | Şu anda otururken bile nefes almakta çok zorlanıyor musunuz? | *kept as today* | Nefes darlığından bahsettiniz. Şu an otururken bile nefes almakta çok zorlanıyor musunuz? | — | T0. **RED**: yes = flag. Kept as today (already spoken). V2 keeps "otururken bile" and "çok". |
| `coughing_blood` | Öksürürken ağzınızdan kan geldi mi? | *kept as today* | Kandan bahsettiniz. Öksürürken ağzınızdan kan geldi mi? | — | T0. **RED**: yes = flag. Kept as today. |

#### `gogus_hastaliklari` · details (Ayrıntılar)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `cough_weeks` | Öksürüğünüz kaç haftadır sürüyor? | *kept as today* | — | Kaç haftadır sürüyor? *(after `cough_present`)* | T1 · module `cough`. The unit is unchanged. |
| `sputum` | Öksürünce balgam çıkıyorsa, rengi nasıl? | *kept as today* | — | Balgam çıkıyorsa, rengi nasıl? *(after `cough_weeks`, `cough_present`)* | T2 · module `cough`. The options are unchanged. |
| `night_sweats` | Geceleri ter içinde uyandığınız oluyor mu? | *kept as today* | — | — | T2. Kept as today. |
| `weight_loss` | Son birkaç ayda, uğraşmadığınız halde kilo verdiniz mi? | Son birkaç ayda, istemeden kilo verdiniz mi? | Kilo vermekten bahsettiniz. Son birkaç ayda istemeden kilo verdiniz mi? | — | T2. As in dahiliye (one clip). |

**`gogus_hastaliklari`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `fever` | Do you have a fever now, or have you had one in the last few days? | هل لديكم حمّى الآن أو في الأيام الأخيرة؟ | Есть ли у Вас температура сейчас или в последние дни? |
| `weight_loss` | In the last few months, have you lost weight without meaning to? | هل خسرتم وزنًا خلال الأشهر القليلة الماضية دون أن تقصدوا ذلك؟ | За последние несколько месяцев Вы похудели, не стараясь этого? *(already signed)* |

### 2.15 `goz_hastaliklari` (includes `common`)

#### `goz_hastaliklari` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `sudden_vision_loss` | Bir ya da iki gözünüzde aniden görme kaybı oldu mu? | *kept as today* | — | — | T0. **RED**: yes = flag. Kept as today. "Birden göremez oldunuz mu" was rejected because it suggests total loss, and partial loss must count too. |
| `painful_red_eye_vision` | Gözünüzde ağrı ve kızarıklıkla birlikte görmenizde bir değişiklik var mı? | *kept as today* | — | — | T0. **RED**: yes = flag. Kept as today. |
| `chemical_eye_injury` | Gözünüze kimyasal bir madde, örneğin çamaşır suyu ya da kireç çözücü kaçtı mı? | *kept as today* | — | — | T0. **RED**: yes = flag. Kept as today; the examples help. |

### 2.17 `kadin_dogum` (includes `common`)

#### `kadin_dogum` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `preg_vaginal_bleeding` | Şu anda vajinanızdan kanama var mı? | *kept as today* | — | — | T0 · module `obstetric_warning`. **RED**: yes = flag. Kept as today. Softer words ("alttan kanama") are ambiguous (rectal bleeding), so the clear word stays for safety. The clinician may still decide on dignity grounds. |
| `preg_severe_abdominal_pain` | Karnınızda çok şiddetli bir ağrı var mı? | *kept as today* | — | — | T0 · module `obstetric_warning`. **RED**: yes = flag. Kept as today. |
| `preg_reduced_movements` | Bebeğinizin hareketleri her zamankinden belirgin şekilde azaldı mı? | Bebeğiniz her zamankinden çok daha az mı hareket ediyor? | Bebeğin hareketlerinden bahsettiniz. Her zamankinden çok daha az mı hareket ediyor? | — | T0 · module `obstetric_warning`. **RED**: yes = flag. "belirgin şekilde azaldı" became "çok daha az". The clinician should confirm that "çok daha az" is the same threshold. The help text (Bilmiyorum) is unchanged. |
| `preg_fluid_leak` | Vajinanızdan su gibi bir sıvı geliyor mu? | *kept as today* | — | — | T0 · module `obstetric_warning`. **RED**: yes = flag. Kept as today. |

**`kadin_dogum`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `preg_reduced_movements` | Is your baby moving much less than usual? | هل يتحرك طفلكِ أقل بكثير من المعتاد؟ | Ребёнок шевелится намного меньше, чем обычно? |

### 2.18 `kalp_damar_cerrahisi` (includes `common`)

#### `kalp_damar_cerrahisi` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `cold_painful_limb` | Kolunuzda ya da bacağınızda aniden başlayan ağrıyla birlikte soğukluk, solukluk veya uyuşma var mı? | *kept as today* | — | — | T0. **RED**: yes = flag. Kept as today (one picture, plain words). |
| `tearing_chest_back_pain` | Göğsünüzde ya da sırtınızda aniden başlayan, yırtılır gibi çok şiddetli bir ağrı var mı? | *kept as today* | — | — | T0. **RED**: yes = flag. Kept as today. |

### 2.19 `kardiyoloji` (includes `common`)

#### `kardiyoloji` · complaint (Şikâyetiniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `chest_pain_present` | Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? Şu anda olmasa bile. | *kept as today* | Göğsünüzde ağrı, baskı ya da sıkışma olduğundan bahsettiniz, doğru anladım mı? | — | T0. Signed in revision 7 (A5a); kept. Opens `chest_pain`, which holds two REDs. V2 is a confirmation that keeps all three words. |
| `palpitations` | Kalbinizin çok hızlı ya da düzensiz attığını hissettiğiniz oluyor mu? | *kept as today* | Çarpıntıdan bahsettiniz. Kalbinizin çok hızlı ya da düzensiz attığı oluyor mu? | — | T1. Kept as today. |
| `exertional_dyspnea` | Yürürken ya da merdiven çıkarken eskisinden daha çabuk nefes nefese kalıyor musunuz? | *kept as today* | Nefes darlığından bahsettiniz. Yürürken ya da merdiven çıkarken eskisinden çabuk nefes nefese kalıyor musunuz? | — | T1. Kept as today. The comparison "eskisinden" is kept in V2. |

#### `kardiyoloji` · history (Sağlık bilgileriniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `heart_history` | Daha önce size bunlardan hangileri söylendi? Birden fazlasını seçebilirsiniz. | Bir doktor size bunlardan hangilerini söyledi? Birkaçını birden seçebilirsiniz. | — | — | T2. The same text as dahiliye `chronic_conditions`. |
| `smoking` | Sigara içiyor musunuz? | *kept as today* | Sigaradan bahsettiniz. Sigara içiyor musunuz? | — | T2. As in göğüs (one clip). |

#### `kardiyoloji` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `cp_rest_20min` | Göğüs ağrınız dinlenirken başladı ve 20 dakikadan uzun sürdü mü? | Dinlenirken başlayıp 20 dakikadan uzun süren bir göğüs ağrınız oldu mu? | Göğüs ağrınızdan bahsettiniz. Dinlenirken başlayıp 20 dakikadan uzun sürdü mü? | — | T0 · module `chest_pain`. **RED**: yes = flag. Today's "başladı ve … sürdü mü?" (two verbs, one particle) becomes one picture. Both criteria (at rest, more than 20 minutes) are kept. The help text is unchanged. |
| `cp_sweat_breath` | Göğüs ağrınızla birlikte soğuk ter ya da nefes darlığı oldu mu? | *kept as today* | — | — | T0 · module `chest_pain`. **RED**: yes = flag. Kept as today. The r4 A1 split is open and is not prejudged here. |
| `syncope` | Son günlerde bayıldığınız ya da kısa bir süre kendinizden geçtiğiniz oldu mu? | *kept as today* | Bayılmaktan bahsettiniz. Son günlerde bayıldığınız ya da kısa süre kendinizden geçtiğiniz oldu mu? | — | T0. **RED**: yes = flag. Kept as today. |

#### `kardiyoloji` · details (Ayrıntılar)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `cp_trigger` | Peki, göğüs ağrınız daha çok ne zaman geliyor? | *kept as today* | — | Peki, en çok ne zaman geliyor? *(after `cp_rest_20min`, `cp_sweat_breath`, `chest_pain_present`)* | T1 · module `chest_pain`. Today's text already starts with "Peki". The options are unchanged. |
| `cp_duration` | Göğüs ağrınız geldiğinde genellikle kaç dakika sürüyor? | *kept as today* | — | Geldiğinde genellikle kaç dakika sürüyor? *(after `cp_trigger`)* | T1 · module `chest_pain`. Signed in revision 8 (B2). The unit is unchanged. |
| `cp_character` | Ağrınızı en iyi hangileri anlatıyor? Birden fazlasını seçebilirsiniz. | Göğüs ağrınız nasıl bir ağrı? Size uyanları seçebilirsiniz. | — | Nasıl bir ağrı? Size uyanları seçebilirsiniz. *(after `cp_duration`, `cp_trigger`)* | T2 · module `chest_pain`. Today's text is the same generic line as `pain_qualities`; it now names the chest. The options are unchanged. |
| `cp_radiation` | Ağrı başka bir yere de vuruyor mu? | *kept as today* | Ağrının yayıldığından bahsettiniz. Başka bir yere de vuruyor mu? | Başka bir yere de vuruyor mu? *(after `cp_character`)* | T2 · module `chest_pain`. The options are unchanged. |
| `leg_swelling` | Ayak bileklerinizde ya da bacaklarınızda şişlik fark ettiniz mi? | *kept as today* | — | — | T2. Kept as today. |

**`kardiyoloji`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `cp_rest_20min` | Have you had chest pain that started while you were resting and lasted more than twenty minutes? | هل أصابكم ألم في الصدر بدأ وأنتم في راحة واستمر أكثر من عشرين دقيقة؟ | Была ли у Вас боль в груди, которая началась в покое и длилась дольше двадцати минут? |
| `cp_character` | What is your chest pain like? You can choose the ones that fit. | كيف هو ألم الصدر لديكم؟ يمكنكم اختيار ما ينطبق عليكم. | Какая у Вас боль в груди? Выберите то, что подходит. |
| `heart_history` | Which of these has a doctor told you that you have? You can choose more than one. | أيٌّ من هذه أخبركم طبيب أنكم مصابون به؟ يمكنكم اختيار أكثر من واحد. | Что из этого Вам говорил врач? Можно выбрать несколько. |

### 2.20 `kulak_burun_bogaz` (includes `common`)

#### `kulak_burun_bogaz` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `breathing_difficulty_noisy` | Nefes almakta zorlanıyor musunuz, ya da nefes alırken ıslık gibi bir ses çıkıyor mu? | Nefes almakta zorlanıyor musunuz? Nefes alırken ıslık gibi bir ses çıkıyorsa da evet deyin. | — | — | T0. **RED**: yes = flag. Two questions become one; the OR is spelled out. |
| `cannot_swallow_saliva` | Tükürüğünüzü yutmakta zorlanıyor ya da ağzınızdan akıtıyor musunuz? | *kept as today* | — | — | T0. **RED**: yes = flag. Kept as today: one verb phrase with "ya da". |

**`kulak_burun_bogaz`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `breathing_difficulty_noisy` | Are you having trouble breathing? If there is a whistling sound when you breathe in, please say yes too. | هل تجدون صعوبة في التنفس؟ إذا كان هناك صوت يشبه الصفير عند التنفس فقولوا نعم أيضًا. | Вам трудно дышать? Если при вдохе слышен свист, тоже ответьте «да». |

### 2.22 `noroloji` (includes `common`)

#### `noroloji` · complaint (Şikâyetiniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `headache_present` | Başınız ağrıyor mu? | *kept as today* | Baş ağrısından bahsettiniz, doğru anladım mı? | — | T0. Opens `headache`, which holds the RED `worst_headache`. V2 is a confirmation; a "şu an da" form was rejected because it could keep the module closed for a headache that comes and goes. |
| `vision_change` | Gözlerinizde yeni başlayan bulanıklık, çift görme ya da görme kaybı oldu mu? | *kept as today* | — | — | T1. Kept as today. |
| `seizure` | Yakın zamanda kasılma nöbeti geçirdiğiniz oldu mu? | *kept as today* | Nöbetten bahsettiniz. Yakın zamanda kasılma nöbeti geçirdiniz mi? | — | T1. Kept as today. |
| `dizziness` | Başınız dönüyor mu, ya da dengenizi kaybettiğiniz oluyor mu? | Baş dönmesi ya da dengenizi kaybetme oluyor mu? | Baş dönmesinden bahsettiniz. Baş dönmesi ya da dengenizi kaybetme oluyor mu? | — | T1. Two questions become one. |

#### `noroloji` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `sudden_one_side_weakness` | Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma oldu mu? | Birden yüzünüzün, kolunuzun ya da bacağınızın bir yanında güçsüzlük ya da uyuşma oldu mu? | Güçsüzlükten bahsettiniz. Yüzünüzün, kolunuzun ya da bacağınızın bir yanında birden güçsüzlük ya da uyuşma oldu mu? | — | T0. **RED**: yes = flag. As in beyin cerrahisi (one clip). |
| `sudden_speech_difficulty` | Birden konuşmakta ya da size söyleneni anlamakta zorlandığınız oldu mu? | *kept as today* | — | — | T0. **RED**: yes = flag. Kept as today. |
| `worst_headache` | Bu baş ağrısı birden başladı ve şimdiye kadar yaşadığınız en şiddetli baş ağrısı mı? | Bu baş ağrısı, birden başlayan ve hayatınızda yaşadığınız en şiddetli ağrı mı? | — | — | T0 · module `headache`. **RED**: yes = flag. Today's text has two verbs ("başladı ve … mı?"); it becomes one noun picture. The AND is kept: sudden onset *and* the worst ever. The clinician should confirm that "hayatınızda" is the same as "şimdiye kadar". |

#### `noroloji` · details (Ayrıntılar)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `headache_frequency` | Baş ağrınız ne kadar sık oluyor? | *kept as today* | — | Peki, ne kadar sık oluyor? *(after `headache_present`, `worst_headache`)* | T1 · module `headache`. The options are unchanged. |
| `headache_features` | Baş ağrınız için hangileri doğru? Birden fazlasını seçebilirsiniz. | Baş ağrınızla ilgili bunlardan hangileri size uyuyor? Birkaçını birden seçebilirsiniz. | — | — | T2 · module `headache`. The options are unchanged. |
| `numbness_tingling` | Ellerinizde ya da ayaklarınızda sık sık karıncalanma oluyor mu? | *kept as today* | Karıncalanmadan bahsettiniz. Ellerinizde ya da ayaklarınızda sık sık karıncalanma oluyor mu? | — | T2. Kept as today. |
| `memory_change` | Son zamanlarda eskisinden daha çok şey unuttuğunuzu fark ettiniz mi? | *kept as today* | — | — | T2. Kept as today. Dignity: "unutkan mısınız" was rejected as judgmental. |

**`noroloji`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `sudden_one_side_weakness` | Did weakness or numbness come on suddenly in one side of your face, arm or leg? | هل حدث فجأة ضعف أو خدر في جانب واحد من وجهكم أو ذراعكم أو ساقكم؟ | Внезапно появлялись слабость или онемение в одной половине лица, в руке или ноге? |
| `worst_headache` | Is this headache one that came on suddenly and is the worst pain you have ever had? | هل هذا الصداع بدأ فجأة وهو أشد ألم شعرتم به في حياتكم؟ | Эта головная боль началась внезапно и это самая сильная боль в Вашей жизни? |
| `dizziness` | Do you get dizzy or lose your balance? | هل تشعرون بدوخة أو تفقدون توازنكم؟ | Бывает ли у Вас головокружение или потеря равновесия? *(already signed)* |
| `headache_features` | Which of these fit your headache? You can choose more than one. | أيٌّ من هذه ينطبق على صداعكم؟ يمكنكم اختيار أكثر من واحد. *(already signed)* | Что из этого подходит к Вашей головной боли? Можно выбрать несколько. |

### 2.23 `ortopedi` (includes `common`)

#### `ortopedi` · complaint (Şikâyetiniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `pain_location` | Peki, ağrınız ya da şikâyetiniz tam olarak nerede? | *kept as today* | — | — | T0. Today's text already starts with "Peki". The options are unchanged. Opens `back_pain` (RED). |
| `recent_injury` | Bu şikâyet bir düşme, çarpma ya da kazadan sonra mı başladı? | *kept as today* | Bir düşme ya da kazadan bahsettiniz. Şikâyetiniz bundan sonra mı başladı? | — | T0. Opens `injury` (RED). |
| `hot_swollen_joint` | Ağrıyan yer şiş, kızarık ve dokununca sıcak mı? | *kept as today* | — | — | T1. Kept as today. All three signs (swollen, red, hot) are needed. |

#### `ortopedi` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `limb_cold_numb` | Yaralanan kolunuzda ya da bacağınızda soğukluk, solukluk veya his kaybı var mı? | *kept as today* | — | — | T0 · module `injury`. **RED**: yes = flag. Kept as today. |
| `bladder_bowel_change` | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı? | Bel ağrınızla birlikte idrarınızı ya da büyük tuvaletinizi tutmakta yeni bir zorluk başladı mı? | Tuvaletten bahsettiniz. Bel ağrınızla birlikte idrarı ya da büyük tuvaleti tutmakta yeni bir zorluk başladı mı? | — | T0 · module `back_pain`. **RED**: yes = flag. As in beyin cerrahisi (one clip). Here the item sits behind `back_pain`, so the presupposition holds. |

#### `ortopedi` · details (Ayrıntılar)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `cannot_bear_weight` | Yaralanan bacağınıza basabiliyor ya da kolunuzu kullanabiliyor musunuz? | *kept as today* | — | — | T1 · module `injury`. **Polarity warning:** despite the id, yes means *can* bear weight. Kept as today so that no variant turns it around. |
| `leg_weakness` | Bacaklarınızda güçsüzlük ya da uyuşma var mı? | *kept as today* | Bacaklarınızdan bahsettiniz. Bacaklarınızda güçsüzlük ya da uyuşma var mı? | — | T1 · module `back_pain`. Kept as today. The r4 A8 split is open. |
| `night_pain` | Ağrınız geceleri sizi uykudan uyandırıyor mu? | *kept as today* | — | — | T2. Kept as today. |
| `morning_stiffness` | Sabah kalktığınızda eklemleriniz yarım saatten uzun süre tutuk mu kalıyor? | *kept as today* | — | — | T2. Kept as today. The threshold "yarım saat" is unchanged. |
| `daily_limits` | Günlük işlerden hangilerini yaparken zorlanıyorsunuz? Birden fazlasını seçebilirsiniz. | *kept as today* | — | — | T2. Kept as today. The options are unchanged. |

**`ortopedi`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `bladder_bowel_change` | Together with your back pain, has a new problem started with holding your urine or your bowels? | مع ألم الظهر، هل بدأت صعوبة جديدة في التحكم في البول أو البراز؟ | Вместе с болью в пояснице появились ли новые трудности с удержанием мочи или стула? |

### 2.26 `psikiyatri` (includes `common`, `common_genel`)

#### `psikiyatri` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `harm_to_others` | Son zamanlarda başka birine zarar vermeyi düşündüğünüz oldu mu? | *kept as today* | — | — | T0. **RED**: yes = flag. Kept as today. V2 is "—" for the same reason as `self_harm_thoughts`. |

### 2.28 `tibbi_onkoloji` (includes `common`)

#### `tibbi_onkoloji` · history (Sağlık bilgileriniz)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `recent_chemotherapy` | Son bir ay içinde kemoterapi aldınız mı? | *kept as today* | Kemoterapiden bahsettiniz. Son bir ay içinde kemoterapi aldınız mı? | — | T0. Opens `after_chemo` (RED) on yes or unknown. |

#### `tibbi_onkoloji` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `fever_after_chemo` | Şu anda ateşiniz var mı, ya da titreyerek üşüyor musunuz? | Şu an ateşiniz var mı? Titreyerek üşüyorsanız da evet deyin. | Ateşten bahsettiniz. Şu an ateşiniz var mı? Titreyerek üşüyorsanız da evet deyin. | — | T0 · module `after_chemo`. **RED**: yes = flag. Two questions become one; the OR is spelled out; "şu an" is kept. |

**`tibbi_onkoloji`: V1 translations (`draft: true`, native-speaker review needed)**

| item_id | en | ar | ru |
| --- | --- | --- | --- |
| `fever_after_chemo` | Do you have a fever right now? If you are shivering with cold, please say yes too. | هل لديكم حمّى الآن؟ إذا كنتم ترتجفون من البرد فقولوا نعم أيضًا. | Есть ли у Вас сейчас температура? Если Вас знобит и трясёт, тоже ответьте «да». |

### 2.29 `uroloji` (includes `common`)

#### `uroloji` · warning_signs (Önemli belirtiler)

| item_id | Current tr | V1 first ask | V2 already mentioned | V3 short follow-up | Notes |
| --- | --- | --- | --- | --- | --- |
| `urinary_retention` | İdrar yapmak istediğiniz hâlde şu anda hiç yapamıyor musunuz? | *kept as today* | — | — | T0. **RED**: **yes = cannot pass urine = flag** (a negative question). Kept as today, so the polarity cannot flip. |
| `sudden_testicular_pain` | Testislerinizden birinde aniden başlayan şiddetli bir ağrı var mı? | *kept as today* | — | — | T0 · module `testis`. **RED**: yes = flag. Kept as today; "testis" is the clear, neutral word. |

---

## 3. Transition lines

These replace the repeated `booth2.guide.about` ("X hakkında birkaç şey daha soracağım.") and the single
`transition_questions` phrase ("Şimdi size birkaç kısa soru soracağım."). They hold no slot, so each can be one clip. Turkish only for now:
en/ar/ru drafts follow once the Turkish lines are approved. Until then, the other languages keep today's phrases.

| id | When | Variant A | Variant B |
| --- | --- | --- | --- |
| `tr_story_end` | First question after the story | Teşekkürler, anlattıklarınızı not aldım. Şimdi birkaç kısa soru soracağım. | Anladım, teşekkür ederim. Şimdi size birkaç kısa soru soracağım. |
| `tr_complaint` | Section change to `complaint` (adult) | Şimdi şikâyetinizle ilgili birkaç şey soracağım. | Biraz daha şikâyetinizden konuşalım. |
| `tr_complaint_child` | Section change to `complaint` (`common_cocuk`) | Şimdi çocuğunuzun şikâyetiyle ilgili birkaç şey soracağım. | Biraz daha çocuğunuzun şikâyetinden konuşalım. |
| `tr_pain` | Section change to `pain` | Şimdi biraz ağrınızdan konuşalım. | Ağrınızla ilgili birkaç kısa soru var. |
| `tr_history` | Section change to `history` (adult) | Teşekkürler. Şimdi biraz sağlık geçmişinize bakalım. | Şimdi daha önceki sağlık durumunuzu soracağım. |
| `tr_history_child` | Section change to `history` (`common_cocuk`) | Teşekkürler. Şimdi çocuğunuzun sağlık bilgilerine bakalım. | Şimdi çocuğunuzla ilgili birkaç bilgi soracağım. |
| `tr_medications` | Section change to `medications` (adult) | Şimdi ilaçlarınızı ve alerjilerinizi soracağım. | Biraz da ilaçlarınızdan ve alerjilerinizden konuşalım. |
| `tr_medications_child` | Section change to `medications` (`common_cocuk`) | Şimdi çocuğunuzun ilaçlarını ve alerjilerini soracağım. | Biraz da çocuğunuzun ilaçlarından konuşalım. |
| `tr_warning` | Section change to `warning_signs` | Şimdi herkese sorduğumuz birkaç önemli soru var. Kısaca cevaplamanız yeterli. | Birkaç önemli soru soracağım. Kısa bir cevap yeterli. |
| `tr_details` | Section change to `details` | Neredeyse bitti, birkaç ayrıntı kaldı. | Son olarak birkaç ayrıntı soracağım. |
| `tr_module` | First question of a newly opened module (replaces `guide.about`) | Bununla ilgili birkaç kısa soru daha var. | Bunu biraz daha iyi anlamak istiyorum. |
| `tr_obstetric` | First question of module `obstetric` (sensitive; replaces `tr_module`) | Şimdi hamilelik ve doğumlarla ilgili birkaç kısa soru soracağım. Bilmediğinizde Bilmiyorum diyebilirsiniz. | — |
| `tr_after_sensitive` | After a sensitive item, when the session goes on (not RED) | Cevabınız için teşekkür ederim. | Paylaştığınız için teşekkürler. |

**How the booth picks a line (deterministic):**

1. **At most one lead line before a question.** A question shown as V2 gets no lead line, because V2 already opens with "… bahsettiniz.".
2. **Priority**, first match wins:
   1. first question after the story ends → `tr_story_end`;
   2. first question of module `obstetric` → `tr_obstetric`;
   3. the item's `section` differs from the section of the previous question shown → that section's line (the `_child` line in
      `common_cocuk` sessions);
   4. first question of a module opened by the previous answer → `tr_module`;
   5. the previous item is sensitive (`self_harm_thoughts`, `harm_to_others`, `weight_kg`, `sex`, `living_children`, `abortus`,
      `dc_count`, `ectopic_count`, `pregnancy`) and the session did not go RED → `tr_after_sensitive`;
   6. otherwise, today's acknowledgement rule (`booth2.guide.acks`, every third answer) applies unchanged.
3. **Variant A or B:** the *k*-th time a line id is used in the session, it is variant A when *k* is odd and B when *k* is even. A line with one
   variant always uses A. *k* is counted from the session's own `question_presented` events, so a replay gives the same line. Never random.
4. **Never on a RED.** Once a red rule fires, the RED screen takes over and no transition or acknowledgement is spoken.

---

## 4. Selection rule

The choice between V1, V2 and V3 is a pure function of the session's events and the signed bank. It is **never random and never
model-generated, and it is replay-stable** (P15). It runs on the server where the next question is planned, and the variant id
(`v1`/`v2`/`v3`) and the lead line id are recorded in the `question_presented` event. Patient-web shows and speaks the signed text for that id.

```
choose(item, session):
  if session.language != 'tr':                      return V1          # V2/V3 are Turkish only for now
  if item has a told fact (question.told present):
      return V2 if V2 exists else (today's told lead-in + V1)
  prev = the last question shown (not a clarify, not a repeat)
  if V3 exists and not item.red_flag
     and prev.item_id in V3.after
     and prev was answered (not skipped, not 'Anlamadım')
     and no section transition line is due:       return V3
  return V1
```

- **Told fact present → V2.** "Told" means today's `question.told` (a pending story or reply fact for this item). The V2 replaces
  today's `guide.told` lead-in; it does not add to it.
- **Same topic as the previous question → V3**, if present. "Same topic" is not guessed: it is the explicit `after` list of each V3 in
  section 2, which the signer approves with the text.
- **Otherwise V1.**
- **"Anlamadım"** shows the signed clarify template if there is one, otherwise V1 (so a V3 always expands to the full question).
  **"Tekrar"** repeats exactly the variant that was shown. **"Neden soruyorsunuz?"** is unchanged (`why_tr` or the generic line).
- **Answer reading is unchanged.** `understand()` reads replies per item (its terms and options), never the question text, so a variant
  cannot change how a reply is read or which rule fires. The summary and the signed document use `label_tr`, not the question text.
- **Audit.** The staff and clinician views can show which variant was asked (the event carries it), so a reviewer sees the exact words.

---

## 5. Clip impact

Clips are keyed by the spoken text (`clipbuild`: sha256 of the normalised text, per language), so a text shared by several items or
packs is one clip. Texts that are already signed (a V1 kept as today, or the dahiliye V1 that equals the signed gastroenteroloji text) need
no new clip. Character counts are of the written text; the TTS form expands digits ("20" → "yirmi"), so the billed count is a few
percent higher.

| Language | New texts | Characters (approx.) | Made of |
| --- | --- | --- | --- |
| tr | **158** | 9,984 | 58 V1 + 49 V2 + 26 V3 + 25 transition texts |
| en | 53 | 3,900 | V1 drafts only (`draft: true`) |
| ar | 56 | 3,260 | V1 drafts only (`draft: true`) |
| ru | 51 | 3,515 | V1 drafts only (`draft: true`) |
| **All** | **318** | **20,659** | |

The en, ar and ru counts differ because a few drafts are byte-identical to a translation that is already signed (marked *(already signed)* in section 2), and those need no new clip.

Today's manifest (`content/clips/manifest.json`) holds 292 Turkish clips, one voice. The Turkish batch above is the one to render. en/ar/ru
clips are optional: a missing non-Turkish clip falls back to on-demand TTS (`clipbuild --languages`). The batch is estimated here only;
rendering it needs the owner's separate approval of the spend, as for the revision-8 clips.

---

## 6. How to sign

The steps mirror [content/packs/SIGNOFF.md](../../content/packs/SIGNOFF.md) and the packs README. Never add a signature on someone's behalf.

1. **Decide per row.** For each item row, the clinician (or Vivax Teknoloji on the clinical owner's instruction) marks V1, V2 and V3
   separately: Approve, Change (with the new wording written next to it), or Reject. Every **RED** row and every row whose notes say
   **meaning risk** needs the clinician's own approval. Do the same for each transition line (Vivax Teknoloji may sign these, as they are
   booth phrases rather than questions) and for the selection rule (section 4) as a whole. A row with no mark stays open, and the booth keeps
   today's signed text for it.
2. **Packs.** An engineer adds the approved variants to `content/packs/**`. The proposed shape: today's `text_tr` stays as V1, or is
   replaced by the approved V1, and new optional item fields hold the others, `text_told_tr` (V2) and `text_short_tr` with `short_after: [ids]` (V3).
   The DSL, the compiler (verbatim and TTS normalisation, at most one `?` and no digits in translations) and the content tests must accept
   them first, in the same PR or before it. Bump each changed pack's `version` and list every new `PackRegistry.pack_hash` under
   *Pending re-signoff*.
3. **Selection and transitions.** The rule in section 4 and the lead lines land with their tests: the same events give the same variant, a
   red flag never gets a V3, and a non-Turkish session gets V1. The transition lines go into `content/phrases/ui_phrases_tr.yaml` without
   `review: pending`. `booth2.guide.about` is retired in `tr.ts`, `en.ts`, `ar.ts` and `ru.ts` in the same PR.
4. **Translations.** Each changed pack's `i18n/<lang>/<pack>.yaml` gets the approved V1 texts with `draft: true`, `signoff: null` and the new
   `source_sha256`. A native-speaking clinician reviews each file and sets `draft: false` and `signoff: {by, role, at}`. Until then that
   language is not offered in production. V2, V3 and the transitions are translated in a later round.
5. **Sign-off record.** The signer records `{by, role, at}`. The hashes then move from *Pending re-signoff* to the signed table, and a revision
   row (the next revision number) lists what was built and what was left open, in the same PR.
6. **Clips.** After the signed texts are merged, the owner approves the ElevenLabs batch (section 5) separately. `clipbuild` renders it and
   `content/clips/manifest.json` is updated; superseded clips are pruned only on the owner's word.
7. **Check.** `cd packages/protocols && .venv/bin/pytest tests/test_content_packs.py tests/properties -q`, the API tests and
   `apps/patient-web/tests/unit/signoff.test.ts`. The list of values still waiting for sign-off (ops console) must be empty before production.

