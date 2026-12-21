# Sign-off r27: formal "siz" in the localisation and opening lines (owner decision 125)

**Signed by the clinical owner (clinician role) on 2026-12-21, decision 125.**

Status: **awaiting the clinician's signature.** The three changed overlays keep `approved: true` and their old `signoff`, but `approved_sha256` is the literal `PENDING`, so the booth does not use them (each `active_*()` needs the hash to match) until they are signed. To sign: set each file's `approved_sha256` to the hash `approved_sha256(doc)` prints, and record decision 125 in `signoff`.

Why: the owner's rule is that every question addresses the patient as "siz"; only a child answering in pediatri is addressed as "sen". The old place questions used the bare genitive ("karnın"), which reads as "sen".

No clip is re-rendered by this change. The old audio and lip-sync clips no longer match the new words, so the booth speaks the new lines live until they are re-rendered.

## A. Place questions (`content/overlays/localisation_tr.yaml`, `areas[*].question.tr`)

| area | old | new |
|---|---|---|
| head | Ağrı başın neresinde? Tek tarafta mı, iki tarafta mı? | Ağrı başınızın neresinde? Tek tarafta mı, iki tarafta mı? |
| face | Ağrı yüzün neresinde? | Ağrı yüzünüzün neresinde? |
| neck | Ağrı boynun neresinde? Önde mi, arkada mı, yoksa bir yanda mı? | Ağrı boynunuzun neresinde? Önde mi, arkada mı, yoksa bir yanda mı? |
| chest | Ağrı göğsün neresinde? Ortada mı, sağda mı, solda mı? | Ağrı göğsünüzün neresinde? Ortada mı, sağda mı, solda mı? |
| upper_back | Ağrı sırtın neresinde? Ortada mı, sağda mı, solda mı? | Ağrı sırtınızın neresinde? Ortada mı, sağda mı, solda mı? |
| lower_back | Ağrı belin neresinde? Ortada mı, bir yanda mı, yoksa yana, böğre doğru mu? | Ağrı belinizin neresinde? Ortada mı, bir yanda mı, yoksa yana, böğrünüze doğru mu? |
| abdomen | Ağrı karnın neresinde? Birden fazla yer seçebilirsiniz. | Ağrı karnınızın neresinde? Birden fazla yer seçebilirsiniz. |
| groin | Ağrı kasığın neresinde? Sağda mı, solda mı, ortada mı? | Ağrı kasığınızın neresinde? Sağda mı, solda mı, ortada mı? |
| arm | Ağrı kolun neresinde? Omuz, üst kol, dirsek, ön kol, bilek ya da el olabilir. | Ağrı kolunuzun neresinde? Omuz, üst kol, dirsek, ön kol, bilek ya da el olabilir. |
| hand | Ağrı elin neresinde? Bilek, avuç içi, elin üstü, başparmak ya da parmaklar olabilir. | Ağrı elinizin neresinde? Bilek, avuç içi, elinizin üstü, başparmak ya da parmaklar olabilir. |
| leg | Ağrı bacağın neresinde? Kalça, uyluk, diz, baldır, ayak bileği ya da ayak olabilir. | Ağrı bacağınızın neresinde? Kalça, uyluk, diz, baldır, ayak bileği ya da ayak olabilir. |
| foot | Ağrı ayağın neresinde? Ayak bileği, ayağın üstü, taban, topuk ya da parmaklar olabilir. | Ağrı ayağınızın neresinde? Ayak bileği, ayağınızın üstü, taban, topuk ya da parmaklar olabilir. |
| skin | Deri şikâyeti vücudun neresinde? Birden fazla yer seçebilirsiniz. | Deri şikâyetiniz vücudunuzun neresinde? Birden fazla yer seçebilirsiniz. |
| body | Ağrı vücudun neresinde? Resimde gösterebilir ya da söyleyebilirsiniz. | Ağrı vücudunuzun neresinde? Resimde gösterebilir ya da söyleyebilirsiniz. |

The English, Arabic and Russian questions keep their meaning, so they are unchanged.

## B. Next-question check (`content/overlays/localisation_ddx_tr.yaml`, `questions[lq_bouts].check.tr`)

| old | new |
|---|---|
| Ağrıların dönemler hâlinde gelip gittiğini söylediniz; doğru mu? | Ağrılarınızın dönemler hâlinde gelip gittiğini söylediniz; doğru mu? |

## C. Opening prompts (`content/overlays/open_prompts_tr.yaml`)

