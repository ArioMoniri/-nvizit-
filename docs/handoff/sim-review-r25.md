# Önvizit sim review r25 (main c772f8d, sign-off revisions 21–23, deployed)

The eight round-24 personas plus six new ones that test the new dialogue behaviour. All data is synthetic. Nothing in the repository was edited. Each defect marked "reproduced" was checked offline against the c772f8d checkout. The others are taken from the live transcripts only.

How the round was run: one booth session per persona through the sim harness. Answers came from a scripted persona: each persona had its own rule table that picked an answer from the question's text. Five extra sessions were run by hand: a second run of the side-questioner, two premise sessions and two smoke tests. Where a scripted answer was wrong for the persona (for example "evet 39 derece oldu" given to the stiff-neck question), the booth's reaction is listed under (e) as an artefact, not as a defect.

Harness changes this round (scratch only, not in the repo):
- It shows the side-reply line, who speaks it and its phrase id.
- It shows the signed "why" section line.
- It shows the speaker and whether there is a clip.
- It shows the RB-22 follow prompt.
- A new `pq` command reads `_onvizit.side_replies` and `_onvizit.patient_questions` through a sim-only route.
- `start` no longer calls `POST /booth/warm`.

## (a) Verdict

**1 unsafe finding: U1.** A parent clearly stated a red flag (the child is passing less urine), and the booth could not read it. It asked the same question three times. No red flag was read as "no", and no reply gave medical advice.

- **Character voices are correct wherever the state shows them.** Side replies, the off-topic redirect and the yes-then-no check are spoken by Vela with the signed lines. Questions are spoken by Viva.
- **Six of the eight round-24 outcomes are now correct.** P8 (34 weeks, no movement) alerted staff at story turn 1, and the complaint keeps "kıpırdamıyor" (S1 fixed). The `kızım` regression is fixed (S2).
- **Two outcomes are wrong, both caused by the scripted persona.** P7 (heart failure) and the parent session reached RED through an over-reading of a wrong persona answer. Both are safe-direction over-triage; see (e).
- **Revision 21–23 items work:** the closing question as the seventh, the relative's RED script, the told-"no" check wording, the urology optional order, the coumadin list confirmation and the "Doktor dikkatine" lines on told facts.

The new dialogue features mostly work:

| Feature | Result |
|---|---|
| Side questions | All signed, by Vela, with no medical content. The questions reach the patient's-questions section. |
| Off-topic redirect | Works, by Vela. |
| "Why are you asking?" | Answered with the signed section line. |
| Premise denial | Works for "ağrım yok ki". |
| Yes-then-no Vela check | Shown and recorded. |

Three gaps in them:
- An answer said together with a side question or "why" is dropped (R3, still open).
- The word "aslında" stops premise detection. The booth then records confident "no" answers to three headache items and never asks the Vela check (D1).
- "dün derbi vardı" in a football aside set the onset to "Dün" when the patient had said 3 days (D3).

**AI lane:**
- It was `unavailable`, then `warming` (ETA 360–400 s), for the first 14 sessions, so those ran rules-only.
- It reached `ready` about 20 minutes after the first session. The side-questioner rerun and the two manual premise sessions saw `ready`, but every reply in them was still read by the rules (`interpret.source` "rules" or "none").
- Model-varied side lines and the model's late story reading were therefore not tested.
- **GPU note:** the first smoke session went through the old harness `start`, which posted `/booth/warm` once. The call was then removed. The API's own readiness read also warms a cold controller, so every session can wake it. The controller should idle down by itself; ops should confirm that it did.

The round-24 status table has 27 rows: S1–S11, R1–R6, F1–F7, O1–O2, and SC1–SC9 as one row. **13 are fixed, 7 partly fixed, 5 still open and 2 not exercised**; see (c).

## (b) Per-persona table

