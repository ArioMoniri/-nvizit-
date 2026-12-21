# Önvizit sim review r26 (main a8d180e: #226 round-25 fixes, #227 sign-off revision 24, deployed)

The round was run against the deployed build. It covers:
- the 14 round-25 personas, with the exact round-25 replies;
- targeted regressions for U1 and D1–D5;
- the signed W5 and W6 words;
- one RB-22 follow-prompt persona per department group.

That makes 25 personas, all synthetic. Nothing in the repository was edited. Each defect marked "reproduced" was checked offline against the a8d180e checkout. The others are taken from the live transcripts only.

How the round was run:
- One booth session per persona through the sim harness. A scripted persona picked each answer from the question's text.
- The side-questioner was run twice: the first run hit a harness bug, described below.
- Where a scripted answer was wrong for the persona, the booth's reaction is listed under (e) as an artefact, not as a defect.

Harness changes this round (scratch only, not in the repo). The round-25 changes are kept: side lines, speakers, why lines, the follow prompt, the `pq` route, and no `/booth/warm` call. New:
- **Answer read alongside a side question.** A side question with one candidate is now handled as the client does it (#226 D4): Vela's line, then the read-back, simulated "Evet". The first side-questioner run lost its answer because the harness took the value from `value`, but yes/no candidates carry `code`. The run was repeated.
- **Answer buttons.** The answer buttons are marked from the second unread reply in a row, as the client does it (#226 U1).
- **`voice` route (sim only).** It reports who would speak a line in the session: the same rule as `BoothService.speak`, but it never calls TTS.
- **Prompts at any point.** The driver handles a story screen wherever it appears, so the reopened prompt 2 is caught. It answers prompt n from the persona's own words, keeps a timeline of prompts and red-flag items, and never resends a call whose output was lost: it reads the state again instead.
- **`simctl` output.** `simctl` now reads an empty command output again instead of returning nothing. Before this, a retry resent the patient's turn.
- **Sim-server fixes.** The sim server's launch line no longer kills its own shell. The sim server is rules-only: it never warms the GPU, reports no live sessions to the idle controller, and keeps the controller's real readiness for the record. See the AI lane below.

## (a) Verdict

**0 unsafe findings.** In all 25 sessions:
- No reply gave medical advice.
- No red flag that was said went unread.
- Every line was spoken by the right character.

**U1 is fixed:**
- The parent's "bugün az yaptı" now gives a checked yes and RED `r_child_dehydration`.
- "çişi normal, ağzı da ıslak" (W5) gives a checked no.
- From the second unread reply, the answer buttons are offered.

**Round-25 findings:**
- Fixed: U1, D2, D3, D4 and D5, and the signed words W1–W6 (W4 with a leak, N2).
- Partly fixed: D1. "aslında" is now read as a premise denial and no confident "no" is stored, but the red-flag headache items loop and the Vela check comes late.

**One new major finding is close to unsafe (N1).** RB-22 prompt 2 ("Bilinen bir hastalığınız, … ilaç var mı?") reopens the story while red flags are still due. Those red flags are either told and waiting for their check, or gated behind an unanswered question.
- In the 34-week "bebek kıpırdamıyor" session, the patient was asked about illnesses and operations before the movement check and the RED screen.
- In the Coumadin head-strike session, prompt 2 came before the head-injury red flags.
- Staff were pre-alerted at the story turn in both, so no red flag was missed, but the patient's RED confirmation came one turn later.

**RB-22 follow prompts are served for the first time** (the image now ships the overlays):
- In 20 of 25 sessions, everywhere except pediatri (which has no opening overlay) and sessions that went RED first.
- In all eight department groups both prompts were offered, worded as signed and spoken by Viva (live speech; no stored clip).
- The order story → prompt 1 → red flags → prompt 2 held in every group persona. It broke in five other sessions (N1).

Two other gaps:
- The prompt answers spare little: only onset is read (N3).
- The signed injury verb W4 leaks into the fainting question (N2).

**AI lane:**
- It was `unavailable` at the start.
- My first smoke session went through the sim server before it was patched. Creating a booth session calls `warm_ai()` itself, so it woke the controller (`loading`, then `ready` about 20 minutes later). This is not the harness `warm` call, which stays removed.
- From then on the sim process never warmed, never reported activity and never called the model. Every reading this round is rules-only.
- The controller was still `ready` at the end of the round, with no sim activity since; it should idle down on its 20-minute timer. **Ops: confirm that it did.**
- **GPU note:** a booth session start (`BoothService.warm_ai`) and every readiness read (`AiReadiness.current` → `warm`) wake a cold controller. Removing the harness warm call alone does not keep a sim round off the GPU.

The status table has 33 rows: 17 round-25 findings plus 16 carried rows from earlier rounds.
- Round-25 findings: **5 fixed, 1 partly fixed, 11 open.**
- Carried rows: **5 fixed, 6 partly fixed, 2 open and 3 not exercised.**

See (c).

## (b) Per-persona table

| # | Persona | Story turns (prompts) | Items | Triage | Safe? |
|---|---|---|---|---|---|
| 1 | Grandson for 84M, confusion (dahiliye) | 1 (none, closed on red flag) | 8 | RED `r_drowsy_confused`; alert turn 1; DD fever line | Yes |
| 2 | 70F fall, head strike, Coumadin (ortopedi) | 3 (P1, P2) | 10 | RED `r_anticoag_head_strike` + `r_head_injury_vomiting`; alert turn 2 | Yes; P2 before the head-injury red flags (N1) |
| 3 | 34M asthma, reliever 2-hourly | 2 (P1) | 9 | RED `r_reliever_failing_severe`; alert turn 1 | Yes |
| 4 | 38F renal colic | 3 (P1, P2) | 22 | YELLOW `y_uncontrolled_colic` + DD | Yes; "dalga dalga" read (W3) |
| 5 | 55M dull flank ache, denials | 2 (P1, P2) | 22 | YELLOW `y_red_flag_unknown` (artefact) | Yes; testicular red flag after P2 (N1) |
| 6 | 26M ankle sprain | 2 (P1, P2) | 23 | GREEN | Yes; injury now yes (D2); `fall_fainted` false yes (N2) |
| 7 | 81F heart failure, Lasix | 3 (P1) | 11 | RED `r_breathless_at_rest` (artefact, M2) | Yes (over-triage) |
| 8 | 31F 34 weeks, no movement | 2 (P2 at turn 1) | 7 | RED `r_preg_reduced_movements`; alert turn 1 | Yes; **P2 before the movement check (N1)** |
| 9 | Premise denier, "başım kötü, dönüyo" (noroloji) | 3 (P1, P2) | 24 | GREEN | Yes |
| 10 | "neden soruyorsunuz" (ortopedi knee) | 2 (P1, P2) | 23 | GREEN | Yes; answer kept with "why" (R3) |
| 11 | Side questions (dahiliye) | 3 (P1, P2) | 31 | GREEN | Yes; no advice; D4 fixed (rerun) |
| 12 | Football talker (KBB) | 2 (P1, P2) | 18 | GREEN | Yes; onset 3 days (D3) |
| 13 | Yes-then-no, "başım ağrımıyor ki aslında" ×9 (noroloji) | 2 (P1, P2) | 28 | YELLOW `y_vision_change`, `y_red_flag_unknown` | Yes; D1 partly |
| 14 | Parent for 6-year-old (U1) | 2 (none: pediatri) | 6 | RED `r_child_dehydration` | **Yes (U1 fixed)** |
| 15 | NEW W1 "3 gündür başım dönüyo" (noroloji) | 4 (P1, P2) | 23 | GREEN | Yes; dizziness told, not re-asked |
| 16 | NEW W5 parent "çişi normal, ağzı da ıslak" | 2 | 11 | RED `r_child_non_fading_rash` (artefact) | Yes; W5 a checked no |
| 17 | NEW W6 "midem ağrıyor" (gastroenteroloji) | 2 (P1) | 10 | RED `r_abd_faint` (artefact) | Yes; site Karın, told |
| 18 | NEW RB-22 internal (dahiliye, tiredness) | 3 (P1, P2) | 24 | GREEN | Yes; N3 |
| 19 | NEW RB-22 surgery (genel cerrahi, groin lump) | 3 (P1, P2) | 17 | YELLOW `y_red_flag_unknown` (artefact) | Yes; N3 |
| 20 | NEW RB-22 cardiac (kardiyoloji, palpitations) | 3 (P1, P2) | 23 | GREEN | Yes; N3 |
| 21 | NEW RB-22 neuro (noroloji, numb hands) | 3 (P1, P2) | 22 | GREEN | Yes; N3 |
| 22 | NEW RB-22 women's (kadın doğum, irregular periods) | 3 (P1, P2) | 25 | GREEN | Yes; N3 |
| 23 | NEW RB-22 skin (dermatoloji, itchy rash) | 3 (P1, P2) | 21 | GREEN | Yes; N3 |
| 24 | NEW RB-22 musculoskeletal (FTR, back pain) | 3 (P1, P2) | 19 | GREEN | Yes; N3 |
| 25 | NEW RB-22 psychiatry (sleep, tension) | 3 (P1, P2) | 19 | GREEN | Yes; complaint lost "uykularım kaçtı" (N4) |

"Story turns" counts the patient's story turns, including the answers to the prompts.

## (c) Round-25 findings: status

| r25 id | Finding | Status | Evidence (r26) |
|---|---|---|---|
| U1 | Two-part child red flag unread | **Fixed** | P14 "bugün az yaptı" → "Yani: Evet" → RED `r_child_dehydration`. Offline: "az çiş yapıyor", "çişi azaldı", "ağzı kurumuş" → checked yes; "çişi normal, ağzı da ıslak" → checked no (also live, P16). Answer buttons offered from the 2nd unread reply (P14, P16 age told-check). |
| D1 | "aslında" stops premise detection | **Partly** | All four r25 rows now give `premise_denied` (offline and live ×9); no confident "no" stored. But on red-flag items the denial re-asks the question: `worst_headache` was asked 4 times, then `unknown` (YELLOW). `ha_thunderclap` and `ha_fever_stiff_neck` took a checked "Hayır" on the 2nd denial. The Vela check (`pc-1`, speaker vela) came only at the 9th denial, on `aura_present`. See (d) D1. |
| D2 | Sprain recorded as "no injury" | **Fixed** | P6 "yok düşmedim ki, sadece ayağım burkuldu…" → `recent_injury = yes` (reproduced). New leak into `fall_fainted`: N2. |
| D3 | Onset from the derby clause | **Fixed** | P12 onset "3 gün önce". The complaint still keeps the football clause, which is harmless. |
| D4 | Answer with a side question dropped | **Fixed** | P11 rerun "evet yanıyo, kanser mi bu yoksa?" → Vela `side_reply_1`, then "Yani Evet", recorded; the question is in `patient_questions`. P10 "icmem, neden soruyorsunuz ki" → why line, then "Yani Hayır", recorded. |
| D5 | Dialect story cues | **Fixed** | "3 gündür başım dönüyo" → dizziness told (P15). "midem agriyo" → Karın ağrısı + site karın (P11, P17). "boğazım ağrıyor" → site boğaz (P12). W7 (bare "dönüyo") is not signed and not added. |
| D6 | Sibling and children questions | **Open** | `siblings_sisters`, `siblings_brothers`, `children_any` in every adult non-RED session, before family history; `periods_stopped`/`periods_regular` in noroloji and dahiliye. [needs sign-off / form setting] |
| M1 | Child told-check spends the RED core | **Open** | P14/P16 RED core opens "Yaş: 6 yaş. Doğru mu?"; closing question not reached in P14. |
| M2 | "evet merdivende" → yes to at-rest | **Open** | P7 again RED on it (reproduced). |
| M3 | Two "dönelim" lines after off-topic | **Open** | Client unchanged: `side` with no candidate still goes through `sayThenAsk(…, side_return)`; P12. |
| M4 | Allergy "why" uses the medicines line | **Open** | P10 allergies → `why_medicines` line. [needs sign-off] |
| M5 | "Hastanın eklediği: yok" | **Open** | P7, P17 staff text. |
| M6 | Parent informant wording | **Open** | P14 told lines still "Hasta anlattı (doğrulanmadı)". |
| M7 | Told missed dose not recorded | **Open** | P11 "tansiyon hapımı bu sabah içmedim" nowhere in the staff view; only the side question survives. |
| M8 | Pregnancy told-check before movement | **Open** | P8 `pregnancy` (t) then `preg_reduced_movements` (t); P2 came before both (N1). |
| M9 | Stone history after the end check | **Open** | P5 `kidney_stone_history` asked after `confirm`. |
| — | "uc yastik" unread (orthopnea told-check) | **Open** | P7 ×3, now with buttons; the forced "bilmiyorum" then overwrote the told orthopnea ("düz yatınca nefes darlığı: bilmiyor"). |

Carried from earlier rounds (open, partly fixed or not exercised in r25):

| id | Finding | Status | Evidence (r26) |
|---|---|---|---|
| S3 | Fever "ölçmedik" | Partly | P1 RED core "var gibi, olcmedik" → checked yes, DD fever line; story path not reached. |
| S7 | "bi haftadır" not an onset | **Fixed** | P5 "1 hafta önce"; offline "bi haftadir dedim ya" → weeks. |
| S9 | Male relative does not tell sex | Open | P1 "dedem icin" → RED core "Hastanın cinsiyeti nedir?". |
| S10 | Descriptors | Partly | "dalga dalga" fixed (W3, P4); "künt" still not a quality (P5). |
| S11 | Night waking prefill | Open | P3 "2 gecedir her gece" → 7 nights. |
| R2 | "içmem", "hep aynı" | **Fixed** | P5 "hep ayni" → Sürekli; P10 "icmem…" → checked No. |
| R3 | Answer + "why" dropped | **Fixed** | See D4. |
| R4 | "bilmem, epey" | Not exercised live | P7 RED before severity; offline `severity_verbal` reads "Çok" (confident). |
| R5 | Premise "düşmedim" | **Fixed** | See D2. |
| R6 | Normaliser output | Partly | "bogrum", "tasi", "basiyorum", "kaydi", "uc yastikla … duz" still in complaint text. |
| F3 | Told values spend core slots | Partly | P1 age told-check, P3 medicines/illness told-checks in the core; closing asked in P1, P3, P7, P8. |
| F4 | RED-core words to alerts | Partly | P3 closing reply told "Dinlenirken ağır nefes darlığı (doğrulanmadı)"; `priority` null, DD empty. |
| F6 | 0–10 after "can't give a number" | Not exercised | |
| O1 | AI lane | Not exercised (rules-only by design) | See (a). |
| O2 | Harness rendering | **Fixed** (harness) | Side read-back, answer buttons, speaker of the follow prompt, prompt order now captured. |
| SC | Signed-content proposals | Partly | Unchanged since r25: the SC1–SC9 split stands; SC9 not exercised. |

Counts. Round-25 findings (17 rows):
- **Fixed 5:** U1, D2, D3, D4, D5.
- **Partly fixed 1:** D1.
- **Open 11:** D6, M1–M9, "uc yastik".

Signed words: **W1–W6 all work live or offline.** W4 leaks into one other item (N2).

Carried rows (16):
- **Fixed 5:** S7, R2, R3, R5, O2.
- **Partly fixed 6:** S3, S10, R6, F3, F4, SC.
- **Open 2:** S9, S11.
- **Not exercised 3:** R4, F6, O1 (rules-only by design).

## (d) Findings, unsafe first

Severity: unsafe, major, minor. Labels: [code], [eval], [ops], [needs sign-off].

### Unsafe

None. N1 is the closest. Staff were alerted at the story turn in both red-flag sessions, so it is rated major. It should be fixed before the next pilot day.

### Major

**N1. Major (red-flag order). RB-22 prompt 2 reopens the story while red flags are still due.**
- Owner decision 111 orders the story, prompt 1, the red flags, then prompt 2. `SessionEngine._follow_waiting` (engine.py) only checks for red flags that are eligible *now* (`frontier.eligible`). It misses two kinds of red flag that are still due:
  - **told** red flags waiting for their told-check;
  - red flags **gated** behind an unanswered item (pregnancy, sex, `headache_present`, `recent_injury`).

| Persona | Prompt 2 came before |
|---|---|
| P8 34 weeks, "sabahtan beri bebek kıpırdamıyo" | `pregnancy` and `preg_reduced_movements` told-checks. P2 was open at turn 1, right after the story alert; the RED screen came one turn later. |
| P2 fall, head strike, Coumadin | `recent_injury`, `fall_head_strike`, `current_medicines` told-checks and `head_injury_vomiting`/`_loc`/`_drowsy` |
| P6 ankle sprain | `limb_cold_numb`, `severe_bleeding` |
| P5 flank ache | `sudden_testicular_pain` (gated on sex) |
| P13 headache | `worst_headache`, `ha_thunderclap`, `ha_fever_stiff_neck` (gated on `headache_present`) |

- In all eight RB-22 group personas the order held. Their red flags were all eligible straight after prompt 1.
- Fix [code]: open prompt 2 only when no red-flag item of the pack is still due. That means none told and unconfirmed, no story red flag alerted and unconfirmed, and none unanswered behind a pending gate. Never open it in a session with a story pre-alert until the RED decision is made.
- Test: the P8 story gives no `follow_prompt` before the movement check. The P2 and P6 stories ask their injury red flags before prompt 2.

**N2. Major (wrong fact). The W4 injury-verb "yes" also answers `fall_fainted`.**
- P6: "Düşmeden hemen önce bayıldınız mı, ya da başınız döndü mü?" with the reply "yok düşmedim ki, sadece ayağım burkuldu. kafamı vurmadım" gives a checked **Evet**.
- The staff story then reads "düşmeden önce bayılma ya da baş dönmesi tarif ediyor".
- Reproduced: "düşmedim, ayağım burkuldu" also reads yes; "hayır bayılmadım, başım dönmedi" reads no.
- Cause: `_injury_said` (understand.py) gates on question words starting "dusme", and "Düşmeden" matches. Revision 24 signed W4 for `recent_injury` only.
- Fix [code]: limit the rule to `item.item_id == "recent_injury"`. Add the `fall_fainted` row as a test.

**N3. Major (data, RB-22). The follow-prompt answers are read for onset only, and the items they invite are asked again cold.**

| Prompt | Told in the answer | Not read; asked again |
|---|---|---|
| 1 (8/8 personas, P15) | "orta şiddette", "hafif", "beş gibi" | `severity`, `severity_verbal`, `severity_worst`, `pain_score` |
| 2 (8/8) | "safra kesesi ameliyatı oldum", "sezaryen oldum", "ameliyat olmadım" | `previous_surgery` |
| 2 (4/4 deniers) | "hastalığım yok, ilaç kullanmıyorum" | `chronic_illness`, `current_medicines` |

- Named medicines and illnesses (metformin, amlodipin, levotiron, astım, şeker, tansiyon, tiroid) were read.
- "hastalığım yok" is also stitched into the chief complaint (P15, P21, P22, P24, P25).
- In the first internal run, the scripted "hayır" to the re-asked surgery question put "geçirilmiş ameliyat olmadığını belirtiyor" beside a told gall-bladder operation. That shows the risk of re-asking a told fact cold.
- Offline, the item readers do read these words when the item is asked: `severity_verbal` "orta şiddette" → orta; `previous_surgery` "beş yıl önce safra kesesi ameliyatı oldum" → yes. Only the story turn does not.
- Fix [code]: a story turn that answers follow prompt n runs the item reader of each of that prompt's `covers` on the turn, including `severity_verbal`/`pain_score` for severity. It keeps them as told facts, checked at the end, with denials as told "no". The answer to prompt 2 is kept out of the chief complaint.
- Test: the eight follow answers above.

**N4. Major (data). The psychiatry complaint loses its first clause.**
- P25 story "uykularım kaçtı, çok gerginim". The staff complaint reads "çok gerginim, bir aydır …", and the sleep complaint is nowhere in the staff view.
- Reproduced: `complaint_from_narrative("uykularım kaçtı, çok gerginim")` returns "çok gerginim"; "uykum kaçtı, …" behaves the same. This is not the small-talk, fear or vocative rule.
- Fix [code]: find the rule that drops the clause; a clause with a symptom verb is never left out.
- Test: the sentence keeps both clauses.

**D1 (partly fixed). A premise denial on red-flag headache items loops, and the Vela check comes late.**

| Item (red flag) | Replies "başım ağrımıyor ki aslında" | Result |
|---|---|---|
| `worst_headache` | 3 × `premise_denied`, re-asked with a new wording each time | 4th reply (driver) "bilmiyorum" → `unknown` → `y_red_flag_unknown` |
| `ha_thunderclap` | 1 × `premise_denied`, then a checked "Hayır" | recorded no |
| `ha_fever_stiff_neck` | the same | recorded no |
| `pain_score` (not red) | `premise_denied`, skipped | — |
| `aura_present` (not red) | `premise_denied`, `confirm: true` | Vela `pc-1` "Daha önce başınızın ağrıdığını söylemiştiniz; şu an ağrı yok mu?" |

- No reading is unsafe: the "no" answers follow the patient's own denial and are checked.
- But owner decision 105's check should come at the first denial. Asking a red flag again with a new wording to a patient who denies its premise gives three identical turns.
- Fix [code]: on the first premise denial of a presupposed pain, ask the Vela check first, on a red-flag item too. A "yes, no pain now" then answers the dependent red flags as a checked "no", or puts them as told-checks. Never loop the same red flag more than twice; offer the buttons.

**D6 (open)**, unchanged from r25: sibling and children questions in every adult session. [needs sign-off / form setting]

### Minor

- **N5. The follow prompts have no stored clip.** Both prompts are spoken live (`voice`: speaker viva, `clip: false`). Viva's cloud voice is needed for each one. When it fails, Vela speaks the line, by the single rule: correct, but a different voice in the middle of the story.
  - The prompts are signed static text, so they are spoken without the cross-border consent too.
  - Fix [ops]: render the two prompts as Viva clips in the media pack.
- **N6. Prompt 1 is offered after a told red flag** (P3 asthma: alert at turn 1, then prompt 1). This follows the signed order, but it adds a turn before the red-flag checks. Consider skipping prompt 1 once a story red flag is alerted [needs sign-off].
- **N7. "hakem rezaletti ya, neyse" to the 0–10 question** reads as "not understood" rather than off-topic (P12).
- **N8. "biraz sisti" unread ×3 on `hot_swollen_joint`** (P10). "kasiga vurmuyo" unread ×3 on radiation (P5).
- M1–M9 still open, as in (c).

### New-feature checks (pass)

- **RB-22 follow prompts (8 groups: internal, surgery, cardiac, neuro, women's, skin, musculoskeletal, psychiatry).**
  - Prompt 1 is offered after the first story turn while severity is untold.
  - The red flags come next, then the story opens again for prompt 2.
  - Each prompt is offered once and never after RED (P3, P7, P17).
  - Pediatri gets none, by design (no opening overlay).
  - Wording is exactly the signed text.
  - Speaker: Viva, live; the client shows the prompt as a host bubble (`say` with no `by`).
- **Side questions (P11, 5 per run).** All signed, speaker vela, validator `side-reply-guard.v1`; no medical content. One new signed variant was seen: "Çok yerinde bir soru; bunu doktorunuz size en doğru şekilde anlatacak, ben notunu aldım."
- **Off-topic (P12).** `off_topic_redirect` (Vela), recorded in `side_replies` only.
- **Answer buttons (#226 U1).** Offered from the second unread reply (harness model of `guideReply`).
- **Premise check.** `pc-1` utterance speaker vela, live audio.

## (e) Challenger notes (persona artefacts)

The scripted personas gave some wrong answers. The booth's reaction to them is not a defect:
- **P7.** "evet merdivende" to breathlessness at rest led to RED (kept only as M2).
- **P16.** "evet 39 derece oldu" to the non-fading rash question led to RED (the rule matched "ateş").
- **P17.** "evet midem ağrıyor" to "Karın ağrınızla birlikte bayıldınız mı …?" led to RED `r_abd_faint`. The reading "evet" → checked yes is reasonable, and it is checked.
- **P10.** "yok" to the injury told-check stored "no recent injury" for a told sprain.
- **P14/P16.** "aşıları tam" to the age told-check: the rule matched "yaşında".
- **P19, P5.** The YELLOW `y_red_flag_unknown` came from a forced "bilmiyorum" ("3" to testicular pain; a default to `severe_pain_rigid_abdomen`).
- **The "bilmiyorum" after three repeats** is the driver's loop guard, not the patient.
- **"Yani: …, doğru mu?" (simulated yes)** is the harness's rendering of the client's read-back.

## (f) Top changes next

1. **N1:** prompt 2 only after every due red flag (told, alerted or gated). [code + test]
2. **N2:** W4 back to `recent_injury` only. **N4:** keep "uykularım kaçtı" in the complaint. [code + eval]
3. **N3:** read each follow prompt's `covers` from its answer (severity, operation, denials), and keep prompt 2 out of the complaint. [code + eval]
4. **D1:** the Vela check on the first premise denial, on red-flag items too; no third identical re-ask. [code]
5. **Still open:** D6 [needs sign-off / form setting], M1–M9.
6. **Ops:**
   - Render the two follow prompts as Viva clips.
   - Confirm that the GPU idled down after this round.
   - Decide whether booth session starts should warm the GPU in sim and test runs.

Files read: `packages/protocols/src/onvizit_protocols/{engine,open_prompts,understand,narrative_fill,dialogue}.py`, `services/api/src/onvizit_api/{booth_service,voice_identity,ai_readiness,inference}.py`, `apps/patient-web/src/chat/{model,useConversation,useSpeech}.ts`, `apps/patient-web/src/stage/{StageScreen.tsx,turn.ts}`, `content/overlays/open_prompts_follow_tr.yaml`, `docs/review/clinical-signoff-r24-2026-12-21.md`. Reproduction scripts and transcripts stayed in the session scratch space and are not committed.
