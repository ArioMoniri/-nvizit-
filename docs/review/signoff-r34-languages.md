# Sign-off draft r34: the booth in every language (en, ar, ru)

**Status: DRAFT, nothing here is signed or shipped.** Every line below translates a Turkish line that is
already signed (or signed in an open PR). New translations of signed patient lines need the owner's
sign-off (clinician role, one per language; never on someone's behalf). Until a list is signed the booth
does what it does today and no Turkish reaches the patient:

- §1, §2: an en/ar/ru session uses the signed pack text in its language (the pack's generic opening; the
  parent's wording of the child questions);
- §3: the lines arrive with revision 31 (#307), whose en/ar/ru files say "AI drafts, native review pending";
- §4: the unit word keeps its one signed form.

How to sign: per list, "approved as written" or the corrected words; the agent then writes them into the
overlay's `translations` (or the pack translation), re-records `approved_sha256` and re-pins `source_sha256`
(the pin tests in `packages/protocols` fail on any mismatch).

Counts of clinical lines awaiting sign-off, per language:

| List | en | ar | ru |
| --- | --- | --- | --- |
| §1 open prompts (RB-22), one per department | 25 | 25 | 25 |
| §2 child and parent wordings (RB-47): 36 lines + 12 option words | 48 | 48 | 48 |
| §3 revision 31 lines (#307) | 34 | 34 | 34 |
| §4 unit words with a number (plural forms) | 0 (English has two forms already) | decision | decision |
| **Total lines** | **107** | **107** | **107** |

Staff-facing, Turkish, new (for the owner's words): the mark after a patient's own words in a session not in
Turkish, **"(hastanın kendi dilinde)"** (`onvizit_protocols.previsit.OWN_LANGUAGE_TR`), in the note, the
complaint field and the staff view.

## §1 Open prompts (RB-22): `content/overlays/open_prompts_tr.yaml`, `translations`

Signed Turkish: owner decision 99. Each replaces the pack's opening for that department; formal address
("you" / "حضرتكم" plural / "Вы"), one question mark, the same hints in the same order.

| Department | English | العربية | Русский |
| --- | --- | --- | --- |
| beyin_cerrahisi | What brings you here today? Tell me in your own words; you can also say when it started, how severe it is and where the pain or numbness is. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا متى بدأ، ومدى شدته، وأين يوجد الألم أو التنميل. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, когда это началось, насколько это сильно и где боль или онемение. |
| dahiliye | What brings you here today? Tell me in your own words; you can also say how long it has lasted and whether you have a fever, weight loss or tiredness. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا منذ متى يستمر، وهل لديكم حمى أو فقدان في الوزن أو تعب. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, как долго это продолжается и есть ли у Вас температура, потеря веса или усталость. |
| dermatoloji | What brings you here today? Tell me in your own words; you can also say where the change in your skin is, what it looks like and whether it itches. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا أين يوجد التغير في جلدكم، وكيف يبدو، وهل يسبب حكة. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, где изменение на коже, как оно выглядит и чешется ли оно. |
| dis_hekimligi | What brings you here today? Tell me in your own words; you can also say which tooth or which part of your mouth it is in and how long it has lasted. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا في أي سن أو في أي جزء من فمكم توجد الشكوى، ومنذ متى تستمر. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, в каком зубе или в какой части рта жалоба и как долго она продолжается. |
| endokrinoloji | What brings you here today? Tell me in your own words; if you pass urine often or drink a lot of water, you can say that too. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ وإن كنتم تتبولون كثيرًا أو تشربون الكثير من الماء فيمكنكم ذكر ذلك أيضًا. | Что привело Вас сюда сегодня? Расскажите своими словами; если Вы часто мочитесь или много пьёте воды, скажите и об этом. |
| enfeksiyon_hastaliklari | What brings you here today? Tell me in your own words; you can also say whether you have a fever and how long it has lasted. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا هل لديكم حمى، ومنذ متى يستمر ذلك. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, есть ли у Вас температура и как долго это продолжается. |
| fiziksel_tip_rehabilitasyon | What brings you here today? Tell me in your own words; you can also say where the pain is, how long it has lasted and how it affects your daily activities. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا أين يوجد الألم، ومنذ متى يستمر، وكيف يؤثر على أعمالكم اليومية. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, где боль, как долго она продолжается и как она влияет на Ваши повседневные дела. |
| gastroenteroloji | What brings you here today? Tell me in your own words; if you have abdominal pain, nausea, diarrhoea or constipation, you can also say how long it has lasted. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ وإن كان لديكم ألم في البطن أو غثيان أو إسهال أو إمساك، فيمكنكم أيضًا أن تذكروا منذ متى يستمر. | Что привело Вас сюда сегодня? Расскажите своими словами; если есть боль в животе, тошнота, понос или запор, можете также сказать, как долго это продолжается. |
| genel | What brings you here today? Tell me in your own words; you can also say when it started and how much it bothers you. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا متى بدأ، وإلى أي حد يزعجكم. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, когда это началось и насколько это Вас беспокоит. |
| genel_cerrahi | What brings you here today? Tell me in your own words; you can also say where on your body it is, when it started and how severe it is. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا في أي جزء من جسمكم توجد الشكوى، ومتى بدأت، ومدى شدتها. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, в какой части тела жалоба, когда она началась и насколько она сильная. |
| gogus_hastaliklari | What brings you here today? Tell me in your own words; if you have a cough, phlegm or shortness of breath, you can also say how long it has lasted. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ وإن كان لديكم سعال أو بلغم أو ضيق في التنفس، فيمكنكم أيضًا أن تذكروا منذ متى يستمر. | Что привело Вас сюда сегодня? Расскажите своими словами; если есть кашель, мокрота или одышка, можете также сказать, как долго это продолжается. |
| goz_hastaliklari | What brings you here today? Tell me in your own words; you can also say which eye it is in, how long it has lasted and whether your sight has changed. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا في أي عين، ومنذ متى يستمر، وهل تغير نظركم. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, в каком глазу, как долго это продолжается и изменилось ли Ваше зрение. |
| hematoloji | What brings you here today? Tell me in your own words; you can also say how long it has lasted and how much it bothers you. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا منذ متى يستمر، وإلى أي حد يزعجكم. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, как долго это продолжается и насколько это Вас беспокоит. |
| kadin_dogum | What brings you here today? Tell me in your own words; you can say anything about your periods, bleeding, pain or pregnancy, together with how long it has lasted. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم ذكر أي شيء يتعلق بالدورة الشهرية أو النزيف أو الألم أو الحمل، مع ذكر منذ متى يستمر. | Что привело Вас сюда сегодня? Расскажите своими словами; можете сказать обо всём, что связано с менструациями, кровотечением, болью или беременностью, и о том, как долго это продолжается. |
| kalp_damar_cerrahisi | What brings you here today? Tell me in your own words; you can also say where the pain, swelling or change of colour is and when it started. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا أين يوجد الألم أو التورم أو تغير اللون، ومتى بدأ. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, где боль, отёк или изменение цвета и когда это началось. |
| kardiyoloji | What brings you here today? Tell me in your own words; if you have chest pain, palpitations or shortness of breath, you can also say when it comes and what you are doing when it does. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ وإن كان لديكم ألم في الصدر أو خفقان أو ضيق في التنفس، فيمكنكم أيضًا أن تذكروا متى يأتي وماذا تفعلون عندما يأتي. | Что привело Вас сюда сегодня? Расскажите своими словами; если есть боль в груди, сердцебиение или одышка, можете также сказать, когда это бывает и что Вы в это время делаете. |
| kulak_burun_bogaz | What brings you here today? Tell me in your own words about your complaint with your ear, nose, throat or voice and how long it has lasted. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم عن شكواكم المتعلقة بالأذن أو الأنف أو الحلق أو الصوت، ومنذ متى تستمر. | Что привело Вас сюда сегодня? Расскажите своими словами о жалобе, связанной с ухом, носом, горлом или голосом, и о том, как долго она продолжается. |
| nefroloji | What brings you here today? Tell me in your own words; you can also say how long it has lasted and whether there has been any change in your urine. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا منذ متى يستمر، وهل حدث أي تغير في البول. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, как долго это продолжается и есть ли изменения в моче. |
| noroloji | What brings you here today? Tell me in your own words; if you have a headache, dizziness or numbness, you can also say how often it happens. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ وإن كان لديكم صداع أو دوخة أو تنميل، فيمكنكم أيضًا أن تذكروا كم مرة يحدث. | Что привело Вас сюда сегодня? Расскажите своими словами; если есть головная боль, головокружение или онемение, можете также сказать, как часто это бывает. |
| ortopedi | What brings you here today? Tell me in your own words; you can also say exactly where the pain is, when it started and whether it began after a fall or a knock. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا أين يوجد الألم بالضبط، ومتى بدأ، وهل بدأ بعد سقوط أو ارتطام. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, где именно боль, когда она началась и появилась ли она после падения или удара. |
| plastik_cerrahi | What brings you here today? Tell me in your own words; you can also say which area it is in and how long it has lasted. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا في أي منطقة توجد الشكوى، ومنذ متى تستمر. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, в какой области жалоба и с какого времени она продолжается. |
| psikiyatri | What brings you here today? Tell me in your own words, without hurrying; you can also say how long you have been feeling this way. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم دون استعجال؛ ويمكنكم أيضًا أن تذكروا منذ متى تشعرون بهذا. | Что привело Вас сюда сегодня? Расскажите своими словами, не торопясь; можете также сказать, как давно Вы так себя чувствуете. |
| romatoloji | What brings you here today? Tell me in your own words; you can also say which of your joints hurt, how long it has lasted and how severe it is. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أيضًا أن تذكروا أي مفاصلكم تؤلمكم، ومنذ متى يستمر ذلك، ومدى شدته. | Что привело Вас сюда сегодня? Расскажите своими словами; можете также сказать, какие суставы болят, как долго это продолжается и насколько сильно. |
| tibbi_onkoloji | What brings you here today? Tell me in your own words; you can say when your last treatment was and what bothers you most right now. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم؛ ويمكنكم أن تذكروا موعد آخر علاج تلقيتموه، وما الذي يزعجكم أكثر الآن. | Что привело Вас сюда сегодня? Расскажите своими словами; можете сказать, когда было последнее лечение и что Вас сейчас больше всего беспокоит. |
| uroloji | What brings you here today? Tell me in your own words about your urinary complaint, whether you have a fever and how long it has lasted. | ما الذي أتى بكم إلى هنا اليوم؟ أخبرونا بكلماتكم عن شكواكم المتعلقة بالتبول، وهل لديكم حمى، ومنذ متى تستمر. | Что привело Вас сюда сегодня? Расскажите своими словами о жалобе, связанной с мочеиспусканием, есть ли у Вас температура и как долго это продолжается. |

## §2 Child and parent wordings (RB-47): `content/overlays/answerer_wording_tr.yaml`

Signed Turkish: clinician, 2026-12-19 (decision 86 item 9). `child_*` speak to a child of 7 to 10 in the
familiar form ("you", "ты"); `parent_*` speak to the parent formally. **Arabic needs a decision first**: the
familiar "you" is gendered in Arabic; the drafts use the masculine form (`pregnancy` the feminine). Options:
(a) a masculine and a feminine line each, chosen by the appointment's sex; (b) the parent's wording for every
Arabic child session (today's behaviour). The Russian past tense in `child_seizure` is gendered as well
("терял/теряла"): the draft avoids it.

| Item | Field | English | العربية | Русский |
| --- | --- | --- | --- | --- |
| chief_complaint | child | What brought you here today? You can tell me in your own words. | ما الذي جاء بك إلى هنا اليوم؟ يمكنك أن تخبرني بكلماتك. | Что привело тебя сюда сегодня? Можешь рассказать своими словами. |
| chief_complaint | child_help | Start with what bothers you most, there is no hurry. | ابدأ بما يزعجك أكثر، ولا داعي للعجلة. | Начни с того, что беспокоит тебя больше всего, не торопись. |
| onset | child | When did this start? | متى بدأ هذا؟ | Когда это началось? |
| severity | child | How much is this bothering you right now? 0 means not at all, 10 means the worst it could be. | إلى أي حد يزعجك هذا الآن؟ 0 يعني لا يزعجك أبدًا، و10 يعني أسوأ ما يمكن. | Насколько сильно это беспокоит тебя сейчас? 0 — совсем не беспокоит, 10 — хуже не бывает. |
| age_years | child | How old are you? | كم عمرك؟ | Сколько тебе лет? |
| sex | child | Are you a girl or a boy? | هل أنت بنت أم ولد؟ | Ты девочка или мальчик? |
| sex | options | kadin: I'm a girl; erkek: I'm a boy; belirtmek_istemiyorum: I don't want to say | kadin: أنا بنت؛ erkek: أنا ولد؛ belirtmek_istemiyorum: لا أريد أن أقول | kadin: Я девочка; erkek: Я мальчик; belirtmek_istemiyorum: Не хочу говорить |
| child_fever | child | Do you have a fever, or have you had one in the last few days? | هل عندك حرارة، أو ارتفعت حرارتك في الأيام الأخيرة؟ | У тебя есть температура, или она поднималась в последние дни? |
| pregnancy | child | Is there any chance you could be pregnant right now? | هل هناك احتمال أن تكوني حاملًا الآن؟ | Может ли быть, что ты сейчас беременна? |
| pregnancy | child_help | We ask this so that the tests are safe for you. | نسأل هذا لكي تكون الفحوص آمنة لكِ. | Мы спрашиваем об этом, чтобы обследования были для тебя безопасными. |
| allergies | child | Are you allergic to any medicine, food or anything else? | هل عندك حساسية من أي دواء أو طعام أو أي شيء آخر؟ | Есть ли у тебя аллергия на какое-нибудь лекарство, еду или что-то другое? |
| allergy_list | parent | What is your child allergic to? You can say or type whatever comes to mind. | ما الذي يعاني طفلكم من حساسية تجاهه؟ يمكنكم قول أو كتابة ما يخطر ببالكم. | На что у Вашего ребёнка аллергия? Можете сказать или написать всё, что вспомните. |
| allergy_list | child | What are you allergic to? You can say or type whatever comes to mind. | مما عندك حساسية؟ يمكنك أن تقول أو تكتب ما يخطر ببالك. | На что у тебя аллергия? Можешь сказать или написать всё, что вспомнишь. |
| current_medicines | child | Do you take a medicine every day or regularly? | هل تأخذ دواءً كل يوم أو بانتظام؟ | Ты принимаешь какое-нибудь лекарство каждый день или регулярно? |
| medicine_list | parent | Which medicines does your child take? It is enough to say the ones you remember. | ما الأدوية التي يتناولها طفلكم؟ يكفي أن تذكروا ما تتذكرونه. | Какие лекарства принимает Ваш ребёнок? Достаточно назвать те, что Вы помните. |
| medicine_list | child | Which medicines do you take? It is enough to say the ones you remember. | ما الأدوية التي تأخذها؟ يكفي أن تذكر ما تتذكره. | Какие лекарства ты принимаешь? Достаточно назвать те, что помнишь. |
| medicine_list | child_help | If you have the box with you, you can read the medicine's name on it. | إن كانت العلبة معك، يمكنك أن تقرأ اسم الدواء عليها. | Если коробка с собой, можешь прочитать на ней название лекарства. |
| severe_bleeding | child | Is there bleeding anywhere on your body right now that won't stop? | هل يوجد الآن نزيف لا يتوقف في أي مكان من جسمك؟ | Сейчас где-нибудь на теле есть кровотечение, которое не останавливается? |
| child_lethargy | child | Are you much sleepier and floppier than usual, or is it very hard to wake you up? | هل أنت أكثر نعاسًا وارتخاءً من المعتاد بكثير، أو يصعب جدًا إيقاظك؟ | Ты гораздо сонливее и вялее, чем обычно, или тебя очень трудно разбудить? |
| child_breathing_difficulty | child | Are you finding it hard to breathe, or does the skin between your ribs pull in when you breathe? | هل تجد صعوبة في التنفس، أو ينسحب الجلد بين أضلاعك إلى الداخل عندما تتنفس؟ | Тебе трудно дышать, или кожа между рёбрами втягивается, когда ты дышишь? |
| child_dehydration | child | Are you weeing much less than usual, or is your mouth very dry and no tears come when you cry? | هل تتبول أقل بكثير من المعتاد، أو فمك جاف جدًا ولا تنزل دموعك عندما تبكي؟ | Ты писаешь гораздо реже обычного, или у тебя очень сухой рот и нет слёз, когда плачешь? |
| child_seizure | child | During this illness, have you had a fit where you blacked out and went stiff or shook? | خلال هذا المرض، هل أصابتك نوبة فقدت فيها وعيك وتشنجت أو ارتجفت؟ | Во время этой болезни был ли у тебя приступ, когда ты не помнишь, что было, и тело сводило или трясло? |
| child_stiff_neck | child | Along with your fever, has the back of your neck gone stiff, so it is hard to bend your head forward? | مع الحرارة، هل تيبّس مؤخر عنقك، أي تجد صعوبة في إمالة رأسك إلى الأمام؟ | Вместе с температурой у тебя затвердела шея, то есть тебе трудно наклонить голову вперёд? |
| child_non_fading_rash | child | Along with your fever, is there a purplish rash on your body that does not fade when you press on it? | مع الحرارة، هل يوجد على جسمك طفح مائل إلى البنفسجي لا يختفي عندما تضغط عليه؟ | Вместе с температурой у тебя на теле есть фиолетовая сыпь, которая не бледнеет, если на неё нажать? |
| ear_pain | child | Does your ear hurt? | هل تؤلمك أذنك؟ | У тебя болит ухо? |
| ear_discharge | parent | Is anything coming out of your child's ear? | هل يخرج سائل من أذن طفلكم؟ | Есть ли выделения из уха у Вашего ребёнка? |
| ear_discharge | child | Is anything coming out of your ear? | هل يخرج شيء من أذنك؟ | Из уха что-нибудь вытекает? |
| ear_side | parent | Which of your child's ears hurts? | أي أذن من أذني طفلكم تؤلمه؟ | Какое ухо болит у Вашего ребёнка? |
| ear_side | child | Which ear hurts? | أي أذن تؤلمك؟ | Какое ухо у тебя болит? |
| ear_side | options | sag: My right ear; sol: My left ear; iki: Both | sag: أذني اليمنى؛ sol: أذني اليسرى؛ iki: الاثنتان | sag: Правое ухо; sol: Левое ухо; iki: Оба |
| cough | child | Are you coughing? | هل تسعل؟ | Ты кашляешь? |
| rash | child | Are there new spots or blisters on your body? | هل ظهرت على جسمك بقع أو فقاعات جديدة؟ | На теле появились новые пятна или пузырьки? |
| vomiting_diarrhoea | child | Which of these do you have? You can choose more than one. | أيٌّ من هذه عندك؟ يمكنك اختيار أكثر من واحد. | Что из этого у тебя есть? Можно выбрать несколько. |
| vomiting_diarrhoea | options | kusma: I was sick (vomited); ishal: My poo is runny (diarrhoea); hicbiri: None of these | kusma: تقيأت؛ ishal: برازي سائل (إسهال)؛ hicbiri: لا شيء من هذه | kusma: Меня рвало; ishal: Жидкий стул (понос); hicbiri: Ничего из этого |
| child_fever_max | child | If your temperature was taken, what was the highest it reached? | إن قيست حرارتك، فكم كانت أعلى درجة؟ | Если тебе мерили температуру, какой была самая высокая? |
| antipyretic_given | child | During this illness, have you been given a medicine or syrup to bring your fever down? | خلال هذا المرض، هل أُعطيت دواءً أو شرابًا لخفض الحرارة؟ | Во время этой болезни тебе давали лекарство или сироп от температуры? |
| antipyretic_hours_ago | parent | How many hours ago did you last give the fever medicine? | قبل كم ساعة أعطيتم خافض الحرارة آخر مرة؟ | Сколько часов назад Вы в последний раз дали жаропонижающее? |
| antipyretic_hours_ago | child | How many hours ago were you last given the fever medicine? | قبل كم ساعة أُعطيت خافض الحرارة آخر مرة؟ | Сколько часов назад тебе в последний раз давали жаропонижающее? |
| child_vaccines | child | Have you had all your vaccines? | هل أخذت جميع لقاحاتك؟ | У тебя есть все прививки? |
| child_vaccines | options | tam: Yes, all of them; eksik: I'm missing some; bilmiyorum: I don't know | tam: نعم، كلها؛ eksik: ينقصني بعضها؛ bilmiyorum: لا أعرف | tam: Да, все; eksik: Некоторых нет; bilmiyorum: Не знаю |

## §3 Revision 31 lines (#307): `content/packs/i18n/<lang>/*.yaml`

Signed Turkish: owner decision 134 (2026-12-22). The PR carries these en/ar/ru words as AI drafts, "native
review pending", inside translation files that keep their earlier `signoff`: they need this sign-off before
the PR ships them. Exact text as in the PR (head of `claude/release-gaps`).

#### English (en), 34 lines

| Pack | Key | Draft |
| --- | --- | --- |
| `common` | `items.allergies.why` | We ask so that you are not given a medicine or food that could harm you. |
| `common_cocuk` | `items.child_dehydration.label` | Weeing much less than usual |
| `common_cocuk` | `items.child_dehydration.text` | Is your child weeing much less than usual? |
| `common_cocuk` | `items.child_dry_mouth.label` | Signs of not having enough fluid |
| `common_cocuk` | `items.child_dry_mouth.text` | Is your child's mouth very dry, or are there no tears when they cry? |
| `common_cocuk` | `items.child_dry_mouth.why` | We ask this about every child, so that we do not miss anything urgent. |
| `common_cocuk` | `items.red_core_anything_else.label` | Added by the patient |
| `common_cocuk` | `items.red_core_anything_else.text` | Is there anything else you would like to add about the patient? |
| `dahiliye` | `items.fever_present.proxy` | Does the patient have a fever, or have they had one in the last few days? |
| `enfeksiyon_hastaliklari` | `items.fever_present.proxy` | Does the patient have a fever, or have they had one in the last few days? |
| `fiziksel_tip_rehabilitasyon` | `modules.back_pain` | Lower back pain |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.label` | New bladder or bowel control problem with back pain |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.text` | Along with your back pain, have you started having new trouble holding in urine or stool? |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.clarify` | Since your back pain started, have you had trouble holding it in when you need the toilet? |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.simple` | Together with your back pain, has a new problem started with holding in your wee or your poo? |
| `fiziksel_tip_rehabilitasyon` | `items.saddle_anaesthesia.label` | Numbness in the saddle area |
| `fiziksel_tip_rehabilitasyon` | `items.saddle_anaesthesia.text` | Is there new numbness between your legs or in the area you sit on? |
| `fiziksel_tip_rehabilitasyon` | `items.leg_weakness.label` | Leg weakness |
| `fiziksel_tip_rehabilitasyon` | `items.leg_weakness.text` | Do you have weakness in your legs? |
| `fiziksel_tip_rehabilitasyon` | `items.leg_numbness.label` | Numbness in the legs or feet |
| `fiziksel_tip_rehabilitasyon` | `items.leg_numbness.text` | Do you have numbness in your legs or feet? |
| `fiziksel_tip_rehabilitasyon` | `red_scripts.s_red_ftr` | A staff member has been informed. Someone will come to you straight away. Please sit and rest in the meantime. |
| `pediatri` | `modules.child_belly` | Tummy pain |
| `pediatri` | `items.child_belly_pain.label` | Tummy pain |
| `pediatri` | `items.child_belly_pain.text` | Does your child have a tummy ache? |
| `pediatri` | `items.child_bilious_vomit.label` | Green vomit |
| `pediatri` | `items.child_bilious_vomit.text` | Has your child vomited something green? |
| `pediatri` | `items.child_stool_blood.label` | Blood in the poo or jet-black poo |
| `pediatri` | `items.child_stool_blood.text` | Have you seen blood or a jet-black colour in your child's poo? |
| `pediatri` | `items.child_belly_distension.label` | Clearly swollen tummy |
| `pediatri` | `items.child_belly_distension.text` | Is your child's tummy clearly swollen or tight? |
| `pediatri` | `items.child_pain_migration.label` | Pain that moved from the belly button to the lower right |
| `pediatri` | `items.child_pain_migration.text` | Did your child's pain start around the belly button and then move to the lower right side? |
| `uroloji` | `items.fever_present.proxy` | Does the patient have a fever, or have they had one in the last few days? |

#### العربية (ar), 34 lines

| Pack | Key | Draft |
| --- | --- | --- |
| `common` | `items.allergies.why` | نسأل حتى لا يُعطى لكم دواء أو طعام قد يضركم. |
| `common_cocuk` | `items.child_dehydration.label` | يتبول أقل بكثير من المعتاد |
| `common_cocuk` | `items.child_dehydration.text` | هل يتبول طفلكم أقل بكثير من المعتاد؟ |
| `common_cocuk` | `items.child_dry_mouth.label` | علامات نقص السوائل |
| `common_cocuk` | `items.child_dry_mouth.text` | هل فم طفلكم جاف جدًا، أو لا تنزل دموعه عند البكاء؟ |
| `common_cocuk` | `items.child_dry_mouth.why` | نطرح هذا السؤال عن كل طفل، حتى لا يفوتنا أي أمر عاجل. |
| `common_cocuk` | `items.red_core_anything_else.label` | ما أضافه المريض |
| `common_cocuk` | `items.red_core_anything_else.text` | هل هناك أي شيء آخر تودّون إضافته عن المريض؟ |
| `dahiliye` | `items.fever_present.proxy` | هل لدى المريض حمّى، أو أُصيب بها في الأيام الأخيرة؟ |
| `enfeksiyon_hastaliklari` | `items.fever_present.proxy` | هل لدى المريض حمّى، أو أُصيب بها في الأيام الأخيرة؟ |
| `fiziksel_tip_rehabilitasyon` | `modules.back_pain` | ألم أسفل الظهر |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.label` | مشكلة جديدة في التحكم بالبول أو البراز مع ألم الظهر |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.text` | مع ألم الظهر، هل بدأت لديكم مشكلة جديدة في التحكم بالبول أو البراز؟ |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.clarify` | منذ أن بدأ ألم الظهر، هل وجدتم صعوبة في حبس البول أو البراز؟ |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.simple` | مع ألم الظهر، هل بدأت مشكلة جديدة في حبس البول أو البراز؟ |
| `fiziksel_tip_rehabilitasyon` | `items.saddle_anaesthesia.label` | خدر في منطقة العجان |
| `fiziksel_tip_rehabilitasyon` | `items.saddle_anaesthesia.text` | هل يوجد خدر جديد بين الفخذين أو في المنطقة التي تجلسون عليها؟ |
| `fiziksel_tip_rehabilitasyon` | `items.leg_weakness.label` | ضعف في الساق |
| `fiziksel_tip_rehabilitasyon` | `items.leg_weakness.text` | هل تشعرون بضعف في ساقيكم؟ |
| `fiziksel_tip_rehabilitasyon` | `items.leg_numbness.label` | خدر في الساق أو القدم |
| `fiziksel_tip_rehabilitasyon` | `items.leg_numbness.text` | هل تشعرون بخدر في ساقيكم أو قدميكم؟ |
| `fiziksel_tip_rehabilitasyon` | `red_scripts.s_red_ftr` | تم إبلاغ أحد الموظفين. سيأتي إليكم أحد على الفور. يُرجى الجلوس والاستراحة في هذه الأثناء. |
| `pediatri` | `modules.child_belly` | ألم البطن |
| `pediatri` | `items.child_belly_pain.label` | ألم البطن |
| `pediatri` | `items.child_belly_pain.text` | هل يشعر طفلكم بألم في بطنه؟ |
| `pediatri` | `items.child_bilious_vomit.label` | قيء أخضر |
| `pediatri` | `items.child_bilious_vomit.text` | هل تقيأ طفلكم شيئًا أخضر اللون؟ |
| `pediatri` | `items.child_stool_blood.label` | دم في البراز أو براز أسود قاتم |
| `pediatri` | `items.child_stool_blood.text` | هل رأيتم دمًا أو لونًا أسود قاتمًا في براز طفلكم؟ |
| `pediatri` | `items.child_belly_distension.label` | انتفاخ واضح في البطن |
| `pediatri` | `items.child_belly_distension.text` | هل بطن طفلكم منتفخ أو مشدود بشكل واضح؟ |
| `pediatri` | `items.child_pain_migration.label` | ألم انتقل من حول السرة إلى أسفل اليمين |
| `pediatri` | `items.child_pain_migration.text` | هل بدأ ألم طفلكم حول السرة ثم انتقل إلى الجهة اليمنى السفلى؟ |
| `uroloji` | `items.fever_present.proxy` | هل لدى المريض حمّى، أو أُصيب بها في الأيام الأخيرة؟ |

#### Русский (ru), 34 lines

| Pack | Key | Draft |
| --- | --- | --- |
| `common` | `items.allergies.why` | Мы спрашиваем, чтобы Вам не дали лекарство или еду, которые могут Вам навредить. |
| `common_cocuk` | `items.child_dehydration.label` | Мочится намного реже обычного |
| `common_cocuk` | `items.child_dehydration.text` | Ребёнок мочится намного реже обычного? |
| `common_cocuk` | `items.child_dry_mouth.label` | Признаки нехватки жидкости |
| `common_cocuk` | `items.child_dry_mouth.text` | У ребёнка очень сухой рот, или нет слёз, когда он плачет? |
| `common_cocuk` | `items.child_dry_mouth.why` | Мы задаём этот вопрос о каждом ребёнке, чтобы не пропустить ничего срочного. |
| `common_cocuk` | `items.red_core_anything_else.label` | Дополнение пациента |
| `common_cocuk` | `items.red_core_anything_else.text` | Хотите ли Вы добавить что-нибудь ещё о пациенте? |
| `dahiliye` | `items.fever_present.proxy` | Есть ли у пациента температура, или была ли она в последние дни? |
| `enfeksiyon_hastaliklari` | `items.fever_present.proxy` | Есть ли у пациента температура, или была ли она в последние дни? |
| `fiziksel_tip_rehabilitasyon` | `modules.back_pain` | Боль в пояснице |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.label` | Новые проблемы с удержанием мочи или стула при боли в пояснице |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.text` | Вместе с болью в пояснице появились новые трудности с удержанием мочи или стула? |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.clarify` | С тех пор как началась боль в пояснице, Вам бывало трудно терпеть, когда нужно в туалет? |
| `fiziksel_tip_rehabilitasyon` | `items.bladder_bowel_change.simple` | Вместе с болью в спине появилась ли новая проблема с удержанием мочи или кала? |
| `fiziksel_tip_rehabilitasyon` | `items.saddle_anaesthesia.label` | Онемение в области промежности |
| `fiziksel_tip_rehabilitasyon` | `items.saddle_anaesthesia.text` | Есть ли новое онемение между ног или в области, на которой Вы сидите? |
| `fiziksel_tip_rehabilitasyon` | `items.leg_weakness.label` | Слабость в ногах |
| `fiziksel_tip_rehabilitasyon` | `items.leg_weakness.text` | Есть ли у Вас слабость в ногах? |
| `fiziksel_tip_rehabilitasyon` | `items.leg_numbness.label` | Онемение в ногах или стопах |
| `fiziksel_tip_rehabilitasyon` | `items.leg_numbness.text` | Есть ли у Вас онемение в ногах или стопах? |
| `fiziksel_tip_rehabilitasyon` | `red_scripts.s_red_ftr` | Сотруднику уже сообщили. К Вам сейчас же подойдут. А пока сядьте и отдохните. |
| `pediatri` | `modules.child_belly` | Боль в животе |
| `pediatri` | `items.child_belly_pain.label` | Боль в животе |
| `pediatri` | `items.child_belly_pain.text` | У ребёнка болит живот? |
| `pediatri` | `items.child_bilious_vomit.label` | Рвота зелёного цвета |
| `pediatri` | `items.child_bilious_vomit.text` | Была ли у ребёнка рвота зелёного цвета? |
| `pediatri` | `items.child_stool_blood.label` | Кровь в кале или чёрный кал |
| `pediatri` | `items.child_stool_blood.text` | Видели ли Вы кровь или угольно-чёрный цвет в кале ребёнка? |
| `pediatri` | `items.child_belly_distension.label` | Заметное вздутие живота |
| `pediatri` | `items.child_belly_distension.text` | Живот у ребёнка заметно вздут или напряжён? |
| `pediatri` | `items.child_pain_migration.label` | Боль, перешедшая от пупка вправо вниз |
| `pediatri` | `items.child_pain_migration.text` | Боль у ребёнка началась около пупка, а потом перешла в правую нижнюю часть живота? |
| `uroloji` | `items.fever_present.proxy` | Есть ли у пациента температура, или была ли она в последние дни? |

## §4 Unit words with a number (ar, ru): a decision, then lines

A signed unit has one form per language (`unit` in the pack translation), so the read-back says
"Дней с начала: 2 дней" (Russian wants "2 дня") and "الأيام منذ البداية: 2 يوم" (Arabic wants "يومان" /
"2 أيام"). English and Turkish need no change. To fix it, the owner chooses: (a) plural forms per unit
(Russian one/few/many, Arabic one/two/few/many), signed per unit, picked by the number (a code change after the
words are signed); or (b) keep the one form. No new words are listed until (a) is chosen.

## §5 Booth UI groups still marked DRAFT (not clinical, shipped as drafts today)

`apps/patient-web/src/i18n/{en,ar,ru}.ts`: the live panel's change marks, `speechRate`, `intro`, `child`
(RB-47, "needs native and clinician review"), `stage` (the stage view) and RB-67 `heardCheck`; #260 adds
`textSize.both` (the row label, −, + and three stop names: 6 strings per language). These keep their drafts
until a native reviewer signs them; the Turkish sources are signed.
