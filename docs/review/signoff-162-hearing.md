# Hearing lines of the booth (PR 353): signed, owner decision 162

Status: **SIGNED** (owner decision 162, 2026-12-23, clinician role), as drafted on the sign-off list, item 2.
Turkish as approved (formal "siz"); English, Arabic and Russian on the AI-draft basis of decision 144 ("AI
translation, to be reviewed by a native speaker", `review: ai_draft_native_review_pending`), the Arabic in the
formal plural address.

The booth setting `hearing.prompts` (Settings › Voice) is now **on at install** (registry default `true`,
`docs/contracts/onprem-v1.md`); the pod may still turn it off. The voice meter itself has no words and is
always shown.

## Viva's lines (spoken)

Phrase ids of `content/phrases` (recorded in `content/phrases/SIGNOFF.md`, 2026-12-23 row), and of the
booth's dictionary (`chat.phrases`). Viva says one over the open question, with a short lean toward the patient,
at most once per question and 15 s apart; the poorly heard words are dropped. Spoken by live speech (no clip yet:
the Turkish phrases keep `review: pending` for the clip gate until clips are rendered).

| id | when | tr | en | ar | ru |
| --- | --- | --- | --- | --- | --- |
| `hearing_far` | voice too quiet or too far (`distance: far`, a voice that keeps dropping out, or a far voice the relay heard nothing of) | Sizi tam duyamadım, biraz daha yakından konuşur musunuz? | I could not quite hear you. Could you speak a little closer, please? | لم أسمعكم جيدًا. هل يمكنكم التحدث من مسافة أقرب قليلًا؟ | Я Вас не совсем расслышала. Не могли бы Вы говорить немного ближе? |
| `hearing_close` | voice too loud or clipped (`distance: close`) | Sesiniz biraz yüksek geliyor, biraz daha geriden konuşur musunuz? | Your voice is coming through a little loud. Could you speak from a little further back, please? | صوتكم يصل مرتفعًا قليلًا. هل يمكنكم التحدث من مسافة أبعد قليلًا؟ | Ваш голос звучит немного громко. Не могли бы Вы говорить чуть дальше от микрофона? |
| `hearing_noisy` | distance fine, room loud (`reason: noisy`) | Ortam biraz gürültülü. Biraz daha yakından konuşur musunuz? | It is a little noisy here. Could you speak a little closer, please? | المكان مزعج قليلًا. هل يمكنكم التحدث من مسافة أقرب قليلًا؟ | Здесь немного шумно. Не могли бы Вы говорить немного ближе? |
| `hearing_unclear` | heard well, words uncertain (`reason: low_confidence`) | Sizi tam anlayamadım, bir kez daha söyler misiniz? | I did not quite understand you. Could you say that once more, please? | لم أفهمكم تمامًا. هل يمكنكم قول ذلك مرة أخرى؟ | Я Вас не совсем поняла. Не могли бы Вы повторить ещё раз? |

## The hint and the meter's names (on screen only)

Keys of `stage.hearing` in `apps/patient-web/src/i18n/{tr,en,ar,ru}.ts`; pinned by hash per language in
`apps/patient-web/tests/unit/hearing.test.ts`.

| key | when | tr | en | ar | ru |
| --- | --- | --- | --- | --- | --- |
| `stage.hearing.far` | distance hint: too far | Biraz yaklaşın | Come a little closer | اقتربوا قليلًا | Подойдите немного ближе |
| `stage.hearing.close` | distance hint: too close | Biraz uzaklaşın | Move back a little | ابتعدوا قليلًا | Отодвиньтесь немного |
| `stage.hearing.meter` | screen-reader name of the meter dot before the first answer | Ses düzeyi | Voice level | مستوى الصوت | Уровень голоса |
| `stage.hearing.qualityGood` | screen-reader name of the green dot | Ses kalitesi iyi | Sound quality good | جودة الصوت جيدة | Качество звука хорошее |
| `stage.hearing.qualityPoor` | screen-reader name of the amber dot | Ses kalitesi düşük | Sound quality low | جودة الصوت منخفضة | Качество звука низкое |

## Still to make

Two short clips of Viva (no video spend yet; until then about 2 s of her `lookback` pose stands in), listed in
`docs/speech-adapters.md`, "Hearing": `lean_in.mp4` and `cup_ear.mp4`.