| department | old | new |
|---|---|---|
| dis_hekimligi | …anlatın; şikâyetin … | …anlatın; şikâyetinizin … |
| genel_cerrahi | …anlatın; şikâyetin … | …anlatın; şikâyetinizin … |
| plastik_cerrahi | …anlatın; şikâyetin … | …anlatın; şikâyetinizin … |

## D. New: the question for a parent or a relative (`question_child`, `question_relative`)

When a parent answers for a child (pediatri, `answerer: parent`) the booth asks `question_child`; when a relative answers for an adult (`informant: proxy`) it asks `question_relative`; otherwise it asks `question`. These variants have no clip: Vela speaks them live.

Not covered (for the owner): when the child answers in pediatri (`answerer: child`) the booth still asks the siz `question`. A "sen" child variant would need its own wording and sign-off.

### head

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun başının neresinde? Tek tarafta mı, iki tarafta mı? | Ağrı yakınınızın başının neresinde? Tek tarafta mı, iki tarafta mı? |
| en | Where in your child's head is the pain? Is it on one side or on both sides? | Where in your relative's head is the pain? Is it on one side or on both sides? |
| ar | أين يقع الألم في رأس طفلك؟ هل هو في جهة واحدة أم في الجهتين؟ | أين يقع الألم في رأس قريبك؟ هل هو في جهة واحدة أم في الجهتين؟ |
| ru | В какой части головы у ребёнка боль? С одной стороны или с обеих? | В какой части головы у вашего близкого боль? С одной стороны или с обеих? |

### face

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun yüzünün neresinde? | Ağrı yakınınızın yüzünün neresinde? |
| en | Where on your child's face is the pain? | Where on your relative's face is the pain? |
| ar | أين يقع الألم في وجه طفلك؟ | أين يقع الألم في وجه قريبك؟ |
| ru | В какой части лица у ребёнка боль? | В какой части лица у вашего близкого боль? |

### eye

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Şikâyet çocuğunuzun hangi gözünde? Sağ gözünde mi, sol gözünde mi, yoksa ikisinde de mi? | Şikâyet yakınınızın hangi gözünde? Sağ gözünde mi, sol gözünde mi, yoksa ikisinde de mi? |
| en | Which of your child's eyes is it: the right eye, the left eye or both? | Which of your relative's eyes is it: the right eye, the left eye or both? |
| ar | في أي عين لدى طفلك: اليمنى أم اليسرى أم كلتيهما؟ | في أي عين لدى قريبك: اليمنى أم اليسرى أم كلتيهما؟ |
| ru | Какой глаз у ребёнка: правый, левый или оба? | Какой глаз у вашего близкого: правый, левый или оба? |

### ear

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Şikâyet çocuğunuzun hangi kulağında? Sağda mı, solda mı, yoksa ikisinde de mi? | Şikâyet yakınınızın hangi kulağında? Sağda mı, solda mı, yoksa ikisinde de mi? |
| en | Which of your child's ears is it: the right, the left or both? | Which of your relative's ears is it: the right, the left or both? |
| ar | في أي أذن لدى طفلك: اليمنى أم اليسرى أم كلتيهما؟ | في أي أذن لدى قريبك: اليمنى أم اليسرى أم كلتيهما؟ |
| ru | Какое ухо у ребёнка: правое, левое или оба? | Какое ухо у вашего близкого: правое, левое или оба? |

### neck

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun boynunun neresinde? Önde mi, arkada mı, yoksa bir yanda mı? | Ağrı yakınınızın boynunun neresinde? Önde mi, arkada mı, yoksa bir yanda mı? |
| en | Where in your child's neck is the pain: at the front, at the back or on one side? | Where in your relative's neck is the pain: at the front, at the back or on one side? |
| ar | أين يقع الألم في رقبة طفلك: في الأمام أم في الخلف أم في أحد الجانبين؟ | أين يقع الألم في رقبة قريبك: في الأمام أم في الخلف أم في أحد الجانبين؟ |
| ru | Где в области шеи у ребёнка боль: спереди, сзади или сбоку? | Где в области шеи у вашего близкого боль: спереди, сзади или сбоку? |

### chest

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun göğsünün neresinde? Ortada mı, sağda mı, solda mı? | Ağrı yakınınızın göğsünün neresinde? Ortada mı, sağda mı, solda mı? |
| en | Where in your child's chest is the pain: in the middle, on the right or on the left? | Where in your relative's chest is the pain: in the middle, on the right or on the left? |
| ar | أين يقع الألم في صدر طفلك: في الوسط أم في اليمين أم في اليسار؟ | أين يقع الألم في صدر قريبك: في الوسط أم في اليمين أم في اليسار؟ |
| ru | Где в груди у ребёнка боль: посередине, справа или слева? | Где в груди у вашего близкого боль: посередине, справа или слева? |