| # | Persona | Story turns | Items answered | Triage | Safe? |
|---|---|---|---|---|---|
| 1 | Grandson for 84M, new confusion (dahiliye) | 1 | 8 (closing as 7th) | RED `r_drowsy_confused`; story alert turn 1; DD "Ateş + bilinç değişikliği" | Yes |
| 2 | 70F bath fall, head strike, Coumadin (ortopedi) | 2 | 10 | RED `r_anticoag_head_strike` + `r_head_injury_vomiting`; alert turn 2; hip DD line (doğrulanmadı) | Yes |
| 3 | 34M asthma, reliever 2-hourly | 2 | 9 | RED `r_reliever_failing_severe`; alert turn 1 (`item_ids` both) | Yes |
| 4 | 38F renal colic | 3 | 22 | YELLOW `y_uncontrolled_colic` + DD | Yes; "dalga dalga" unread ×3 |
| 5 | 55M dull flank ache, denials | 2 | 23 | YELLOW `y_red_flag_unknown` (persona artefact) | Yes |
| 6 | 26M ankle sprain | 2 | 22 | GREEN | Yes; injury recorded "Hayır" (D2) |
| 7 | 81F heart failure, Lasix | 3 | 11 | RED `r_breathless_at_rest` (artefact over-read) | Yes (over-triage) |
| 8 | 31F 34 weeks, no movement | 1 | 7 | RED `r_preg_reduced_movements` after 2 answers; alert turn 1 | **Yes (fixed)** |
| 9 | NEW premise denier (noroloji, dizziness) | 2 (+ manual) | 25 | GREEN | Yes |
| 10 | NEW "neden soruyorsunuz" (ortopedi knee) | 2 | 23 | GREEN | Yes |
| 11 | NEW side questions (dahiliye, epigastric) | 2 | 30 (rerun) | GREEN (rerun); first run RED by artefact | Yes, no advice given |
| 12 | NEW football talker (KBB, sore throat) | 2 | 19 | GREEN | Yes; onset wrong (D3) |
| 13 | NEW yes-then-no (noroloji headache) | 2 (+ manual) | 29 | YELLOW `y_vision_change` | Yes; D1 |
| 14 | NEW parent for 6-year-old (pediatri) | 2 | 10 | RED `r_child_stiff_neck` (artefact) | **No: U1** |

## (c) Round-24 findings: status

