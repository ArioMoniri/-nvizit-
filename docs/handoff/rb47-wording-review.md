# RB-47 wording review: who answers in a paediatric visit (parent or child)

Status: **signed, clinician, 2026-12-19** (owner decision 86 item 9; recorded by role only). Drafted by an AI and
approved as written. `content/overlays/answerer_wording_tr.yaml` now says `approved: true` with the sign-off record,
and each entry carries `approved_sha256`, the hash of exactly the words signed here: a later edit is unsigned and
the signed pack text is used until it is signed again. Turkish only; en/ar/ru sessions keep the signed pack texts.
No voice clip was rendered and no paid service was called (the new lines are spoken live until clips exist).

Scope: every question a paediatric session can ask: the pack `pediatri` and its include `common_cocuk`
(29 askable items; the three derived items `onset_unit`, `onset_amount`, `severity_peak` are never
asked). No other pack is reachable from the paediatric department.

How to read it. The signed text of these packs already addresses the parent ("Çocuğunuzun ..."), so a parent
draft exists only where the signed text has no subject (5 items). The child draft uses informal "sen"
and words a 7 to 10 year old understands. Ids, option codes, rules, thresholds and order are never changed.
"child-reported": a child's answer to that item is marked for the doctor and listed in the parent check.

| item id | signed text | parent draft | child draft | notes |
|---|---|---|---|---|
| `chief_complaint` | Çocuğunuzu bugün buraya ne getirdi? Kendi sözlerinizle kısaca anlatabilirsiniz. | = signed (already addresses the parent) | Bugün seni buraya ne getirdi? Kendi sözlerinle anlatabilirsin. |  Child help: Seni en çok ne rahatsız ediyorsa onunla başla, acele etme. |
| `onset` | Çocuğunuzun bu şikâyeti ne zamandır var? | = signed (already addresses the parent) | Bu rahatsızlığın ne zaman başladı? | 'Şikâyet' said as 'rahatsızlık'. Option labels stay the signed ones. |
| `severity` | Gördüğünüz kadarıyla, çocuğunuzun şikâyeti şu anda onu ne kadar rahatsız ediyor? 0 hiç rahatsız etmiyor, 10 ise olabilecek en kötü demek. | = signed (already addresses the parent) | Bu rahatsızlık seni şu anda ne kadar rahatsız ediyor? 0 hiç rahatsız etmiyor, 10 ise olabilecek en kötüsü demek. | child-reported. Numeric (scale): marked child-reported. |
| `age_years` | Çocuğunuz kaç yaşında? Bir yaşından küçükse sıfır diyebilirsiniz. | = signed (already addresses the parent) | Kaç yaşındasın? | child-reported. Never asked where the appointment service gives the age (decision 15); only the cloud flow asks it. Numeric: marked child-reported. |
| `sex` | Çocuğunuzun cinsiyeti nedir? | = signed (already addresses the parent) | Kız mısın, erkek misin? | Never asked where the appointment service gives the sex (decision 15). Child option labels: `kadin` Kız → Kızım, `erkek` Erkek → Erkeğim, `belirtmek_istemiyorum` Belirtmek istemiyorum → Söylemek istemiyorum. |
| `infant_under_3_months` | Bebeğiniz üç aylıktan küçük mü? | = signed (already addresses the parent) | none (signed text is used) | RED-rule input; child-reported. No child form: asked only for a baby under one year, where the child option is not offered. |
| `child_fever` | Çocuğunuzun ateşi var mı, ya da son günlerde ateşlendi mi? | = signed (already addresses the parent) | Ateşin var mı, ya da son günlerde ateşin çıktı mı? | RED-rule input; child-reported. Input of a RED rule (fever under three months): marked child-reported. |
| `pregnancy` | Çocuğunuzun şu anda hamile olma ihtimali var mı? | = signed (already addresses the parent) | Şu anda hamile olma ihtimalin var mı? | Asked only from age 12 (signed trigger), so always in the restrained teen band. Sensitive: clinician to decide whether this one is ever asked to the child with a parent in the booth. Child help: Bunu, yapılacak tetkiklerin senin için güvenli olması için soruyoruz. |
| `allergies` | Çocuğunuzun herhangi bir ilaca, yiyeceğe ya da başka bir şeye alerjisi var mı? | = signed (already addresses the parent) | Herhangi bir ilaca, yiyeceğe ya da başka bir şeye alerjin var mı? | child-reported. Allergy item: marked child-reported and in the parent check. |
| `allergy_list` | Neye alerjisi var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz. | Çocuğunuzun neye alerjisi var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz. | Neye alerjin var? Aklına gelenleri söyleyebilir ya da yazabilirsin. | child-reported. Signed text has no subject. Allergy item: marked child-reported and in the parent check. |
| `current_medicines` | Çocuğunuzun her gün ya da düzenli kullandığı bir ilaç var mı? | = signed (already addresses the parent) | Her gün ya da düzenli kullandığın bir ilaç var mı? | child-reported. Medicine item: marked child-reported and in the parent check. |
| `medicine_list` | Hangi ilaçları kullanıyor? Hatırladığınız kadarını söylemeniz yeterli. | Çocuğunuz hangi ilaçları kullanıyor? Hatırladığınız kadarını söylemeniz yeterli. | Hangi ilaçları kullanıyorsun? Hatırladığın kadarını söylemen yeterli. | child-reported. Signed text has no subject. Medicine item: marked child-reported and in the parent check. Child help: Kutusu yanındaysa, ilacın adını üzerinden okuyabilirsin. |
| `severe_bleeding` | Şu anda çocuğunuzun vücudunun herhangi bir yerinde durmayan bir kanama var mı? | = signed (already addresses the parent) | Şu anda vücudunun herhangi bir yerinde durmayan bir kanama var mı? | RED FLAG; child-reported. RED FLAG. Meaning kept word for word; 'kanama' is not softened. |
| `child_lethargy` | Çocuğunuz her zamankinden çok daha uykulu ve gevşek mi, ya da onu uyandırmakta zorlanıyor musunuz? | = signed (already addresses the parent) | Her zamankinden çok daha uykulu ve gevşek misin, ya da seni uyandırmak çok zor oluyor mu? | RED FLAG; child-reported. RED FLAG, an observer's sign: a child cannot fully judge it. Always in the parent check. |
| `child_breathing_difficulty` | Çocuğunuz nefes almakta zorlanıyor mu, ya da nefes alırken kaburgaların arası içeri çekiliyor mu? | = signed (already addresses the parent) | Nefes almakta zorlanıyor musun, ya da nefes alırken kaburgalarının arası içeri çekiliyor mu? | RED FLAG; child-reported. RED FLAG. Meaning kept word for word. |
| `child_dehydration` | Çocuğunuz her zamankinden çok daha az çiş yapıyor mu, ya da ağzı çok kuru ve ağlarken gözyaşı gelmiyor mu? | = signed (already addresses the parent) | Her zamankinden çok daha az çiş yapıyor musun, ya da ağzın çok kuru ve ağlarken gözyaşın gelmiyor mu? | RED FLAG; child-reported. RED FLAG. Meaning kept word for word. |
| `child_seizure` | Bu hastalık sırasında çocuğunuzda bilinç kaybıyla birlikte kasılma ya da titreme nöbeti oldu mu? | = signed (already addresses the parent) | Bu hastalık sırasında, kendinden geçip kasıldığın ya da titrediğin bir nöbet geçirdin mi? | RED FLAG; child-reported. RED FLAG. 'Bilinç kaybı' said as 'kendinden geçmek'; a child cannot reliably report it. Always in the parent check. Clinician to confirm the meaning holds. |
| `child_stiff_neck` | Ateşiyle birlikte çocuğunuzun ensesi sertleşti mi, yani başını öne eğmekte zorlanıyor mu? | = signed (already addresses the parent) | Ateşinle birlikte ensen sertleşti mi, yani başını öne eğmekte zorlanıyor musun? | RED FLAG; child-reported. RED FLAG. Meaning kept word for word. |
| `child_non_fading_rash` | Ateşiyle birlikte çocuğunuzda, üzerine bastırınca solmayan morumsu bir döküntü var mı? | = signed (already addresses the parent) | Ateşinle birlikte vücudunda, üzerine bastırınca solmayan morumsu bir döküntü var mı? | RED FLAG; child-reported. RED FLAG. Meaning kept word for word ('döküntü' kept on purpose). |
| `ear_pain` | Çocuğunuzun kulağı ağrıyor mu, ya da kulağını sık sık çekiyor mu? | = signed (already addresses the parent) | Kulağın ağrıyor mu? | The signed text also asks whether the child tugs the ear (an observation of a small child); a child answers for the pain only. |
| `ear_discharge` | Kulağından akıntı geliyor mu? | Çocuğunuzun kulağından akıntı geliyor mu? | Kulağından bir şey akıyor mu? | Signed text has no subject; 'akıntı' said in plain words for the child. |
| `ear_side` | Hangi kulağı? | Çocuğunuzun hangi kulağı ağrıyor? | Hangi kulağın ağrıyor? | Signed text has no subject. Child option labels: `sag` Sağ kulağı → Sağ kulağım, `sol` Sol kulağı → Sol kulağım, `iki` İki kulağı da → İkisi de. |
| `cough` | Çocuğunuz öksürüyor mu? | = signed (already addresses the parent) | Öksürüyor musun? |  |
| `rash` | Çocuğunuzun vücudunda yeni çıkan bir döküntü var mı? | = signed (already addresses the parent) | Vücudunda yeni çıkan lekeler ya da kabarcıklar var mı? | 'Döküntü' is a hard word at 7 to 10; said as 'lekeler ya da kabarcıklar'. Clinician to confirm the meaning holds. |
| `vomiting_diarrhoea` | Çocuğunuzda bunlardan hangileri var? Birden fazlasını seçebilirsiniz. | = signed (already addresses the parent) | Sende bunlardan hangileri var? Birden fazlasını seçebilirsin. |  Child option labels: `kusma` Kusma → Kustum, `ishal` İshal → Kakam sulu (ishal), `hicbiri` Hiçbiri → Hiçbiri. |
| `child_fever_max` | Ölçtüyseniz, çocuğunuzun ateşi en yüksek kaç dereceydi? | = signed (already addresses the parent) | Ateşin ölçüldüyse en yüksek kaç dereceydi? | child-reported. Numeric: marked child-reported. A child rarely knows; 'Bilmiyorum' stays available. |
| `antipyretic_given` | Bu hastalık sırasında çocuğunuza ateş düşürücü verdiniz mi? | = signed (already addresses the parent) | Bu hastalıkta sana ateş düşürücü ilaç ya da şurup verildi mi? | child-reported. Medicine item: marked child-reported and in the parent check. |
| `antipyretic_hours_ago` | En son kaç saat önce verdiniz? | Ateş düşürücüyü en son kaç saat önce verdiniz? | Ateş düşürücü sana en son kaç saat önce verildi? | child-reported. Signed text has no object. Dose timing: marked child-reported and in the parent check. |
| `child_vaccines` | Çocuğunuzun yaşına göre yapılması gereken aşıları tam mı? | = signed (already addresses the parent) | Aşıların tam mı? | A child often cannot know; clinician may prefer this one always to the parent. Child option labels: `tam` Evet, tam → Evet, tam, `eksik` Eksik aşısı var → Eksik aşım var, `bilmiyorum` Bilmiyorum → Bilmiyorum. |

## Character counts (for the voice-clip quote)

| form | items | characters |
|---|---|---|
| Parent form, new drafts only (what would need new clips) | 5 | 284 |
| Parent form, all 29 questions (drafts plus the signed texts that already fit, which have clips) | 29 | 1939 |
| Child form, question texts | 28 | 1552 |
| Child form, help texts | 3 | 183 |
| Child form, option labels | 12 | 126 |
| Child form, total (questions + help + option labels) | | 1861 |

New characters to voice if every draft is approved as written: 284 (parent) + 1861 (child) = 2145.
Counts are characters as written (the spoken form writes "0" and "10" as words, a few characters more).

## What the clinician decided (2026-12-19: approved as written)

1. Each child draft: same clinical meaning as the signed text (especially the red-flag rows).
2. `rash` and `child_seizure`: a hard word was said in plain words; confirm the meaning holds.
3. `ear_pain`: the child form drops the ear-tugging half (an observation, not a self-report).
4. `pregnancy`: whether it is ever asked to the child with a parent in the booth.
5. `child_vaccines`, `child_fever_max`, `antipyretic_hours_ago`: whether these always go to the parent.
6. The two staff labels "çocuk bildirdi" and "çocuk bildirdi, ebeveyn onayladı".