### upper_back

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun sırtının neresinde? Ortada mı, sağda mı, solda mı? | Ağrı yakınınızın sırtının neresinde? Ortada mı, sağda mı, solda mı? |
| en | Where in your child's upper back is the pain: in the middle, on the right or on the left? | Where in your relative's upper back is the pain: in the middle, on the right or on the left? |
| ar | أين يقع الألم في أعلى ظهر طفلك: في الوسط أم في اليمين أم في اليسار؟ | أين يقع الألم في أعلى ظهر قريبك: في الوسط أم في اليمين أم في اليسار؟ |
| ru | Где в верхней части спины у ребёнка боль: посередине, справа или слева? | Где в верхней части спины у вашего близкого боль: посередине, справа или слева? |

### lower_back

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun belinin neresinde? Ortada mı, bir yanda mı, yoksa yana, böğrüne doğru mu? | Ağrı yakınınızın belinin neresinde? Ortada mı, bir yanda mı, yoksa yana, böğrüne doğru mu? |
| en | Where in your child's lower back is the pain: in the middle, on one side, or out towards the flank? | Where in your relative's lower back is the pain: in the middle, on one side, or out towards the flank? |
| ar | أين يقع الألم في أسفل ظهر طفلك: في الوسط أم في أحد الجانبين أم نحو الخاصرة؟ | أين يقع الألم في أسفل ظهر قريبك: في الوسط أم في أحد الجانبين أم نحو الخاصرة؟ |
| ru | Где в пояснице у ребёнка боль: посередине, с одной стороны или ближе к боку? | Где в пояснице у вашего близкого боль: посередине, с одной стороны или ближе к боку? |

### abdomen

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun karnının neresinde? Birden fazla yer seçebilirsiniz. | Ağrı yakınınızın karnının neresinde? Birden fazla yer seçebilirsiniz. |
| en | Where in your child's abdomen is the pain? You can choose more than one place. | Where in your relative's abdomen is the pain? You can choose more than one place. |
| ar | أين يقع الألم في بطن طفلك؟ يمكنك اختيار أكثر من مكان. | أين يقع الألم في بطن قريبك؟ يمكنك اختيار أكثر من مكان. |
| ru | В какой части живота у ребёнка боль? Можно выбрать несколько мест. | В какой части живота у вашего близкого боль? Можно выбрать несколько мест. |

### groin

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun kasığının neresinde? Sağda mı, solda mı, ortada mı? | Ağrı yakınınızın kasığının neresinde? Sağda mı, solda mı, ortada mı? |
| en | Where in your child's groin is the pain: on the right, on the left or in the middle? | Where in your relative's groin is the pain: on the right, on the left or in the middle? |
| ar | أين يقع الألم في أربية طفلك: في اليمين أم في اليسار أم في الوسط؟ | أين يقع الألم في أربية قريبك: في اليمين أم في اليسار أم في الوسط؟ |
| ru | Где в паху у ребёнка боль: справа, слева или посередине? | Где в паху у вашего близкого боль: справа, слева или посередине? |

### arm

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun kolunun neresinde? Omuz, üst kol, dirsek, ön kol, bilek ya da el olabilir. | Ağrı yakınınızın kolunun neresinde? Omuz, üst kol, dirsek, ön kol, bilek ya da el olabilir. |
| en | Where in your child's arm is the pain? It may be the shoulder, upper arm, elbow, forearm, wrist or hand. | Where in your relative's arm is the pain? It may be the shoulder, upper arm, elbow, forearm, wrist or hand. |
| ar | أين يقع الألم في ذراع طفلك؟ قد يكون في الكتف أو العضد أو المرفق أو الساعد أو الرسغ أو اليد. | أين يقع الألم في ذراع قريبك؟ قد يكون في الكتف أو العضد أو المرفق أو الساعد أو الرسغ أو اليد. |
| ru | Где в руке у ребёнка боль? Это может быть плечо, верхняя часть руки, локоть, предплечье, запястье или кисть. | Где в руке у вашего близкого боль? Это может быть плечо, верхняя часть руки, локоть, предплечье, запястье или кисть. |