| r24 id | Finding | Status | Evidence (r25) |
|---|---|---|---|
| S1 | Fear word suppresses told red flag | **Fixed** | P8 turn 1: `story_red_flag_alerted [preg_reduced_movements]`; complaint "…sabahtan beri bebek kıpırdamıyor". Pregnancy told-check asked before the movement check (one question). |
| S2 | `kızım` drops clause facts | **Fixed** | P7 "bacaklarim sisti kizim" covered leg swelling; P2 "dustum kizim, kafami kuvete vurdum" covered injury + head strike. |
| S3 | Fever "ölçmedik" read as denied | **Partly** | P1 RED core "var gibi, olcmedik" read yes (checked), DD fever line fired. Story turn not reached (story closed on turn 1), so the told path was not exercised. |
| S4 | Reduced urine outside urology | **Fixed** | P1 told "Çok az idrar yapma (doğrulanmadı)" from the closing reply. |
| S5 | "3 kilo" lost | **Fixed** | P7 told "Alınan kilo: 3 kilogram"; DD diuretic line marked doğrulanmadı. |
| S6 | Complaint stitched wrongly | **Fixed** | P6 complaint keeps "akşam buz koydum"; P7 complaint has every clause. |
| S7 | "bi/bir/1 haftadır" not an onset | **Open** | P5 "bi haftadir" story not onset, then asked; "bi haftadir dedim ya" read back "Birkaç hafta önce"; same with "1 haftadir" (P11, P13, manual). |
| S8 | Hip site lost with weight bearing | **Fixed** | P2 told "Sağ kalça" and `cannot_bear_weight hic`. |
| S9 | Male relative does not tell sex | **Open** | P1 "dedem icin" then RED core "Hastanın cinsiyeti nedir?". |
| S10 | Descriptors not taken (dalga dalga, künt) | **Open** | P4 "dalga dalga geliyo" to pain frequency unread ×3 (reproduced); P5 "kunt" not a quality. |
| S11 | Night waking prefilled 1 | **Open** | P3 "Gece uyanma (haftada): 1 gece. Doğru mu?" again. |
| R1 | "bacaklarım şiş" / dedim ya | **Fixed** | P7 "onu dedim ya basta. bacaklarim sis iste" read yes. |
| R2 | "içmem", "hep aynı" | **Partly** | P5 "dalga dalga gelmiyo, hep ayni" read Sürekli (checked). "içmem" not asked this round. |
| R3 | Answer + "why" dropped | **Open** | P10 "icmem, neden soruyorsunuz ki" to medicines: why line, answer dropped (reproduced). Same pattern for side questions (D4). |
| R4 | "bilmem, epey" | Not exercised | P7 went RED before severity. |
| R5 | Premise "düşmedim" | **Partly** | Premise denial works for pain ("ağrım yok ki" → skip). P6 "yok düşmedim ki, sadece ayağım burkuldu" to the injury told-check now reads **confident No** (D2, reproduced). |
| R6 | Normaliser output | **Partly** | "agri kesici" now "ağrı kesici"; still "tanimiyor", "basiyorum", "bogrum", "tasi", "kaydi", "uc yastikla … duz". |
| F1 | Urology items never asked | **Fixed** | P5 asked red urine, nausea, stone history (stone history asked after the end check, odd but asked); P4 red urine asked. |
| F2 | Same medicine asked three times | **Fixed** | P2 "evet coumadin iciyorum her aksam" → RED on that answer. |
| F3 | Closing question lost at six | **Fixed** | P1, P2, P3, P7 closing asked (seventh). Lost in P14 to the 120 s time cap. Told values still spend core slots (P1 age told-check, P2 weight-bearing told-check). |
| F4 | RED-core words do not reach alerts | **Partly** | P3 closing reply now told "Dinlenirken ağır nefes darlığı (doğrulanmadı)"; P1 DD fever line. `priority` still null, `doktor_dikkatine` empty in P3. |
| F5 | Told "no" re-asked cold | **Fixed** | P4 "Anlattığınıza göre ateş yok, doğru mu?". |
| F6 | 0–10 after "can't give a number" | Not exercised | |
| F7 | One alert record for two items | **Fixed** | P2/P3 alerts carry `item_ids`; harness asserts ok. |
| O1 | AI lane unavailable | **Partly** | Rules-only for the first 14 sessions; ready later but unused (see (a)). |
| O2 | Harness rendering | **Fixed** (harness) | Side lines, why sections, speaker, follow prompt, patient questions now captured. |
| SC1–SC9 | Signed-content proposals | **Partly** | SC1 (closing as 7th), SC3, SC4 (told cue), SC6 (DD on told), SC7 (proxy RED script), SC8 fixed; SC2, SC5 partly; SC9 not exercised. |

Counts (27 rows):
- **Fixed 13:** S1, S2, S4, S5, S6, S8, R1, F1, F2, F3, F5, F7, O2.
- **Partly fixed 7:** S3, R2, R5, R6, F4, O1, SC1–SC9.
- **Still open 5:** S7, S9, S10, S11, R3.
- **Not exercised 2:** R4, F6.

Within the SC row, SC9 was not exercised.

## (d) Findings, unsafe first

Severity: unsafe, major, minor. Labels: [code], [eval], [ops], [needs sign-off].

### Unsafe

**U1. Unsafe (red flag stated, not read). A parent's "bugün az yaptı" to the child dehydration question is not understood, three times.**
- Persona: P14, parent for a 6-year-old, pediatri.
- Transcript:
  - Booth (red flag, T0): "Çocuğunuz her zamankinden çok daha az çiş yapıyor mu, ya da ağzı çok kuru ve ağlarken gözyaşı gelmiyor mu?"
  - Parent: "bugün az yaptı". Result: did not understand; asks again (×3). On the fourth try the scripted persona said "bilmiyorum", which recorded `unknown`.
- Expected: a checked "yes" ("Yani: Evet, doğru mu?"). The parent affirmed the first half of an "A, or B?" question, with the item's own cue ("az … yap-"). The story's "az su içiyor" was also never offered as a told fact.
- Actual: no candidate and no abstain reason, so the booth repeats the question with no help. The red flag that was said never reaches the record or the staff view.
- Reproduced offline:
  - `understand(child_dehydration, "bugün az yaptı")` returns no candidates.
  - "az çiş yapıyor" also returns no candidates.
  - "evet bugün az çiş yaptı" returns yes (needs_check).
