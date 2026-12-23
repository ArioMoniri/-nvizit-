# Vela's introduction (PR 354): signed, owner decision 162

Status: **SIGNED** (owner decision 162, 2026-12-23, clinician role), as drafted on the sign-off list, item 3.
Turkish (formal "siz") as approved; English, Arabic (formal plural, أنتم) and Russian (formal «Вы») on the
AI-draft basis of decision 144 ("AI translation, to be reviewed by a native speaker",
`review: ai_draft_native_review_pending`).

The line is the booth phrase `vela_intro` (`content/phrases/ui_phrases_*.yaml`, a template; recorded in
`content/phrases/SIGNOFF.md`, 2026-12-23 row) and the same text in the booth's dictionary (`chat.phrases`).
`{name}` is the `vela.name` setting. Vela says it herself, live, with the on-prem voice (`speaker: vela`),
right after the host's intro line that names the colleague (else at the end of the opening), while her
sound-wave badge is up; she is never shown. Until this sign-off the phrase was empty and Vela was not named.

| Language | Text |
| --- | --- |
| tr | Ben de {name}. Beni ekranda görmezsiniz, yalnızca sesimi duyarsınız: önceden hazırlanmamış bir soru olduğunda onu ben sorarım. |
| en | And I am {name}. You will not see me on the screen, only hear my voice: when a question comes up that was not prepared in advance, I am the one who asks it. |
| ar | وأنا {name}. لن تروني على الشاشة، بل ستسمعون صوتي فقط: وإذا طُرح سؤال لم يُعَدّ مسبقًا فأنا من يطرحه عليكم. |
| ru | А я — {name}. Вы не увидите меня на экране, только услышите мой голос: если возникнет вопрос, не подготовленный заранее, его задам я. |

Pinned in `packages/protocols/tests/test_signoff_162_vela.py` and `apps/patient-web/tests/unit/cast.test.tsx`;
another wording leaves the translations stale and the api refuses them.
