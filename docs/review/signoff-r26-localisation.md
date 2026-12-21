# Sign-off revision 26 (drafts): pain localisation, the body map and the next questions (RB-58, RB-59, RB-60)

Owner request of 2026-12-21 (issues 249, 250, 251), the clarification that localisation covers every body
part that needs a place, in every department, and owner decision 122 (anatomical regions; anatomical terms
for the doctor, plain words for the patient). **Signed** by the clinical owner in the clinician role on 2026-12-21 (owner decision 123), as one list, word for word; switched on (`localisation.enabled`, `localisation.body_map`, `localisation.ddx`). Hashes: localisation `1ac3dbc3…d8cd`, differentials `a45bb66b…9cb4`. Every line, reading word,
region name, question set and differential row is a draft for the owner to approve as one list.

## BLUF

- **Approve or change** 36 spoken lines, the body map's words, 87 region names (each in tr/en/ar/ru),
  the reading words, the record sentences, the question sets and the differential rows below.
- **Viva's voice clips (ElevenLabs quote, not rendered):** 2,373 characters for the 35 Turkish lines
  (9,127 characters with en/ar/ru). One line carries the told place (`{place}`), so it cannot be a cached
  clip: it is spoken live by Vela (87 characters per use, on-prem voice, no ElevenLabs cost).
- **Higgsfield (quote only, nothing spent):** one new mascot plate of Viva looking down at the body picture and
  taking notes (magi_2, one 6 s clip, about 15 credits, as the earlier magi_2 plates in the owner-decisions log); lip-sync of the Turkish clip lines
  (sync_so re-lip, about 18.48 credits a line: 35 lines ≈ 647 credits). Until then
  she keeps her existing listening and note-taking pose and Vela voices the lines (decision 103).
- **To switch on after signing:** set `approved: true`, the `signoff` record (role, date, decision; never a
  name) and `approved_sha256` in `content/overlays/localisation_tr.yaml` (hash:
  `onvizit_protocols.localisation.approved_sha256`) and in `content/overlays/localisation_ddx_tr.yaml`
  (`onvizit_protocols.localisation_ddx.approved_sha256`), `localisation.enabled: true` / `ddx.enabled: true`
  in the files, then the admin settings (Settings › Interview, all off by default): `localisation.enabled`
  (ask the place), `localisation.body_map` (show the body map), `localisation.ddx` (next questions from the place).
  A changed word changes the hash: the code then ignores the file until it is signed again.