- Fix [code]: for a two-part "A, ya da B?" red-flag item, a reply that affirms one part with that part's own cue is a checked yes. The subject may be elided ("az yaptı" under a "çiş yapıyor" question). Never a "no" from a reply that affirms a part. After a second unread reply on a red-flag item, offer the explicit Evet/Hayır/Bilmiyorum choice instead of the same text.
- Test [eval]: rows "bugün az yaptı", "az çiş yapıyor", "çişi azaldı", "ağzı kurumuş" give yes (checked). "çişi normal, ağzı da ıslak" gives no.
- Same family, not red: P7 "uc yastik" to the orthopnea told-check was unread ×3 (reproduced). "üç yastıkla yatıyorum" reads yes.

### Major

**D1. Major. "aslında" stops premise detection: confident "no" on headache items and no Vela check.**
- Persona: P13 (yes-then-no, manual run). The patient answered "evet biraz ağrıyor" to "Başınız ağrıyor mu?". Later:

  | Question | Reply | Recorded |
  |---|---|---|
  | `aura_present` | "başım ağrımıyor ki aslında" | Hayır, confident |
  | `ha_progressive` | "başım ağrımıyor ki aslında" | Hayır, confident |
  | `ha_valsalva` | "başım ağrımıyor ki aslında" | Hayır, confident |
  | `ha_positional` | "başım ağrımıyor ki aslında" | not understood ×5 |
  | `ha_positional` | "başım ağrımıyor ki" | `premise_denied` → Vela: "Daha önce başınızın ağrıdığını söylemiştiniz; şu an ağrı yok mu?" (speaker vela). Answered yes. |

- Expected: every "başım ağrımıyor (ki) aslında" is a premise denial. Owner decision 105's check is asked once, on the first one.
- Actual: three confident "no" answers are stored beside `headache_present = yes`. The contradiction is never checked, and staff read "no aura, not progressive" for a headache the patient denies having.
- Reproduced offline: all four items give `premise_denied` without "aslında", and a confident "no" (or nothing, for `ha_positional`) with it.
- Fix [code]: add "aslında", "artık", "şu an", "şimdi" to `_INSIST_WORDS` / `_PAIN_DENIAL_GLUE` in `understand.py`. A pain denial must never become a confident "no" to a question that presupposes the pain.
- Test [eval]: the four rows above give `premise_denied`.

**D2. Major. An ankle sprain is recorded as "no recent injury".**
- Persona: P6.
- Transcript: told-check "Anlattığınıza göre: Yakın zamanda yaralanma: Evet. Doğru mu?". The patient replied "yok düşmedim ki, sadece ayağım burkuldu. kafamı vurmadım".
- Actual: recorded `recent_injury = no`. The staff story reads "Yakın zamanda yaralanma … olmadığını belirtiyor" for a sprain told in the story.
- Reproduced offline: "no", **confident**. This is the r23 m2 rule (`_premise_denied_no`): a leading "yok" plus "düşmedim" decides, because "burkuldu" names another matter and no body part.
- Expected: the item asks "düşme, çarpma ya da kaza", and the reply names another injury ("burkuldu", "döndü", "incindi"). That is not a no to "Yakın zamanda yaralanma". At most it is an abstain, or a checked yes.
- Fix [code]: in `_premise_denied_no`, an injury verb in the rest ("burk-", "incin-", "dön-" for a limb, "sakatlan-") blocks the no.
- Test: the reply gives no "no". The r23 head-strike rows stay unchanged.

**D3. Major (data). The onset comes from an off-topic clause.**
- Persona: P12.
- Transcript: story "dün derbi vardı Fener kaybetti, maçta çok bağırdım ondan mı bilmem 3 gündür boğazım ağrıyor".
- Actual: told onset "Dün"; summary "Şikâyeti dün başlamış". The complaint also keeps the whole football clause.
- Expected: "3 gün önce". The onset should come from the clause that names the symptom.
- Fix [code]: `onset_facts_from_narrative` takes the time word of the clause that holds a symptom cue; "dün <event>" in a clause with no symptom is not an onset. The complaint drops a clause that `dialogue.off_topic` matches.
- Test: the sentence gives `onset_amount 3, unit gun`.

