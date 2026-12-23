# T.C. and microphone lines of the booth (PR 363): signed, owner decision 162

Status: **SIGNED** (owner decision 162, 2026-12-23, clinician role), as drafted on the sign-off list, item 1.
Turkish as approved (formal "siz"); English, Arabic and Russian on the AI-draft basis of decision 144 ("AI
translation, to be reviewed by a native speaker", `review: ai_draft_native_review_pending`), the Arabic in the
formal plural address (decision 157).

The lines are the `boothErrors` block of `apps/patient-web/src/i18n/{tr,en,ar,ru}.ts`, shown on the stage by
`stage/TcNotice.tsx` (the T.C. entry, the lookup and the session start, `stage/tcErrors.ts`) and
`stage/MicNotice.tsx` (the microphone faults, `hooks/useStt.ts` `MicFault`). They are shown on screen only:
neither Viva nor Vela says them. `{n}` is the number of digits typed, `{s}` the seconds of the api's
`Retry-After`.

## Signed lines (45 per language)

| Key | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `tc.short.title` | Numara eksik | Number incomplete | الرقم غير مكتمل | Номер неполный |
| `tc.short.body` | 11 hanenin {n} tanesini girdiniz; kalan haneleri tuşlayın. | You have entered {n} of 11 digits; enter the remaining digits. | أدخلتم {n} من 11 رقمًا؛ أدخلوا الأرقام المتبقية. | Вы ввели {n} из 11 цифр; введите оставшиеся цифры. |
| `tc.checksum.title` | Numara hatalı görünüyor | This number looks wrong | يبدو أن الرقم غير صحيح | Номер, похоже, неверный |
| `tc.checksum.body` | Kimlik kartınıza bakarak numarayı kontrol edin ve düzeltin. | Check the number on your ID card and correct it. | تحقَّقوا من الرقم في بطاقة هويتكم وصحِّحوه. | Сверьте номер с удостоверением личности и исправьте его. |
| `tc.notFound.title` | Bugün için randevu bulunamadı | No appointment found for today | لم نجد موعدًا لليوم | Запись на сегодня не найдена |
| `tc.notFound.body` | Numaranızı kontrol edin; doğruysa görevliye başvurun. | Check your number; if it is correct, please ask a staff member. | تحقَّقوا من رقمكم؛ وإن كان صحيحًا فيُرجى مراجعة أحد الموظفين. | Проверьте номер; если он верный, обратитесь к сотруднику. |
| `tc.rateLimited.title` | Lütfen biraz bekleyin | Please wait a moment | يُرجى الانتظار قليلًا | Пожалуйста, подождите |
| `tc.rateLimited.body` | Kısa sürede çok deneme yapıldı; {s} saniye sonra yeniden deneyebilirsiniz. | There were too many attempts in a short time; you can try again in {s} seconds. | جرت محاولات كثيرة في وقت قصير؛ يمكنكم المحاولة مجددًا بعد {s} ثانية. | Слишком много попыток за короткое время; повторить можно через {s} с. |
| `tc.network.title` | Bağlantı kurulamadı | Could not connect | تعذَّر الاتصال | Не удалось подключиться |
| `tc.network.body` | Lütfen tekrar deneyin; sorun sürerse görevliye başvurun. | Please try again; if the problem continues, ask a staff member. | يُرجى المحاولة مجددًا؛ وإن استمرت المشكلة فراجعوا أحد الموظفين. | Попробуйте ещё раз; если проблема не исчезнет, обратитесь к сотруднику. |
| `tc.server.title` | Randevunuza şu anda bakılamıyor | Your appointment cannot be checked right now | لا يمكن التحقق من موعدكم الآن | Сейчас не удаётся проверить вашу запись |
| `tc.server.body` | Birazdan tekrar deneyin; sorun sürerse görevliye başvurun. | Try again in a moment; if the problem continues, ask a staff member. | حاولوا مجددًا بعد قليل؛ وإن استمرت المشكلة فراجعوا أحد الموظفين. | Попробуйте чуть позже; если проблема не исчезнет, обратитесь к сотруднику. |
| `tc.kiosk.title` | Bu ekran şu anda kullanılamıyor | This screen is not available right now | هذه الشاشة غير متاحة الآن | Этот экран сейчас недоступен |
| `tc.kiosk.body` | Lütfen görevliye başvurun. | Please ask a staff member. | يُرجى مراجعة أحد الموظفين. | Пожалуйста, обратитесь к сотруднику. |
| `tc.expired.title` | Süre doldu | Time ran out | انتهى الوقت | Время истекло |
| `tc.expired.body` | Güvenliğiniz için numaranızı yeniden tuşlayın. | For your security, enter your number again. | حفاظًا على أمانكم، أدخلوا رقمكم مرة أخرى. | В целях безопасности введите номер ещё раз. |
| `tc.gone.title` | Randevu artık görünmüyor | The appointment is no longer shown | لم يعد الموعد ظاهرًا | Запись больше не отображается |
| `tc.gone.body` | Numaranızı yeniden tuşlayın; sorun sürerse görevliye başvurun. | Enter your number again; if the problem continues, ask a staff member. | أدخلوا رقمكم مرة أخرى؛ وإن استمرت المشكلة فراجعوا أحد الموظفين. | Введите номер ещё раз; если проблема не исчезнет, обратитесь к сотруднику. |
| `tc.department.title` | Bu randevu için burada ön görüşme yapılamıyor | A pre-visit interview is not available here for this appointment | لا تتوفر هنا مقابلة ما قبل الزيارة لهذا الموعد | Для этой записи предварительная беседа здесь недоступна |
| `tc.department.body` | Lütfen görevliye başvurun. | Please ask a staff member. | يُرجى مراجعة أحد الموظفين. | Пожалуйста, обратитесь к сотруднику. |
| `tc.elsewhere.title` | Bu randevu için başka bir ekranda görüşme sürüyor | An interview for this appointment is already open on another screen | توجد مقابلة لهذا الموعد مفتوحة على شاشة أخرى | Беседа по этой записи уже идёт на другом экране |
| `tc.elsewhere.body` | Lütfen görevliye başvurun. | Please ask a staff member. | يُرجى مراجعة أحد الموظفين. | Пожалуйста, обратитесь к сотруднику. |
| `tc.startFailed.title` | Görüşme başlatılamadı | The interview could not start | تعذَّر بدء المقابلة | Не удалось начать беседу |
| `tc.startFailed.body` | Lütfen tekrar deneyin; sorun sürerse görevliye başvurun. | Please try again; if the problem continues, ask a staff member. | يُرجى المحاولة مجددًا؛ وإن استمرت المشكلة فراجعوا أحد الموظفين. | Попробуйте ещё раз; если проблема не исчезнет, обратитесь к сотруднику. |
| `tc.notFoundHint` | Çocuğunuz için geldiyseniz çocuğunuzun T.C. kimlik numarasını tuşlayın. | If you came for your child, enter your child's T.C. identity number. | إذا جئتم من أجل طفلكم، فأدخلوا رقم الهوية التركية (T.C.) الخاص بطفلكم. | Если вы пришли с ребёнком, введите номер T.C. ребёнка. |
| `tc.rateLimitedNow` | Şimdi yeniden deneyebilirsiniz. | You can try again now. | يمكنكم المحاولة مجددًا الآن. | Теперь можно повторить. |
| `tc.childFound` | Bu randevu bir çocuk adına. | This appointment is for a child. | هذا الموعد باسم طفل. | Эта запись на имя ребёнка. |
| `tc.childMine` | Evet, bu randevu için geldik | Yes, we came for this appointment | نعم، جئنا من أجل هذا الموعد | Да, мы пришли на эту запись |
| `tc.childNotMine` | Bu randevu bizim değil | This is not our appointment | هذا ليس موعدنا | Это не наша запись |
| `tc.fix` | Numarayı düzelt | Correct the number | تصحيح الرقم | Исправить номер |
| `tc.retry` | Tekrar dene | Try again | المحاولة مجددًا | Повторить |
| `tc.clear` | Baştan yaz | Start over | البدء من جديد | Начать заново |
| `tc.again` | Numarayı yeniden tuşla | Enter the number again | إدخال الرقم مجددًا | Ввести номер заново |
| `mic.denied.title` | Mikrofon izni yok | No microphone permission | لا يوجد إذن باستخدام الميكروفون | Нет разрешения на микрофон |
| `mic.denied.body` | Yanıtınızı yazabilirsiniz; sesli yanıt için görevliye başvurun. | You can type your answer; for spoken answers, please ask a staff member. | يمكنكم كتابة إجابتكم؛ وللإجابة بالصوت يُرجى مراجعة أحد الموظفين. | Вы можете написать ответ; для ответа голосом обратитесь к сотруднику. |
| `mic.noDevice.title` | Mikrofon bulunamadı | No microphone found | لم يُعثَر على ميكروفون | Микрофон не найден |
| `mic.noDevice.body` | Yanıtınızı yazabilirsiniz; sesli yanıt için görevliye başvurun. | You can type your answer; for spoken answers, please ask a staff member. | يمكنكم كتابة إجابتكم؛ وللإجابة بالصوت يُرجى مراجعة أحد الموظفين. | Вы можете написать ответ; для ответа голосом обратитесь к сотруднику. |
| `mic.busy.title` | Mikrofon başka bir uygulamada kullanılıyor | The microphone is in use by another app | الميكروفون مستخدَم في تطبيق آخر | Микрофон занят другим приложением |
| `mic.busy.body` | Tekrar deneyin ya da yanıtınızı yazın. | Try again or type your answer. | حاولوا مجددًا أو اكتبوا إجابتكم. | Попробуйте ещё раз или напишите ответ. |
| `mic.consent.title` | Sesli yanıt için onayınız yok | No consent for spoken answers | لا توجد موافقتكم على الإجابة بالصوت | Нет вашего согласия на ответы голосом |
| `mic.consent.body` | Yanıtınızı yazarak verebilirsiniz. | You can give your answer by typing. | يمكنكم تقديم إجابتكم كتابةً. | Вы можете дать ответ письменно. |
| `mic.relay.title` | Ses tanıma şu anda çalışmıyor | Speech recognition is not working right now | التعرّف على الكلام لا يعمل الآن | Распознавание речи сейчас не работает |
| `mic.relay.body` | Tekrar deneyin ya da yanıtınızı yazın. | Try again or type your answer. | حاولوا مجددًا أو اكتبوا إجابتكم. | Попробуйте ещё раз или напишите ответ. |
| `mic.type` | Yazarak yanıtla | Type my answer | كتابة الإجابة | Написать ответ |
| `mic.retry` | Tekrar dene | Try again | المحاولة مجددًا | Повторить |

Pinned in `tests/unit/tcErrors.test.tsx` ("signed under owner decision 162 and shown"): the sha256 of the 45
lines of each language, as `JSON.stringify` of `[key, text]` pairs in the order above (a template with its slot as
`{n}` / `{s}`):

| Language | sha256 |
| --- | --- |
| tr | `c19e5dfc81c3ca5d25fa381ff8d69a153b1b09b042af388d5de9a2c87955f946` |
| en | `fe1a3bb22438956a66d3d2d6f5462d77498d68a59960befa8a6b149003448ba8` |
| ar | `a0879b3a677bfd7a8a0acf197506ee9e684507004e1c33b0e7d1c11735f70b29` |
| ru | `ea270fafab956768aa85288307d5b2393de2b5bc350fca8e715b02f559dd73ca` |

A changed signed text changes its hash and fails that test: a new wording needs a new decision.

## Signed by owner decision 166: the two lines beyond the list

Two lines of the same block were not on the list decision 162 signed (the no-speech notice, and the screen
reader's sentence on the kept number's last two digits). Until they were signed the booth did not show them.
Owner decision 166 (2026-12-23) signed them as shipped, with one change: the Russian title capitalises the polite
"Вас" ("Я Вас не слышу"). en/ar/ru on the AI-draft basis of decision 144. The no-speech notice comes up after
15 s of listening with no voice, with typing offered; the screen reader's name of the kept number ends with the
last-two-digits sentence. Every line is now in `BOOTH_ERRORS_SIGNED` (`stage/tcErrors.ts`) with its decision; a
line not there is never shown.

| Key | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `tc.masked` | Girdiğiniz numaranın son iki hanesi: {a} {b} | The last two digits you entered: {a} {b} | آخر رقمين أدخلتموهما: {a} {b} | Последние две введённые цифры: {a} {b} |
| `mic.noSpeech.title` | Sesinizi duyamıyorum | I cannot hear you | لا أسمع صوتكم | Я Вас не слышу |
| `mic.noSpeech.body` | Mikrofona yakın konuşun ya da yanıtınızı yazın. | Speak closer to the microphone or type your answer. | تحدَّثوا بالقرب من الميكروفون أو اكتبوا إجابتكم. | Говорите ближе к микрофону или напишите ответ. |

Pinned in `tests/unit/tcErrors.test.tsx` (sha256 of `[["tc.masked", …], ["mic.noSpeech.title", …],
["mic.noSpeech.body", …]]`, slots as `{a}` / `{b}`):

| Language | sha256 |
| --- | --- |
| tr | `cf266ab03941d2b0e52b4025e56c20232d29927a5c58e0403be43b15e7dfe95e` |
| en | `352e05fd65b0b7a297e74f4f8a97056e6fda56edfb578a71c4208b2e8cacd88e` |
| ar | `5a5b193edded805eac446f981fe2f710baee930754f9c620adaeede5410533ef` |
| ru | `414fb6a3812d85f06e15bd3798a66d60c9aee9ae060ed5424883b73c41472f41` |