How it behaves once signed: the place is asked after the complaint's red-flag questions and the RB-22
prompts (decision 111 order kept) and before the department's other questions; a place the story already
told is put as a check, never asked cold; the answer fills the pack's location item where the department's
pack and examination form have one (`pain_sites`, `abd_location`, `headache_side`, `pain_location`,
`skin_sites`, `ear_side`: told facts checked at the end, then written by the form map wherever the
department's imported form has that field) and is always written as text in Öykü and Yakınma. Red flags
always win; the differential is never shown, stored or logged; no diagnosis and no advice reach the patient.

## 1. Spoken lines (Viva's clips; Vela speaks them until the clips exist)

| id | kind | Türkçe | chars | English | العربية | Русский |
|---|---|---|---|---|---|---|
| Q-head | question | Ağrı başın neresinde? Tek tarafta mı, iki tarafta mı? | 53 | Where in the head is the pain? Is it on one side or on both sides? | أين يقع الألم في الرأس؟ هل هو في جهة واحدة أم في الجهتين؟ | В какой части головы боль? С одной стороны или с обеих? |
| Q-face | question | Ağrı yüzün neresinde? | 21 | Where on the face is the pain? | أين يقع الألم في الوجه؟ | В какой части лица боль? |
| Q-eye | question | Şikâyet hangi gözde? Sağ gözde mi, sol gözde mi, yoksa ikisinde de mi? | 70 | Which eye is it: the right eye, the left eye or both? | في أي عين: اليمنى أم اليسرى أم كلتيهما؟ | Какой глаз: правый, левый или оба? |
| Q-ear | question | Şikâyet hangi kulakta? Sağda mı, solda mı, yoksa ikisinde de mi? | 64 | Which ear is it: the right, the left or both? | في أي أذن: اليمنى أم اليسرى أم كلتيهما؟ | Какое ухо: правое, левое или оба? |
| Q-neck | question | Ağrı boynun neresinde? Önde mi, arkada mı, yoksa bir yanda mı? | 62 | Where in the neck is the pain: at the front, at the back or on one side? | أين يقع الألم في الرقبة: في الأمام أم في الخلف أم في أحد الجانبين؟ | Где в области шеи боль: спереди, сзади или сбоку? |
| Q-chest | question | Ağrı göğsün neresinde? Ortada mı, sağda mı, solda mı? | 53 | Where in the chest is the pain: in the middle, on the right or on the left? | أين يقع الألم في الصدر: في الوسط أم في اليمين أم في اليسار؟ | Где в груди боль: посередине, справа или слева? |
| Q-upper_back | question | Ağrı sırtın neresinde? Ortada mı, sağda mı, solda mı? | 53 | Where in the upper back is the pain: in the middle, on the right or on the left? | أين يقع الألم في أعلى الظهر: في الوسط أم في اليمين أم في اليسار؟ | Где в верхней части спины боль: посередине, справа или слева? |
| Q-lower_back | question | Ağrı belin neresinde? Ortada mı, bir yanda mı, yoksa yana, böğre doğru mu? | 74 | Where in the lower back is the pain: in the middle, on one side, or out towards the flank? | أين يقع الألم في أسفل الظهر: في الوسط أم في أحد الجانبين أم نحو الخاصرة؟ | Где в пояснице боль: посередине, с одной стороны или ближе к боку? |
| Q-abdomen | question | Ağrı karnın neresinde? Birden fazla yer seçebilirsiniz. | 55 | Where in the abdomen is the pain? You can choose more than one place. | أين يقع الألم في البطن؟ يمكنك اختيار أكثر من مكان. | В какой части живота боль? Можно выбрать несколько мест. |
| Q-groin | question | Ağrı kasığın neresinde? Sağda mı, solda mı, ortada mı? | 54 | Where in the groin is the pain: on the right, on the left or in the middle? | أين يقع الألم في منطقة الأربية: في اليمين أم في اليسار أم في الوسط؟ | Где в паху боль: справа, слева или посередине? |
| Q-arm | question | Ağrı kolun neresinde? Omuz, üst kol, dirsek, ön kol, bilek ya da el olabilir. | 77 | Where in the arm is the pain? It may be the shoulder, upper arm, elbow, forearm, wrist or hand. | أين يقع الألم في الذراع؟ قد يكون في الكتف أو العضد أو المرفق أو الساعد أو الرسغ أو اليد. | Где в руке боль? Это может быть плечо, верхняя часть руки, локоть, предплечье, запястье или кисть. |
| Q-hand | question | Ağrı elin neresinde? Bilek, avuç içi, elin üstü, başparmak ya da parmaklar olabilir. | 84 | Where in the hand is the pain? It may be the wrist, palm, back of the hand, thumb or fingers. | أين يقع الألم في اليد؟ قد يكون في الرسغ أو راحة اليد أو ظهر اليد أو الإبهام أو الأصابع. | Где в кисти боль? Это может быть запястье, ладонь, тыльная сторона кисти, большой палец или пальцы. |
| Q-leg | question | Ağrı bacağın neresinde? Kalça, uyluk, diz, baldır, ayak bileği ya da ayak olabilir. | 83 | Where in the leg is the pain? It may be the hip, thigh, knee, calf, ankle or foot. | أين يقع الألم في الساق؟ قد يكون في الورك أو الفخذ أو الركبة أو ربلة الساق أو الكاحل أو القدم. | Где в ноге боль? Это может быть тазобедренный сустав, бедро, колено, голень, лодыжка или стопа. |
| Q-foot | question | Ağrı ayağın neresinde? Ayak bileği, ayağın üstü, taban, topuk ya da parmaklar olabilir. | 87 | Where in the foot is the pain? It may be the ankle, top of the foot, sole, heel or toes. | أين يقع الألم في القدم؟ قد يكون في الكاحل أو ظهر القدم أو باطنها أو الكعب أو الأصابع. | Где в стопе боль? Это может быть лодыжка, тыльная сторона стопы, подошва, пятка или пальцы. |
| Q-skin | question | Deri şikâyeti vücudun neresinde? Birden fazla yer seçebilirsiniz. | 65 | Where on the body is the skin problem? You can choose more than one place. | أين توجد مشكلة الجلد في الجسم؟ يمكنك اختيار أكثر من مكان. | Где на теле проблема с кожей? Можно выбрать несколько мест. |
| Q-body | question | Ağrı vücudun neresinde? Resimde gösterebilir ya da söyleyebilirsiniz. | 69 | Where on the body is the pain? You can show it on the picture or tell me. | أين يقع الألم في الجسم؟ يمكنك أن تشير إليه في الصورة أو أن تخبرني. | Где на теле боль? Можно показать на рисунке или сказать. |
| U-side_question | line | Hangi tarafta? Sağda mı, solda mı, yoksa iki tarafta da mı? | 59 | Which side is it on: the right, the left or both? | في أي جهة: اليمنى أم اليسرى أم الجهتين؟ | С какой стороны: справа, слева или с обеих сторон? |
| U-map_invite | line | Yerini resim üzerinde de gösterebilirsiniz. Birden fazla yere dokunabilirsiniz. | 79 | You can also show the place on the picture. You can touch more than one place. | يمكنك أيضًا أن تشير إلى المكان على الصورة. يمكنك لمس أكثر من مكان. | Место можно показать и на рисунке. Можно коснуться нескольких мест. |
| U-thanks | line | Teşekkürler, yerini not aldım. | 30 | Thank you, I have noted the place. | شكرًا، دوّنتُ المكان. | Спасибо, я записала место. |
| N-lq_photophobia | new question | Baş ağrınız sırasında ışık sizi rahatsız ediyor mu? | 51 | During your headache, does light bother you? | أثناء الصداع، هل يزعجك الضوء؟ | Во время головной боли вас беспокоит свет? |
| C-lq_photophobia | told check | Baş ağrınız sırasında ışığın sizi rahatsız ettiğini söylediniz; doğru mu? | 73 | You said that light bothers you during your headache; is that right? | ذكرت أن الضوء يزعجك أثناء الصداع؛ هل هذا صحيح؟ | Вы сказали, что во время головной боли вас беспокоит свет; верно? |
| N-lq_aura | new question | Baş ağrınızdan önce ya da sırasında gözünüzde zikzak ışıklar ya da geçici bir görme değişikliği oluyor mu? | 106 | Before or during your headache, do you see zigzag lights or have a short-lived change in your vision? | قبل الصداع أو أثناءه، هل ترى أضواء متعرجة أو يحدث تغير مؤقت في الرؤية؟ | Перед головной болью или во время неё бывают ли зигзаги света или кратковременные изменения зрения? |
| C-lq_aura | told check | Baş ağrınızla birlikte gözünüzde ışıklar ya da geçici görme değişikliği olduğunu söylediniz; doğru mu? | 102 | You said that you see lights or have a short change in vision with your headache; is that right? | ذكرت أنك ترى أضواء أو يحدث تغير مؤقت في الرؤية مع الصداع؛ هل هذا صحيح؟ | Вы сказали, что вместе с головной болью видите вспышки или зрение ненадолго меняется; верно? |
| N-lq_nasal | new question | Ağrı sırasında ağrıyan taraftaki burun deliğiniz tıkanıyor mu? | 62 | During the pain, does the nostril on the painful side get blocked? | أثناء الألم، هل تنسد فتحة الأنف في جهة الألم؟ | Во время боли закладывает ли ноздрю на стороне боли? |
| C-lq_nasal | told check | Ağrı sırasında burnunuzun tıkandığını söylediniz; doğru mu? | 59 | You said that your nose gets blocked during the pain; is that right? | ذكرت أن أنفك ينسد أثناء الألم؛ هل هذا صحيح؟ | Вы сказали, что во время боли закладывает нос; верно? |
| N-lq_eyelid | new question | Ağrı sırasında ağrıyan taraftaki göz kapağınız düşüyor ya da şişiyor mu? | 72 | During the pain, does the eyelid on the painful side droop or swell? | أثناء الألم، هل يتدلى جفن العين في جهة الألم أو ينتفخ؟ | Во время боли опускается или отекает ли веко на стороне боли? |
| C-lq_eyelid | told check | Ağrı sırasında göz kapağınızın düştüğünü ya da şiştiğini söylediniz; doğru mu? | 78 | You said that your eyelid droops or swells during the pain; is that right? | ذكرت أن جفنك يتدلى أو ينتفخ أثناء الألم؛ هل هذا صحيح؟ | Вы сказали, что во время боли веко опускается или отекает; верно? |
| N-lq_restless | new question | Ağrı sırasında yerinizde duramayıp dolaşıyor ya da çok huzursuz oluyor musunuz? | 79 | During the pain, are you unable to keep still, pacing about or very restless? | أثناء الألم، هل لا تستطيع البقاء ساكنًا فتتحرك أو تشعر بقلق شديد؟ | Во время боли вы не можете усидеть на месте, ходите или сильно беспокоитесь? |
| C-lq_restless | told check | Ağrı sırasında yerinizde duramadığınızı söylediniz; doğru mu? | 61 | You said that you cannot keep still during the pain; is that right? | ذكرت أنك لا تستطيع البقاء ساكنًا أثناء الألم؛ هل هذا صحيح؟ | Вы сказали, что во время боли не можете усидеть на месте; верно? |
| N-lq_same_time | new question | Ağrılarınız her gün aynı saatlerde, örneğin gece uykudan bir iki saat sonra mı başlıyor? | 88 | Does the pain start at the same times each day, for example one or two hours after you fall asleep? | هل يبدأ الألم في الأوقات نفسها كل يوم، مثلًا بعد ساعة أو ساعتين من النوم؟ | Начинается ли боль каждый день в одно и то же время, например через час-два после засыпания? |
| C-lq_same_time | told check | Ağrılarınızın her gün aynı saatlerde başladığını söylediniz; doğru mu? | 70 | You said that the pain starts at the same times each day; is that right? | ذكرت أن الألم يبدأ في الأوقات نفسها كل يوم؛ هل هذا صحيح؟ | Вы сказали, что боль начинается каждый день в одно и то же время; верно? |
| N-lq_bouts | new question | Ağrılar birkaç hafta ya da ay süren dönemler hâlinde gelip, sonra uzun süre hiç olmuyor mu? | 91 | Does the pain come in spells lasting a few weeks or months, and then stay away for a long time? | هل يأتي الألم في نوبات تستمر بضعة أسابيع أو أشهر ثم يختفي لفترة طويلة؟ | Приходит ли боль периодами по несколько недель или месяцев, а потом долго не возвращается? |
| C-lq_bouts | told check | Ağrıların dönemler hâlinde gelip gittiğini söylediniz; doğru mu? | 64 | You said that the pain comes in spells and then goes away; is that right? | ذكرت أن الألم يأتي في نوبات ثم يختفي؛ هل هذا صحيح؟ | Вы сказали, что боль приходит периодами, а потом проходит; верно? |
| N-lq_alcohol | new question | Alkol aldıktan kısa süre sonra ağrınızın başladığı oluyor mu? | 61 | Has the pain ever started shortly after drinking alcohol? | هل يحدث أن يبدأ الألم بعد وقت قصير من تناول الكحول؟ | Бывает ли, что боль начинается вскоре после употребления алкоголя? |
| C-lq_alcohol | told check | Alkol aldıktan sonra ağrınızın başladığını söylediniz; doğru mu? | 64 | You said that the pain starts after drinking alcohol; is that right? | ذكرت أن الألم يبدأ بعد تناول الكحول؛ هل هذا صحيح؟ | Вы сказали, что боль начинается после алкоголя; верно? |
| U-told_check | line (has {place}) | Anlattığınıza göre yeri: {place}. Doğru mu? Gerekirse resim üzerinde düzeltebilirsiniz. | 87 | From what you told me, the place is: {place}. Is that right? You can correct it on the picture. | حسب ما ذكرته، المكان هو: {place}. هل هذا صحيح؟ يمكنك تصحيحه على الصورة. | Судя по вашему рассказу, место: {place}. Верно? При необходимости поправьте на рисунке. |

Total Turkish clip characters: **2,373** (35 lines); all four languages: 9,127.

## 2. The body map's words

| key | Türkçe | English | العربية | Русский |
|---|---|---|---|---|
| front | Ön | Front | الأمام | Спереди |
| back | Arka | Back | الخلف | Сзади |
| your_right | Sağınız | Your right | يمينك | Справа от вас |
| your_left | Solunuz | Your left | يسارك | Слева от вас |
| view_head | Baş ve yüz | Head and face | الرأس والوجه | Голова и лицо |
| view_abdomen | Karın | Abdomen | البطن | Живот |
| view_arm | Kol | Arm | الذراع | Рука |
| view_leg | Bacak | Leg | الساق | Нога |
| view_hand | El | Hand | اليد | Кисть |
| view_foot | Ayak | Foot | القدم | Стопа |
| whole_figure | Bütün vücut resmi | Whole body picture | صورة الجسم كاملًا | Рисунок всего тела |
| picked | {region} seçildi | {region} chosen | تم اختيار {region} | Выбрано: {region} |
| unpicked | {region} kaldırıldı | {region} removed | تمت إزالة {region} | Убрано: {region} |
| confirm | Tamam, burası | Done, it is here | تم، هنا | Готово, здесь |
| not_sure | Tam yerini bilmiyorum | I am not sure where exactly | لست متأكدًا من المكان بالضبط | Не знаю точно где |
| none_yet | Henüz bir yer seçmediniz. | You have not chosen a place yet. | لم تختر مكانًا بعد. | Вы ещё не выбрали место. |
| side_right | Sağ tarafta | On the right | في الجهة اليمنى | Справа |
| side_left | Sol tarafta | On the left | في الجهة اليسرى | Слева |
| side_both | İki tarafta da | On both sides | في الجهتين | С обеих сторон |
| map_label | Vücut resmi | Body picture | صورة الجسم | Рисунок тела |

## 3. Regions: the doctor's anatomical names and the patient's plain names (owner decision 122)

One region model, two vocabularies: the record for the doctor (JSON, Öykü, Yakınma, the pre-visit card)
uses the anatomical Turkish term; the booth, Viva/Vela and every read-back use the plain name. The abdomen
is drawn in its nine regions (the four quadrants follow: sağ üst = sağ hipokondriyak, sağ alt = sağ iliak,
and so on); the head in its anatomical regions (frontal, temporal, parietal, oksipital, verteks,
periorbital, maksiller, mandibular, nazal, oral, aurikuler); the rest in standard regions with side.

The figure faces the patient: from the front the patient's right is on the viewer's left (labelled
"Sağınız" / "Solunuz"); a right-to-left page never mirrors the figure. Fills apply only where the
department's pack has the item and it is still open.

| code | view | doctor (anatomical, record) | patient (Türkçe) | patient (English) | patient (العربية) | patient (Русский) | fills |
|---|---|---|---|---|---|---|---|
| bas_sakak_sag | head | Sağ temporal bölge | Sağ şakak | Right temple | الصدغ الأيمن | Правый висок | pain: pain_sites=['bas'] |
| bas_sakak_sol | head | Sol temporal bölge | Sol şakak | Left temple | الصدغ الأيسر | Левый висок | pain: pain_sites=['bas'] |
| bas_yan_sag | head | Sağ parietal bölge | Başın sağ yanı | Right side of the head | الجانب الأيمن من الرأس | Правая сторона головы | pain: pain_sites=['bas'] |
| bas_yan_sol | head | Sol parietal bölge | Başın sol yanı | Left side of the head | الجانب الأيسر من الرأس | Левая сторона головы | pain: pain_sites=['bas'] |
| goz_sag | head | Sağ periorbital bölge | Sağ göz ve çevresi | Right eye and around it | العين اليمنى وما حولها | Правый глаз и вокруг него | pain: pain_sites=['bas'] |
| goz_sol | head | Sol periorbital bölge | Sol göz ve çevresi | Left eye and around it | العين اليسرى وما حولها | Левый глаз и вокруг него | pain: pain_sites=['bas'] |
| kulak_sag | head | Sağ kulak (aurikuler bölge) | Sağ kulak | Right ear | الأذن اليمنى | Правое ухо | text only |
| kulak_sol | head | Sol kulak (aurikuler bölge) | Sol kulak | Left ear | الأذن اليسرى | Левое ухо | text only |
| yanak_sag | head | Sağ maksiller bölge (yanak) | Sağ yanak | Right cheek | الخد الأيمن | Правая щека | skin: skin_sites=['yuz'] |
| yanak_sol | head | Sol maksiller bölge (yanak) | Sol yanak | Left cheek | الخد الأيسر | Левая щека | skin: skin_sites=['yuz'] |
| cene_sag | head | Sağ mandibular bölge | Çenenin sağı | Right jaw | الفك الأيمن | Правая сторона челюсти | skin: skin_sites=['yuz'] |
| cene_sol | head | Sol mandibular bölge | Çenenin solu | Left jaw | الفك الأيسر | Левая сторона челюсти | skin: skin_sites=['yuz'] |
| boyun_yan_sag | front | Boyun sağ lateral bölge | Boynun sağ yanı | Right side of the neck | الجانب الأيمن من الرقبة | Правая сторона шеи | pain: pain_sites=['boyun'], pain_location=neck; skin: skin_sites=['boyun'] |
| boyun_yan_sol | front | Boyun sol lateral bölge | Boynun sol yanı | Left side of the neck | الجانب الأيسر من الرقبة | Левая сторона шеи | pain: pain_sites=['boyun'], pain_location=neck; skin: skin_sites=['boyun'] |
| gogus_sag | front | Sağ hemitoraks (göğüs sağ lateral) | Göğsün sağı | Right side of the chest | الجانب الأيمن من الصدر | Правая сторона груди | pain: pain_sites=['gogus']; skin: skin_sites=['govde'] |
| gogus_sol | front | Sol hemitoraks (göğüs sol lateral) | Göğsün solu | Left side of the chest | الجانب الأيسر من الصدر | Левая сторона груди | pain: pain_sites=['gogus']; skin: skin_sites=['govde'] |
| sirt_sag | back | Sağ skapular bölge | Sırtın sağı (kürek kemiği) | Right upper back (shoulder blade) | الجانب الأيمن من أعلى الظهر | Правая сторона верхней части спины | pain: pain_sites=['sirt'], pain_location=back; skin: skin_sites=['govde'] |
| sirt_sol | back | Sol skapular bölge | Sırtın solu (kürek kemiği) | Left upper back (shoulder blade) | الجانب الأيسر من أعلى الظهر | Левая сторона верхней части спины | pain: pain_sites=['sirt'], pain_location=back; skin: skin_sites=['govde'] |
| bel_sag | back | Lomber bölge, sağ paravertebral | Belin sağı | Right lower back | الجانب الأيمن من أسفل الظهر | Правая сторона поясницы | pain: pain_sites=['bel'], pain_location=back; skin: skin_sites=['govde'] |
| bel_sol | back | Lomber bölge, sol paravertebral | Belin solu | Left lower back | الجانب الأيسر من أسفل الظهر | Левая сторона поясницы | pain: pain_sites=['bel'], pain_location=back; skin: skin_sites=['govde'] |
| yan_sag | back | Sağ flank bölgesi | Sağ yan (böğür) | Right flank | الخاصرة اليمنى | Правый бок | pain: pain_sites=['sag_yan'], abd_location=['yan_bel']; skin: skin_sites=['govde'] |
| yan_sol | back | Sol flank bölgesi | Sol yan (böğür) | Left flank | الخاصرة اليسرى | Левый бок | pain: pain_sites=['sol_yan'], abd_location=['yan_bel']; skin: skin_sites=['govde'] |
| karin_ust_sag | abdomen | Sağ hipokondriyak bölge (sağ üst kadran) | Sağ üst karın (kaburgaların altı) | Right upper abdomen | أعلى البطن من اليمين | Правая верхняя часть живота | pain: pain_sites=['karin'], abd_location=['sag_ust']; skin: skin_sites=['govde'] |
| karin_ust_sol | abdomen | Sol hipokondriyak bölge (sol üst kadran) | Sol üst karın (kaburgaların altı) | Left upper abdomen | أعلى البطن من اليسار | Левая верхняя часть живота | pain: pain_sites=['karin'], abd_location=['sol_ust']; skin: skin_sites=['govde'] |
| karin_yan_sag | abdomen | Sağ lomber bölge (karın) | Karnın sağ yanı | Right side of the abdomen | الجانب الأيمن من البطن | Правая боковая часть живота | pain: pain_sites=['karin'], abd_location=['yan_bel']; skin: skin_sites=['govde'] |
| karin_yan_sol | abdomen | Sol lomber bölge (karın) | Karnın sol yanı | Left side of the abdomen | الجانب الأيسر من البطن | Левая боковая часть живота | pain: pain_sites=['karin'], abd_location=['yan_bel']; skin: skin_sites=['govde'] |
| karin_alt_sag | abdomen | Sağ iliak bölge (sağ alt kadran) | Sağ alt karın | Right lower abdomen | أسفل البطن من اليمين | Правая нижняя часть живота | pain: pain_sites=['karin'], abd_location=['sag_alt']; skin: skin_sites=['govde'] |
| karin_alt_sol | abdomen | Sol iliak bölge (sol alt kadran) | Sol alt karın | Left lower abdomen | أسفل البطن من اليسار | Левая нижняя часть живота | pain: pain_sites=['karin'], abd_location=['sol_alt']; skin: skin_sites=['govde'] |
| kasik_sag | abdomen | Sağ inguinal bölge | Sağ kasık | Right groin | الأربية اليمنى | Правый пах | pain: pain_sites=['kasik_sag']; skin: skin_sites=['govde'] |
| kasik_sol | abdomen | Sol inguinal bölge | Sol kasık | Left groin | الأربية اليسرى | Левый пах | pain: pain_sites=['kasik_sol']; skin: skin_sites=['govde'] |
| omuz_sag | arm | Sağ omuz | Sağ omuz | Right shoulder | الكتف الأيمن | Правое плечо | pain: pain_sites=['sag_omuz'], pain_location=shoulder; skin: skin_sites=['sag_kol'] |
| omuz_sol | arm | Sol omuz | Sol omuz | Left shoulder | الكتف الأيسر | Левое плечо | pain: pain_sites=['sol_omuz'], pain_location=shoulder; skin: skin_sites=['sol_kol'] |
| kol_ust_sag | arm | Sağ brakiyal bölge (üst kol) | Sağ üst kol | Right upper arm | العضد الأيمن | Правая верхняя часть руки | pain: pain_sites=['sag_kol']; skin: skin_sites=['sag_kol'] |
| kol_ust_sol | arm | Sol brakiyal bölge (üst kol) | Sol üst kol | Left upper arm | العضد الأيسر | Левая верхняя часть руки | pain: pain_sites=['sol_kol']; skin: skin_sites=['sol_kol'] |
| dirsek_sag | arm | Sağ dirsek (kubital bölge) | Sağ dirsek | Right elbow | المرفق الأيمن | Правый локоть | pain: pain_sites=['sag_kol'], pain_location=other; skin: skin_sites=['sag_kol'] |
| dirsek_sol | arm | Sol dirsek (kubital bölge) | Sol dirsek | Left elbow | المرفق الأيسر | Левый локоть | pain: pain_sites=['sol_kol'], pain_location=other; skin: skin_sites=['sol_kol'] |
| onkol_sag | arm | Sağ antebrakiyal bölge (ön kol) | Sağ ön kol | Right forearm | الساعد الأيمن | Правое предплечье | pain: pain_sites=['sag_kol']; skin: skin_sites=['sag_kol'] |
| onkol_sol | arm | Sol antebrakiyal bölge (ön kol) | Sol ön kol | Left forearm | الساعد الأيسر | Левое предплечье | pain: pain_sites=['sol_kol']; skin: skin_sites=['sol_kol'] |
| el_bilegi_sag | arm | Sağ el bileği (karpal bölge) | Sağ el bileği | Right wrist | الرسغ الأيمن | Правое запястье | pain: pain_sites=['sag_el'], pain_location=hand_wrist; skin: skin_sites=['sag_el'] |
| el_bilegi_sol | arm | Sol el bileği (karpal bölge) | Sol el bileği | Left wrist | الرسغ الأيسر | Левое запястье | pain: pain_sites=['sol_el'], pain_location=hand_wrist; skin: skin_sites=['sol_el'] |
| el_sag | arm | Sağ el | Sağ el | Right hand | اليد اليمنى | Правая кисть | pain: pain_sites=['sag_el'], pain_location=hand_wrist; skin: skin_sites=['sag_el'] |
| el_sol | arm | Sol el | Sol el | Left hand | اليد اليسرى | Левая кисть | pain: pain_sites=['sol_el'], pain_location=hand_wrist; skin: skin_sites=['sol_el'] |
| el_avuc_sag | hand | Sağ el palmar yüzü | Sağ avuç içi | Right palm | راحة اليد اليمنى | Правая ладонь | pain: pain_sites=['sag_el'], pain_location=hand_wrist; skin: skin_sites=['sag_el'] |
| el_avuc_sol | hand | Sol el palmar yüzü | Sol avuç içi | Left palm | راحة اليد اليسرى | Левая ладонь | pain: pain_sites=['sol_el'], pain_location=hand_wrist; skin: skin_sites=['sol_el'] |
| el_ustu_sag | hand | Sağ el dorsumu | Sağ elin üstü | Right back of the hand | ظهر اليد اليمنى | Тыльная сторона правой кисти | pain: pain_sites=['sag_el'], pain_location=hand_wrist; skin: skin_sites=['sag_el'] |
| el_ustu_sol | hand | Sol el dorsumu | Sol elin üstü | Left back of the hand | ظهر اليد اليسرى | Тыльная сторона левой кисти | pain: pain_sites=['sol_el'], pain_location=hand_wrist; skin: skin_sites=['sol_el'] |
| basparmak_sag | hand | Sağ el 1. parmak | Sağ başparmak | Right thumb | إبهام اليد اليمنى | Большой палец правой руки | pain: pain_sites=['sag_el'], pain_location=hand_wrist; skin: skin_sites=['sag_el'] |
| basparmak_sol | hand | Sol el 1. parmak | Sol başparmak | Left thumb | إبهام اليد اليسرى | Большой палец левой руки | pain: pain_sites=['sol_el'], pain_location=hand_wrist; skin: skin_sites=['sol_el'] |
| parmaklar_sag | hand | Sağ el parmakları | Sağ elin parmakları | Right fingers | أصابع اليد اليمنى | Пальцы правой руки | pain: pain_sites=['sag_el'], pain_location=hand_wrist; skin: skin_sites=['sag_el'] |
| parmaklar_sol | hand | Sol el parmakları | Sol elin parmakları | Left fingers | أصابع اليد اليسرى | Пальцы левой руки | pain: pain_sites=['sol_el'], pain_location=hand_wrist; skin: skin_sites=['sol_el'] |
| kalca_sag | leg | Sağ kalça (koksofemoral bölge) | Sağ kalça | Right hip | الورك الأيمن | Правый тазобедренный сустав | pain: pain_sites=['sag_kalca'], pain_location=hip; skin: skin_sites=['sag_bacak'] |
| kalca_sol | leg | Sol kalça (koksofemoral bölge) | Sol kalça | Left hip | الورك الأيسر | Левый тазобедренный сустав | pain: pain_sites=['sol_kalca'], pain_location=hip; skin: skin_sites=['sol_bacak'] |
| uyluk_sag | leg | Sağ uyluk (femoral bölge) | Sağ uyluk | Right thigh | الفخذ الأيمن | Правое бедро | pain: pain_sites=['sag_bacak']; skin: skin_sites=['sag_bacak'] |
| uyluk_sol | leg | Sol uyluk (femoral bölge) | Sol uyluk | Left thigh | الفخذ الأيسر | Левое бедро | pain: pain_sites=['sol_bacak']; skin: skin_sites=['sol_bacak'] |
| diz_sag | leg | Sağ diz | Sağ diz | Right knee | الركبة اليمنى | Правое колено | pain: pain_sites=['sag_diz'], pain_location=knee; skin: skin_sites=['sag_bacak'] |
| diz_sol | leg | Sol diz | Sol diz | Left knee | الركبة اليسرى | Левое колено | pain: pain_sites=['sol_diz'], pain_location=knee; skin: skin_sites=['sol_bacak'] |
| baldir_sag | leg | Sağ kruris (bacak alt kısmı) | Sağ baldır ve kaval kemiği | Right lower leg (calf and shin) | أسفل الساق اليمنى | Правая голень | pain: pain_sites=['sag_bacak']; skin: skin_sites=['sag_bacak'] |
| baldir_sol | leg | Sol kruris (bacak alt kısmı) | Sol baldır ve kaval kemiği | Left lower leg (calf and shin) | أسفل الساق اليسرى | Левая голень | pain: pain_sites=['sol_bacak']; skin: skin_sites=['sol_bacak'] |
| ayak_bilegi_sag | leg | Sağ ayak bileği | Sağ ayak bileği | Right ankle | الكاحل الأيمن | Правая лодыжка | pain: pain_sites=['sag_ayak'], pain_location=foot_ankle; skin: skin_sites=['sag_ayak'] |
| ayak_bilegi_sol | leg | Sol ayak bileği | Sol ayak bileği | Left ankle | الكاحل الأيسر | Левая лодыжка | pain: pain_sites=['sol_ayak'], pain_location=foot_ankle; skin: skin_sites=['sol_ayak'] |
| ayak_sag | leg | Sağ ayak | Sağ ayak | Right foot | القدم اليمنى | Правая стопа | pain: pain_sites=['sag_ayak'], pain_location=foot_ankle; skin: skin_sites=['sag_ayak'] |
| ayak_sol | leg | Sol ayak | Sol ayak | Left foot | القدم اليسرى | Левая стопа | pain: pain_sites=['sol_ayak'], pain_location=foot_ankle; skin: skin_sites=['sol_ayak'] |
| ayak_ustu_sag | foot | Sağ ayak dorsumu | Sağ ayağın üstü | Right top of the foot | ظهر القدم اليمنى | Тыльная сторона правой стопы | pain: pain_sites=['sag_ayak'], pain_location=foot_ankle; skin: skin_sites=['sag_ayak'] |
| ayak_ustu_sol | foot | Sol ayak dorsumu | Sol ayağın üstü | Left top of the foot | ظهر القدم اليسرى | Тыльная сторона левой стопы | pain: pain_sites=['sol_ayak'], pain_location=foot_ankle; skin: skin_sites=['sol_ayak'] |
| ayak_parmak_sag | foot | Sağ ayak parmakları | Sağ ayak parmakları | Right toes | أصابع القدم اليمنى | Пальцы правой стопы | pain: pain_sites=['sag_ayak'], pain_location=foot_ankle; skin: skin_sites=['sag_ayak'] |
| ayak_parmak_sol | foot | Sol ayak parmakları | Sol ayak parmakları | Left toes | أصابع القدم اليسرى | Пальцы левой стопы | pain: pain_sites=['sol_ayak'], pain_location=foot_ankle; skin: skin_sites=['sol_ayak'] |
| taban_sag | foot | Sağ ayak plantar yüzü | Sağ ayak tabanı | Right sole | باطن القدم اليمنى | Подошва правой стопы | pain: pain_sites=['sag_ayak'], pain_location=foot_ankle; skin: skin_sites=['sag_ayak'] |
| taban_sol | foot | Sol ayak plantar yüzü | Sol ayak tabanı | Left sole | باطن القدم اليسرى | Подошва левой стопы | pain: pain_sites=['sol_ayak'], pain_location=foot_ankle; skin: skin_sites=['sol_ayak'] |
| topuk_sag | foot | Sağ topuk (kalkaneal bölge) | Sağ topuk | Right heel | كعب القدم اليمنى | Правая пятка | pain: pain_sites=['sag_ayak'], pain_location=foot_ankle; skin: skin_sites=['sag_ayak'] |
| topuk_sol | foot | Sol topuk (kalkaneal bölge) | Sol topuk | Left heel | كعب القدم اليسرى | Левая пятка | pain: pain_sites=['sol_ayak'], pain_location=foot_ankle; skin: skin_sites=['sol_ayak'] |
| bas_alin | head | Frontal bölge | Alın | Forehead | الجبهة | Лоб | pain: pain_sites=['bas']; skin: skin_sites=['yuz'] |
| bas_tepe | head | Verteks | Başın tepesi | Top of the head | أعلى الرأس | Макушка | pain: pain_sites=['bas']; skin: skin_sites=['sacli_deri'] |
| bas_ense | head | Oksipital bölge | Başın arkası | Back of the head | مؤخرة الرأس | Затылок | pain: pain_sites=['bas']; skin: skin_sites=['sacli_deri'] |
| bas_tum | head | Holokraniyal (tüm baş) | Bütün baş | The whole head | الرأس كله | Вся голова | pain: pain_sites=['bas']; skin: skin_sites=['sacli_deri'] |
| burun | head | Nazal bölge | Burun | Nose | الأنف | Нос | skin: skin_sites=['yuz'] |
| agiz | head | Oral bölge (ağız ve dişler) | Ağız ve dişler | Mouth and teeth | الفم والأسنان | Рот и зубы | skin: skin_sites=['yuz'] |
| boyun_on | front | Anterior servikal bölge | Boynun önü | Front of the neck | مقدمة الرقبة | Передняя часть шеи | pain: pain_sites=['boyun'], pain_location=neck; skin: skin_sites=['boyun'] |
| boyun_arka | back | Posterior servikal bölge (ense) | Boynun arkası (ense) | Back of the neck | مؤخرة الرقبة | Задняя часть шеи | pain: pain_sites=['boyun'], pain_location=neck; skin: skin_sites=['boyun'] |
| gogus_orta | front | Retrosternal bölge | Göğsün ortası | Centre of the chest | وسط الصدر | Центр груди | pain: pain_sites=['gogus']; skin: skin_sites=['govde'] |
| sirt_orta | back | İnterskapular bölge | Sırtın ortası | Middle of the upper back | وسط أعلى الظهر | Середина верхней части спины | pain: pain_sites=['sirt'], pain_location=back; skin: skin_sites=['govde'] |
| bel_orta | back | Lomber bölge, orta hat | Belin ortası | Middle of the lower back | وسط أسفل الظهر | Середина поясницы | pain: pain_sites=['bel'], pain_location=back; skin: skin_sites=['govde'] |
| karin_mide_ustu | abdomen | Epigastrik bölge | Mide çukuru (göbeğin üstü) | Upper middle abdomen (pit of the stomach) | أعلى وسط البطن (فم المعدة) | Верхняя средняя часть живота (под ложечкой) | pain: pain_sites=['karin'], abd_location=['mide_ustu']; skin: skin_sites=['govde'] |
| karin_gobek | abdomen | Umbilikal bölge | Göbeğin çevresi | Around the belly button | حول السرة | Вокруг пупка | pain: pain_sites=['karin'], abd_location=['gobek_cevresi']; skin: skin_sites=['govde'] |
| karin_kasik_ortasi | abdomen | Hipogastrik (suprapubik) bölge | Göbeğin altı, kasığın ortası | Lower middle abdomen (above the pubic bone) | أسفل وسط البطن (فوق العانة) | Нижняя средняя часть живота (над лобком) | pain: pain_sites=['alt_karin'], abd_location=['kasik_ortasi']; skin: skin_sites=['govde'] |
| karin_tum | abdomen | Karın, yaygın | Bütün karın | The whole abdomen | البطن كله | Весь живот | pain: pain_sites=['karin'], abd_location=['tum_karin']; skin: skin_sites=['govde'] |
| cinsel_bolge | front | Genital bölge | Cinsel bölge | Genital area | المنطقة التناسلية | Область половых органов | skin: skin_sites=['cinsel_bolge'] |
| tum_vucut | front | Tüm vücut, yaygın | Bütün vücut | The whole body | الجسم كله | Всё тело | pain: pain_sites=['tum_vucut']; skin: skin_sites=['tum_vucut'] |

## 4. Areas: when the place is asked, and the reading words

Reading words are folded (no Turkish letters, lower case) and each must start a word of the answer; a
word of three letters or fewer counts only with a Turkish ending ("el" is "elim", never "elbette");
a final k also reads softened ("şakak" → "şakağım"). New words only: no signed lexicon was changed.

| area | kind | asked when | story words (with a symptom word) | zones: reading words | not asked when known |
|---|---|---|---|---|---|
| head | pain | headache_present = yes; pain_sites contains bas | bas, kafa, sakak, alin, aln | sakak: sakak; goz: goz; yan: yan; alin: alin, aln, on taraf; tepe: tepe; ense: ense, arka; tum: butun, her yer, tamami, heps | - |
| face | pain | story words only | yuz, yanak, cene, disim, disler | yanak: yanak, elmacik; cene: cene; goz: goz; kulak: kulak; burun: burun, burn; agiz: agiz, agz, disim, disler | - |
| eye | eye | department goz_hastaliklari | goz | goz: goz | - |
| ear | ear | ear_pain = yes | kulak | kulak: kulak | ear_side |
| neck | pain | pain_sites contains boyun | boyun, boyn, ense | yan: yan; on: on, girtlak; arka: arka, ense | - |
| chest | pain | chest_pain_present = yes; pain_sites contains gogus | gogus, gogs | yan: yan; orta: orta, iman tahta, gogus kemig | - |
| upper_back | pain | pain_sites contains sirt | sirt, kurek | yan: yan, kurek; orta: orta | - |
| lower_back | pain | pain_sites contains bel | bel | yan: yan; bogur: bogur, bogr, bobrek; orta: orta | - |
| abdomen | pain | abdominal_pain = yes; pain_sites contains karin; pain_sites contains alt_karin | karin, karn, mide, gobek | ust: ust, yukari, kaburga alt, kaburga; alt: alt, asagi; yan: yan; mide: mide cukur, mide agz, mide; gobek: gobeg etraf, gobeg cevre, gobek, gobeg; kasik: kasik, kasig; tum: butun, her yer, tamami, heps | abd_location |
| groin | pain | story words only | kasik, kasig | kasik: kasik, yan | - |
| arm | pain | pain_sites contains sag_kol; pain_sites contains sol_kol | kol, dirseg, dirsek, omuz, omz | omuz: omuz, omz; kol_ust: ust kol, pazu; dirsek: dirsek, dirseg; onkol: on kol, onkol; bilek: bilek, bileg; el: el, parmak | - |
| hand | pain | pain_sites contains sag_el; pain_sites contains sol_el | el, parmak, bilek, bileg, avuc | bilek: bilek, bileg; avuc: avuc; ust: el ust, elin ust; basparmak: basparmak, bas parmak; parmak: parmak | - |
| leg | pain | pain_sites contains sag_bacak; pain_sites contains sol_bacak | bacak, bacag, uyluk, baldir, diz, kalca | kalca: kalca; uyluk: uyluk, but; diz: diz; baldir: baldir, kaval, incik; bilek: ayak bileg, ayak bilek, bilek, bileg; ayak: ayak, ayag | - |
| foot | pain | pain_sites contains sag_ayak; pain_sites contains sol_ayak | ayak, ayag, topuk, topug, taban | bilek: bilek, bileg; ust: ayag ust, ayak ust, ust; taban: taban; topuk: topuk, topug; parmak: parmak | - |
| skin | skin | department dermatoloji | - | - | skin_sites |
| body | pain | pain_present = yes (unless pain_sites known) | - | - | - |

- Side words: sag: sag; sol: sol; both: iki taraf, iki yan, her iki, ikisi, iki goz, iki kulak; one: tek taraf, bir taraf, yarim; not_sure: bilmiyorum, emin degil, tam bilmiyorum, her yer degisiyor.
- Symptom words a story clause needs before it marks an area: pain: agri, agriy, sizl, sanci, aci, zonk, bat, kramp; skin: kasin, dokun, kizar, leke, sivilce, yara, kabarc; eye: any; ear: any.
- RB-60 story words (a clause with them and no denial counts as told): lq_photophobia: isik, isig; lq_aura: zikzak, isik cak, parlak isik; lq_nasal: burn tika, burun tika; lq_eyelid: goz kapag, gozkapag; lq_restless: yerimde duram, huzursuz; lq_same_time: ayni saat, her gece ayni; lq_bouts: donem donem, mevsim; lq_alcohol: alkol, icki.

## 5. Record sentences (Öykü and Yakınma, Turkish only)

| key | Türkçe |
|---|---|
| pain | Ağrı lokalizasyonu: {place}. |
| skin | Deri lezyonu lokalizasyonu: {place}. |
| eye | Etkilenen göz: {place}. |
| ear | Etkilenen kulak: {place}. |
| unilateral | tek taraflı |
| bilateral | bilateral |
| side_unknown | tek taraflı, taraf belirtilmedi |
| not_sure | hasta yeri tam gösteremedi |
| lq_photophobia yes | Ağrı sırasında ışıktan rahatsız oluyor. |
| lq_photophobia no | Ağrı sırasında ışıktan rahatsız olmuyor. |
| lq_aura yes | Ağrıdan önce ya da sırasında zikzak ışıklar ya da geçici görme değişikliği oluyor. |
| lq_aura no | Ağrıyla birlikte zikzak ışık ya da geçici görme değişikliği olmuyor. |
| lq_nasal yes | Ağrı sırasında aynı taraf burun tıkanıyor. |
| lq_nasal no | Ağrı sırasında burun tıkanıklığı olmuyor. |
| lq_eyelid yes | Ağrı sırasında aynı taraf göz kapağı düşüyor ya da şişiyor. |
| lq_eyelid no | Ağrı sırasında göz kapağında düşme ya da şişme olmuyor. |
| lq_restless yes | Ağrı sırasında yerinde duramıyor, huzursuz oluyor. |
| lq_restless no | Ağrı sırasında huzursuzluk olmuyor. |
| lq_same_time yes | Ağrılar her gün aynı saatlerde başlıyor. |
| lq_same_time no | Ağrıların belirli bir saati yok. |
| lq_bouts yes | Ağrılar haftalar ya da aylar süren dönemler hâlinde geliyor, arada uzun süre olmuyor. |
| lq_bouts no | Ağrılar dönemler hâlinde gelmiyor. |
| lq_alcohol yes | Alkol aldıktan kısa süre sonra ağrı başlayabiliyor. |
| lq_alcohol no | Ağrının alkolle ilişkisi yok. |

Example: Öykü "Şikâyet ve seyir: … Ağrı lokalizasyonu: sağ temporal bölge, tek taraflı."; Yakınma "Başım ağrıyor (sağ temporal bölge, tek taraflı)". The patient heard and saw only "Sağ şakak".

## 6. Next-question sets (RB-60)

At most 4 new questions per session; a signed item only when the engine has it eligible;
an `answered_by` signed answer means the new question is never asked.

| path | what it is for | applies when | asks, in this order | scored by |
|---|---|---|---|---|
| head_one_side | one-sided headache: migraine vs cluster headache vs other causes | {eq: one, item: loc_head_side} | ha_nausea, lq_photophobia, ha_sound, aura_present, lq_aura, ha_duration, ha_eye_autonomic, lq_restless, lq_nasal, lq_eyelid, lq_same_time, lq_bouts, lq_alcohol, ha_activity_worse, ha_wakes_from_sleep | own rows |
| head_both_sides | headache on both sides: tension-type vs migraine vs other causes | {eq: both, item: loc_head_side} | ha_pressing_band, ha_activity_worse, ha_nausea, lq_photophobia, ha_sound, ha_duration | own rows |
| head_temple | headache at the temple: giant cell arteritis questions (asked only where the signed pack asks them, over 50) | {contains: bas_sakak, item: loc_head_zone} | ha_jaw_claudication, ha_scalp_tenderness, ha_visual | own rows · can't-miss first |
| abd_right_upper | right upper abdomen: biliary and liver questions first | {contains: karin_ust_sag, item: loc_abdomen_region} | abd_after_fatty_meal, abd_radiation, abd_jaundice, abd_dark_urine, abd_vomiting, abd_food_relief | signed set abdominal_pain |
| abd_epigastric | pit of the stomach: ulcer, reflux and pancreas questions first | {contains: karin_mide_ustu, item: loc_abdomen_region} | abd_food_relief, abd_after_fatty_meal, abd_radiation, abd_vomiting | signed set abdominal_pain |
| abd_right_lower | right lower abdomen: appendicitis questions first (and the gynaecology ones where the signed pack asks them) | {contains: karin_alt_sag, item: loc_abdomen_region} | abd_migration, abd_anorexia, abd_vomiting, abd_period_late, abd_vaginal_bleeding | signed set abdominal_pain |
| abd_left_lower | left lower abdomen: bowel questions first (and the gynaecology ones where the signed pack asks them) | {contains: karin_alt_sol, item: loc_abdomen_region} | abd_diarrhoea, abd_vomiting, abd_period_late, abd_vaginal_bleeding | signed set abdominal_pain |
| abd_umbilical | around the belly button: early appendicitis and obstruction questions first | {contains: karin_gobek, item: loc_abdomen_region} | abd_migration, abd_no_stool_gas, abd_distension, abd_vomiting, abd_diarrhoea | signed set abdominal_pain |
| abd_lower_middle | lower middle abdomen: urinary and gynaecology questions first | {contains: karin_kasik_ortasi, item: loc_abdomen_region} | abd_red_urine, abd_period_late, abd_vaginal_bleeding | signed set abdominal_pain |
| abd_flank_right | side of the abdomen: kidney stone questions first | {contains: karin_yan_sag, item: loc_abdomen_region} | abd_red_urine, abd_radiation, abd_vomiting | signed set abdominal_pain |
| abd_flank_left | side of the abdomen: kidney stone questions first | {contains: karin_yan_sol, item: loc_abdomen_region} | abd_red_urine, abd_radiation, abd_vomiting | signed set abdominal_pain |
| back_flank_right | flank: kidney stone questions first | {contains: yan_sag, item: loc_lower_back_region} | abd_red_urine, abd_radiation, abd_vomiting | signed set abdominal_pain |
| back_flank_left | flank: kidney stone questions first | {contains: yan_sol, item: loc_lower_back_region} | abd_red_urine, abd_radiation, abd_vomiting | signed set abdominal_pain |
| chest_side | one side of the chest: chest-wall and pleura questions first | {any: [{contains: gogus_sag, item: loc_chest_region}, {contains: gogus_sol, item: loc_chest_region}]} | cp_palpation, cp_movement, cp_pleuritic, cp_fever_cough | signed set chest_pain |
| chest_centre | centre of the chest: reflux and pericardium questions after the signed red flags | {contains: gogus_orta, item: loc_chest_region} | cp_reflux, cp_meal_related, cp_pleuritic, cp_positional | signed set chest_pain |

## 7. Differential rows (draft weights, basis expert; never shown to anyone)

**head_one_side** — differentials: migraine (migraine, prior -0.9); cluster (cluster headache / trigeminal autonomic cephalalgia, prior -4.0); tension_type (tension-type headache, prior -0.7); secondary (other or secondary causes (for the doctor), prior -4.0, can’t miss)

| row | when | weights (ln LR) | source |
|---|---|---|---|
| lf_one_side | {eq: one, item: loc_head_side} | migraine +0.5, cluster +1.5, tension_type -1.0 | ICHD-3 1.1 C1 (unilateral), 3.1 B (strictly unilateral), 2.1 C1 (bilateral) |
| lf_eye_area | {contains: goz, item: loc_head_zone} | cluster +1.5, migraine +0.2 | ICHD-3 3.1 B (orbital, supraorbital and/or temporal) |
| lf_temple | {contains: bas_sakak, item: loc_head_zone} | cluster +0.5, migraine +0.3, secondary +0.3 | ICHD-3 3.1 B (temporal); JAMA2002-GCA (temporal headache) |
| lf_nausea | {eq: 'yes', item: ha_nausea} | migraine +1.0, tension_type -0.7 | ICHD-3 1.1 D1; JAMA2006-HA (POUND: nausea) |
| lf_photophobia | {eq: 'yes', item: lq_photophobia} | migraine +1.0, tension_type -0.3 | ICHD-3 1.1 D2 |
| lf_photophobia_told | {contains: light, item: headache_features} | migraine +1.0, tension_type -0.3 | ICHD-3 1.1 D2 |
| lf_phonophobia | {eq: 'yes', item: ha_sound} | migraine +0.7, tension_type -0.3 | ICHD-3 1.1 D2 |
| lf_aura | {eq: 'yes', item: aura_present} | migraine +1.2 | ICHD-3 1.2 migraine with aura |
| lf_aura_new | {eq: 'yes', item: lq_aura} | migraine +1.2 | ICHD-3 1.2 migraine with aura |
| lf_short | {eq: dakikalar, item: ha_duration} | cluster +1.5, migraine -1.0 | ICHD-3 3.1 C (15-180 min); 1.1 B (4-72 h); same weights as the signed headache set |
| lf_hours | {eq: saatler_gunler, item: ha_duration} | migraine +1.0, cluster -1.5 | ICHD-3 1.1 B; same weights as the signed headache set |
| lf_autonomic | {eq: 'yes', item: ha_eye_autonomic} | cluster +2.0, migraine -0.3 | ICHD-3 3.1 C1 (lacrimation, conjunctival injection, rhinorrhoea) |
| lf_nasal | {eq: 'yes', item: lq_nasal} | cluster +1.2 | ICHD-3 3.1 C1 (nasal congestion) |
| lf_eyelid | {eq: 'yes', item: lq_eyelid} | cluster +1.2 | ICHD-3 3.1 C1 (eyelid oedema, ptosis) |
| lf_restless | {eq: 'yes', item: lq_restless} | cluster +1.5, migraine -0.7 | ICHD-3 3.1 C2 (restlessness or agitation) |
| lf_same_time | {eq: 'yes', item: lq_same_time} | cluster +1.2 | ICHD-3 3.1 comment (circadian regularity) |
| lf_bouts | {eq: 'yes', item: lq_bouts} | cluster +1.2 | ICHD-3 3.1.1 episodic cluster headache (bouts) |
| lf_alcohol | {eq: 'yes', item: lq_alcohol} | cluster +1.0, migraine +0.3 | ICHD-3 3.1 comment (alcohol during bouts); 1.1 triggers |
| lf_activity | {eq: 'yes', item: ha_activity_worse} | migraine +0.7, tension_type -0.7 | ICHD-3 1.1 C4, 2.1 C4 |
| lf_wakes | {eq: 'yes', item: ha_wakes_from_sleep} | cluster +0.8, secondary +0.4 | ICHD-3 3.1 (nocturnal attacks); SNNOOP10 |

Sources: International Headache Society. The International Classification of Headache Disorders, 3rd edition (ICHD-3). Cephalalgia 2018;38:1-211; [JAMA2006-HA] Does this patient with headache have a migraine or need neuroimaging? JAMA 2006;296:1274-83; NICE CG150. Headaches in over 12s: diagnosis and management (2012, last updated 2021)

**head_both_sides** — differentials: tension_type (tension-type headache, prior -0.7); migraine (migraine, prior -0.9); medication_overuse (medication-overuse headache, prior -2.5); secondary (other or secondary causes (for the doctor), prior -4.0, can’t miss)

| row | when | weights (ln LR) | source |
|---|---|---|---|
| lf_both_sides | {eq: both, item: loc_head_side} | tension_type +0.7, migraine -0.3 | ICHD-3 2.1 C1, 1.1 C1 |
| lf_band | {eq: 'yes', item: ha_pressing_band} | tension_type +1.0, migraine -0.5 | ICHD-3 2.1 C2 (pressing or tightening) |
| lf_activity | {eq: 'yes', item: ha_activity_worse} | migraine +0.7, tension_type -0.7 | ICHD-3 1.1 C4, 2.1 C4 |
| lf_nausea | {eq: 'yes', item: ha_nausea} | migraine +1.0, tension_type -0.7 | ICHD-3 1.1 D1, 2.1 D1 |
| lf_photophobia | {eq: 'yes', item: lq_photophobia} | migraine +1.0, tension_type -0.3 | ICHD-3 1.1 D2 |
| lf_phonophobia | {eq: 'yes', item: ha_sound} | migraine +0.7, tension_type -0.2 | ICHD-3 1.1 D2, 2.1 D2 |
| lf_continuous | {eq: surekli, item: ha_duration} | medication_overuse +0.5, tension_type +0.3, migraine -0.5, secondary +0.3 | ICHD-3 8.2, 2.3; same direction as the signed headache set |

Sources: International Headache Society. The International Classification of Headache Disorders, 3rd edition (ICHD-3). Cephalalgia 2018;38:1-211; [JAMA2006-HA] Does this patient with headache have a migraine or need neuroimaging? JAMA 2006;296:1274-83; NICE CG150. Headaches in over 12s: diagnosis and management (2012, last updated 2021)

**head_temple** — differentials: gca (giant cell arteritis, prior -5.0, can’t miss); primary (primary headache, prior -0.5)

| row | when | weights (ln LR) | source |
|---|---|---|---|
| lf_jaw | {eq: 'yes', item: ha_jaw_claudication} | gca +2.0 | JAMA2002-GCA (jaw claudication); ARD2022-GCA |
| lf_scalp | {eq: 'yes', item: ha_scalp_tenderness} | gca +1.5 | ARD2022-GCA (scalp tenderness) |
| lf_visual | {eq: 'yes', item: ha_visual} | gca +1.0 | ARD2022-GCA (visual loss) |

Sources: [JAMA2002-GCA] Does this patient have temporal arteritis? JAMA 2002;287:92-101; [ARD2022-GCA] 2022 ACR/EULAR classification criteria for giant cell arteritis. Ann Rheum Dis 2022;81:1647-53

## 8. Needs clinical drafting (no basis in the signed packs or content/ddx; not invented)

| area | what is missing |
|---|---|
| face | Face, jaw and teeth: the signed packs have no face-pain discriminators (dental, sinus, trigeminal neuralgia, temporomandibular). |
| eye | Which eye: recorded only; the eye clinic's red flags stay first. Discriminators for a painful red eye beyond the signed red flag need drafting. |
| ear | Which ear: fills the signed paediatric side item; adult ear-pain discriminators (otitis externa vs media, referred pain) need drafting. |
| neck | Neck: no signed region-specific set (radicular vs mechanical vs meningism beyond the signed headache red flag). |
| upper_back | Upper back: no signed set (musculoskeletal vs referred chest or abdominal causes). |
| lower_back | Middle of the lower back: the signed back-pain red flags only; mechanical vs radicular discriminators need drafting (the flank path above uses the signed abdominal set). |
| groin | Groin: hernia, hip and testicular discriminators are not in the signed packs. |
| arm | Arm, shoulder and elbow: ortopedi asks the signed joint items; region-specific discriminators need drafting. |
| hand | Hand and wrist: carpal tunnel, trigger finger and joint inflammation discriminators need drafting. |
| leg | Hip, thigh, knee and calf: ortopedi's signed items only; a one-leg swelling path (clot) is signed only on the chest-pain set. |
| foot | Foot, ankle and heel: plantar fasciitis, gout and injury discriminators need drafting. |
| skin | Skin: dermatology asks its signed items; the place only fills skin_sites. |
| body | Whole body or several places: no set; the place is recorded and the signed questions go on. |

## 9. Persona evals (evals/localisation/personas.yaml): what each path asks first

Run through the real engine and signed packs with the drafts signed in memory for the run only; red flags
and RED-rule inputs are answered first in every run.

| persona | path | first picks | stopped | asked before (red flags etc.) |
|---|---|---|---|---|
| head-one-side-cluster-like | head_one_side | lq_restless (check), lq_nasal, lq_eyelid | picks | 3 |
| head-one-side-migraine-like | head_one_side | lq_aura, lq_photophobia, lq_restless | picks | 8 |
| head-both-sides-band | head_both_sides | lq_photophobia | lane_done | 3 |
| head-temple-older | head_temple | ha_jaw_claudication, ha_scalp_tenderness, lq_restless | picks | 5 |
| abd-right-upper | abd_right_upper | abd_radiation, abd_vomiting, abd_jaundice | picks | 4 |
| abd-epigastric | abd_epigastric | abd_radiation, abd_vomiting, abd_food_relief | picks | 3 |
| abd-right-lower | abd_right_lower | abd_vomiting, abd_anorexia | lane_done | 4 |
| abd-left-lower | abd_left_lower | abd_diarrhoea, abd_vomiting | lane_done | 4 |
| abd-umbilical | abd_umbilical | abd_diarrhoea, abd_vomiting, abd_no_stool_gas | picks | 8 |
| abd-lower-middle | abd_lower_middle | abd_red_urine, abd_period_late, abd_vaginal_bleeding | picks | 4 |
| abd-flank-right | abd_flank_right | abd_radiation, abd_red_urine, abd_vomiting | picks | 4 |
| abd-flank-left | abd_flank_left | abd_radiation, abd_red_urine, abd_vomiting | picks | 8 |
| back-flank-right | back_flank_right | abd_radiation, abd_red_urine, abd_vomiting | picks | 4 |
| back-flank-left | back_flank_left | abd_radiation, abd_red_urine, abd_vomiting | picks | 4 |
| chest-side | chest_side | cp_palpation, cp_movement, cp_fever_cough | picks | 10 |
| chest-centre | chest_centre | cp_reflux, cp_meal_related | lane_done | 10 |

## Counts

- Patient-facing lines (spoken, map words, record sentences): 80
- Reading words and phrases: 201
- Region names: 87 (× 4 languages)
- Question sets: 15; differential rows: 30
- Viva's ElevenLabs characters (Turkish clip lines): 2,373

Signed by: — (not signed)