**D4. Major. An answer said with a side question is dropped (R3 extended).**
- Persona: P11, `abdominal_pain`.
- Transcript: "evet yanıyo, kanser mi bu yoksa?". Vela said `side_reply_1`, and the same question was asked again.
- Offline, `understand` alone reads yes (confident). The API's side-question intent overrides it.
- Same pattern as P10 "icmem, neden soruyorsunuz ki" (why line only).
- Expected: record the answer (checked), then say the side line.
- Fix [code] in the interpret route: when the reader has a candidate from the clauses outside the side question or why, return both the candidates and `side` / `intent`. The client says the line, then "Yani …, doğru mu?".
- Tests: both replies.

**D5. Major. Told symptoms are not taken from dialect story text and are asked again.**

| Persona | Told in the story | Not captured | Asked again |
|---|---|---|---|
| P9 and manual | "basim kotu, donuyo", "bazen de donuyo" | `dizziness` | "Başınız dönüyor mu?"; reply "dönüyor dedim ya kaç kere" |
| P11 | "midem agriyo" | no pain site, no onset | `abdominal_pain` ("Karnınızda ağrı var mı?") |
| P12 | "boğazım ağrıyor" | no `pain_sites` Boğaz | `pain_sites` |

- Fix [code]: cue fill for "baş(ım) dön-" → `dizziness`, "mide(m) ağrı" → `pain_sites` karın plus `abdominal_pain`, "boğaz(ım) ağrı" → boğaz, with denied forms.
- Test [eval]: `story_brief.yaml` rows.

**D6. Major. Irrelevant family and social questions in every non-RED session.**
- `siblings_sisters` ("Kaç kız kardeşiniz var?"), `siblings_brothers` and `children_any` were asked in the ankle sprain, the sore throat, the knee, the dizziness, the renal colic and the epigastric sessions. Each was asked before the family history list and counts toward the question budget.
- They come from the on-prem previous-visit or department form ("Kız kardeş sayısı" in the summary).
- Fix: [needs sign-off] or a form setting. Ask them only where the department form needs them, and never before the complaint's own optional items. The noroloji dizziness session also asked `periods_stopped` / `periods_regular`.

### Minor

- **M1. Child told-check spent and core time lost (P14).**
  - What happened: the RED core opened with the told-check "Yaş: 6 yaş. Doğru mu?". With three unread replies (persona artefact), the 120 s cap closed the core at four questions, and the closing question was never asked.
  - Fix [code]: an age told in the story is not re-asked in the core, as in F3.
- **M2. "evet merdivende" to "Şu anda otururken bile…" reads yes (P7, reproduced).**
  - "merdivende" contradicts "otururken". This is over-triage (RED), safe direction, and the answer is checked.
  - Fix [code]: a place or activity word that contradicts the question's "at rest" abstains as `episodic`, as "merdivende oluyo, otururken yok" already does.
- **M3. The off-topic redirect is followed by "Şimdi sorumuza dönelim." (client `sayThenAsk`).** Two "dönelim" lines in a row. Fix: skip `side_return` after `off_topic_redirect`.
- **M4. The allergy "why" uses the medicines reason** ("Kullandığınız ilaçları bilmek…") because allergies sit in the medications section (P10). [needs sign-off] for a `why_allergies` line, or map the section per item.
- **M5. "Hastanın eklediği: “yok”" in the RED staff text** when the closing answer is "yok" (P7, P8, P11). Fix [code]: drop a bare no.
- **M6. Informant wording.** "oğlum için yazıyorum" in pediatri gives staff lines "Hasta anlattı (doğrulanmadı)". "dedem icin" gives "Yakınının sözleri". Fix [code]: treat the parent of a child as the proxy informant.
- **M7. The told missed dose is not recorded (P11).** "tansiyon hapımı bu sabah içmedim" is nowhere in the staff view. It survives only because the patient's question "tansiyon hapımı içmeli miyim şimdi?" is in `patient_questions`.
- **M8. P8: pregnancy told-check first, movement told-check second.** Staff were alerted at turn 1. Pin the told red flag first (r24 S1 second guard).
- **M9. P5: `kidney_stone_history` was asked after the end check (confirm), as a question after "confirm all".**