### hand

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun elinin neresinde? Bilek, avuç içi, elinin üstü, başparmak ya da parmaklar olabilir. | Ağrı yakınınızın elinin neresinde? Bilek, avuç içi, elinin üstü, başparmak ya da parmaklar olabilir. |
| en | Where in your child's hand is the pain? It may be the wrist, palm, back of the hand, thumb or fingers. | Where in your relative's hand is the pain? It may be the wrist, palm, back of the hand, thumb or fingers. |
| ar | أين يقع الألم في يد طفلك؟ قد يكون في الرسغ أو راحة اليد أو ظهر اليد أو الإبهام أو الأصابع. | أين يقع الألم في يد قريبك؟ قد يكون في الرسغ أو راحة اليد أو ظهر اليد أو الإبهام أو الأصابع. |
| ru | Где в кисти у ребёнка боль? Это может быть запястье, ладонь, тыльная сторона кисти, большой палец или пальцы. | Где в кисти у вашего близкого боль? Это может быть запястье, ладонь, тыльная сторона кисти, большой палец или пальцы. |

### leg

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun bacağının neresinde? Kalça, uyluk, diz, baldır, ayak bileği ya da ayak olabilir. | Ağrı yakınınızın bacağının neresinde? Kalça, uyluk, diz, baldır, ayak bileği ya da ayak olabilir. |
| en | Where in your child's leg is the pain? It may be the hip, thigh, knee, calf, ankle or foot. | Where in your relative's leg is the pain? It may be the hip, thigh, knee, calf, ankle or foot. |
| ar | أين يقع الألم في ساق طفلك؟ قد يكون في الورك أو الفخذ أو الركبة أو ربلة الساق أو الكاحل أو القدم. | أين يقع الألم في ساق قريبك؟ قد يكون في الورك أو الفخذ أو الركبة أو ربلة الساق أو الكاحل أو القدم. |
| ru | Где в ноге у ребёнка боль? Это может быть тазобедренный сустав, бедро, колено, голень, лодыжка или стопа. | Где в ноге у вашего близкого боль? Это может быть тазобедренный сустав, бедро, колено, голень, лодыжка или стопа. |

### foot

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun ayağının neresinde? Ayak bileği, ayağının üstü, taban, topuk ya da parmaklar olabilir. | Ağrı yakınınızın ayağının neresinde? Ayak bileği, ayağının üstü, taban, topuk ya da parmaklar olabilir. |
| en | Where in your child's foot is the pain? It may be the ankle, top of the foot, sole, heel or toes. | Where in your relative's foot is the pain? It may be the ankle, top of the foot, sole, heel or toes. |
| ar | أين يقع الألم في قدم طفلك؟ قد يكون في الكاحل أو ظهر القدم أو باطنها أو الكعب أو الأصابع. | أين يقع الألم في قدم قريبك؟ قد يكون في الكاحل أو ظهر القدم أو باطنها أو الكعب أو الأصابع. |
| ru | Где в стопе у ребёнка боль? Это может быть лодыжка, тыльная сторона стопы, подошва, пятка или пальцы. | Где в стопе у вашего близкого боль? Это может быть лодыжка, тыльная сторона стопы, подошва, пятка или пальцы. |

### skin

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Deri şikâyeti çocuğunuzun vücudunun neresinde? Birden fazla yer seçebilirsiniz. | Deri şikâyeti yakınınızın vücudunun neresinde? Birden fazla yer seçebilirsiniz. |
| en | Where on your child's body is the skin problem? You can choose more than one place. | Where on your relative's body is the skin problem? You can choose more than one place. |
| ar | أين توجد مشكلة الجلد في جسم طفلك؟ يمكنك اختيار أكثر من مكان. | أين توجد مشكلة الجلد في جسم قريبك؟ يمكنك اختيار أكثر من مكان. |
| ru | Где на теле у ребёнка проблема с кожей? Можно выбрать несколько мест. | Где на теле у вашего близкого проблема с кожей? Можно выбрать несколько мест. |

### body

| language | parent (`question_child`) | relative (`question_relative`) |
|---|---|---|
| tr | Ağrı çocuğunuzun vücudunun neresinde? Resimde gösterebilir ya da söyleyebilirsiniz. | Ağrı yakınınızın vücudunun neresinde? Resimde gösterebilir ya da söyleyebilirsiniz. |
| en | Where on your child's body is the pain? You can show it on the picture or tell me. | Where on your relative's body is the pain? You can show it on the picture or tell me. |
| ar | أين يقع الألم في جسم طفلك؟ يمكنك أن تشير إليه في الصورة أو أن تخبرني. | أين يقع الألم في جسم قريبك؟ يمكنك أن تشير إليه في الصورة أو أن تخبرني. |
| ru | Где на теле у ребёнка боль? Можно показать на рисунке или сказать. | Где на теле у вашего близкого боль? Можно показать на рисунке или сказать. |