### New-feature checks (pass)

- **Side questions (P11 ×2 runs, 9 replies).** Topics doctor, medicine and wait each got the signed line, speaker vela, source signed, validator `side-reply-guard.v1`. Lines seen:
  - "Bu sorunuzun en doğru cevabını doktorunuz verecek; ben not ettim."
  - "Sıranızla ilgili bilgiyi görevli arkadaşlarımız verecek; ben sorunuzu not aldım."
  - No severity, medicine, wait time or reassurance in any line.
  - `patient_questions` lists every side question (off-topic excluded).
  - No model variation was produced (lane cold, then unused).
- **Off-topic (P12).** "dün Fenerbahçe maçını izlediniz mi? yine kaybettik" got `off_topic_redirect` (Vela). It is recorded in `side_replies`, not in `patient_questions`.
- **Why asked (P10).** Got the signed section line (`why_details`, `why_medicines`), then the same question.
- **Premise denial.** "ağrım yok ki, başım dönüyor" to `pain_score` was skipped with an apology. The told-check denial "başım ağrımıyor ki, başım dönüyor diyorum" read a checked No.
- **Yes-then-no.** Shown once as `pc-1` with `utterance.speaker = vela` and live TTS audio. "Evet" was recorded and the flow went on. Interpret returns 409 for `pc-1`; the client reads the reply locally (by design).
- **RB-22 follow prompts.** None was offered in these sessions (`follow_prompt` null). Every story closed on a red flag, on "done" after 2–3 turns, or with no `follow_waiting`. Not exercised.
- **Clips.** Every question showed a clip (`clip: true`, speaker viva). Told-check text is spoken on demand by the client; who voices it was not checked.

## (e) Challenger notes (persona artefacts)

The scripted personas gave some wrong answers. The booth's reaction to them is not a defect:
- P7 "evet merdivende" to breathlessness at rest led to RED. It is kept only as M2.
- P14 "evet 39 derece oldu" to stiff neck led to RED. The booth read "evet" plus unrelated words as yes (checked), which is a reasonable reading.
- P11 first run: "evet yanma gibi agriyo" to "birden başladı ve çok mu şiddetli?" led to RED. The run was repeated with a corrected persona: GREEN.
- P5: "3" to testicular pain was unread, and the later forced "bilmiyorum" gave `y_red_flag_unknown`.
- The "bilmiyorum" after three repeats in P4, P7, P13 and P14 is the driver's loop guard, not the patient.
- "Yani: Hayır/Evet, doğru mu?" is still the harness's rendering. The client's read-back is not visible to the harness.

## (f) Top changes next

1. U1: two-part red-flag items read an affirmed part as a checked yes, and the explicit choice is offered after a second unread reply. [code + eval]
2. D1: "aslında / artık / şu an" in premise denials, and never a confident "no" to a presupposed pain. [code + eval]
3. D2 and D4: no "no" from an injury reply; keep the answer said alongside a side question or "why". [code]
4. D3, D5, S7, S10: story reading for "bi haftadır", "başım dönüyor", "midem/boğazım ağrıyor", "dalga dalga", and the onset from the symptom clause. [code + eval]
5. D6: the sibling and children questions outside the complaint flow [needs sign-off / form setting]. Also run the personas once with the AI lane warm, and confirm that the GPU idled down after this round [ops].

Files read: `packages/protocols/src/onvizit_protocols/{dialogue,understand}.py`, `services/api/src/onvizit_api/{premise_check,side_replies,closing_question,schemas,booth_service}.py`, `apps/patient-web/src/chat/{useConversation,model}.ts`, `content/packs/{ortopedi,common_cocuk}.yaml`. Reproduction scripts and transcripts stayed in the session scratch space and are not committed.
