# Pre-visit intake and history-taking: how leading clinical AI products do it, and what it means for the Önvizit kiosk

Research date: 2026-12-10. Every claim has a source URL. "Not publicly documented" means I searched and found nothing; it does not mean the feature is absent. Figures from vendors are labelled as vendor-reported.

---

## 0. Executive summary

- **Abridge and Tandem do no patient-facing pre-visit intake.** Both are ambient scribes for clinicians. Abridge's "Pre-Visit Summaries" are built from the EHR for the clinician. Its patient-facing output is a *post*-visit summary. Tandem's only live patient-facing product is a phone "Front Desk" agent. A Patient Portal and a Triage Assistant are listed as "coming soon".
- **Google is the strongest source of evidence on conversational history-taking**, through AMIE and its follow-ups:
  - a simulated OSCE study (Nature 2025);
  - a multimodal version (Nature Medicine 2026);
  - "guardrailed AMIE", where AI does intake, a physician signs off asynchronously, and no individual advice is given;
  - a real-world prospective pre-visit study at BIDMC, where 87.7% of patients who started the chat completed it and a physician supervised live;
  - a randomized visit-preparation study in the Google Health app (2026).
- **Production symptom and intake tools converge on a hybrid design.** They take one free-text chief complaint, then ask adaptive structured questions with tappable answers. Examples: Ada, Infermedica, Ubie, K Health, CVS, Oura/Counsel. These products always include an "I don't know" option, a red-flag "roadblock", and a clinician-facing coded summary.
- **Measured outcomes are modest and mixed:**
  - Ubie AI Monshin did not reduce waiting time in a 21,615-visit study.
  - An Ada-style app in a German ED RCT did not improve satisfaction with the patient-physician interaction.
  - Ada's GP waiting-room pilot found 97.8% "easy to use", but older patients found it less helpful.
  - Notable reports 56.7–63.5% digital intake completion in patients aged 65–84 (vendor-reported).

---

## 1. Abridge

**What it is.** Abridge is an ambient documentation platform for clinicians.

**Pre-visit.** "Pre-Visit Summaries" are **clinician-facing only**:
- They are "a concise overview of the next patient's history, active problems, and what's changed since the last visit", with source links to the chart ([Abridge, Now in Practice Aug 2026](https://www.abridge.com/blog/now-in-practice-august-2026)).
- They draw on past visits, inpatient stays and the broader patient history ([Abridge keynote page](https://www.abridge.com/keynote)).
- In the June 2026 keynote, the pre-visit note is generated "pulling from the EHR, prior clinician notes, and ... the entire inpatient stay", with "auto-generated discussion topics" ([YouTube description, Abridge Keynote 6.11.26](https://www.youtube.com/watch?v=rha-DQdPDnY)).
- **No source describes patients answering questions before a visit.** The keynote page and the Aug 2026 release list no patient questionnaire or chat ([keynote](https://www.abridge.com/keynote), [Aug 2026](https://www.abridge.com/blog/now-in-practice-august-2026)).

**Patient-facing output.** The Patient Visit Summary is produced after the visit:
- It is written at an 8th-grade reading level and generated after the recording ([Abridge blog](https://abridge.com/blog/patient-visit-summaries--now-generated-in-real-time)).
- Clinicians review it in a PVS tab and copy it to the EHR ([same](https://abridge.com/blog/patient-visit-summaries--now-generated-in-real-time)).
- It is not sent to Epic automatically ([support](https://support.abridge.com/hc/en-us/articles/30235136497811-View-a-Patient-Visit-Summary)).
- Abridge partnered with OpenNotes on patient summaries ([press release](https://www.abridge.com/press-release/opennotes-announcement)).

**Safety pattern: Linked Evidence.**
- When a clinician highlights note text, the matching transcript passage is highlighted and the audio can be replayed ([support](https://support.abridge.com/hc/en-us/articles/30235128433811-Verify-a-Note-With-Linked-Evidence)).
- Separate models check the accuracy of each line of the patient summary ([blog](https://abridge.com/blog/patient-visit-summaries--now-generated-in-real-time)).
- Care Signals surface conditions for the clinician to confirm and "never alters or removes existing documentation" ([Care Signals](https://www.abridge.com/platform/care-signals)).

**Languages.** Encounters can be recorded in 28 languages, including Arabic ([support](https://support.abridge.com/hc/en-us/articles/30235001206419-Record-an-Encounter-in-Multiple-Languages)).

**Relevance to Önvizit:**
- Linked Evidence → in Önvizit, every extracted fact should carry the patient's own words (an utterance id or audio clip) for the doctor to check.
- The 8th-grade-level summary → keep the read-back summary in plain language.

---

## 2. Tandem Health (Stockholm)

**Clinician products.** These are an ambient scribe, a coding assistant and "Ask Tandem" decision support:
- All three are CE marked, EU MDR Class IIa.
- The scribe covers 50+ specialties.
- Dictation works in 90 languages.
- Notes transfer to the record "only after clinician approval".

Source: [tandemhealth.ai/ai-info](https://tandemhealth.ai/ai-info).

**Patient-facing.** The only live product is **Front Desk**:
- "an AI agent that answers incoming patient phone calls, identifies the caller, and collects the reason for contact".
- Staff see each case in an inbox "with a summary, category, and risk indication".
- "Patient Portal, Triage Assistant, and Booking Assistant" are listed as **coming soon**.

Source: [tandemhealth.ai/ai-info](https://tandemhealth.ai/ai-info).

**Roadmap.**
- Tandem's 2026 video speaks of "the entire patient journey — before, during, and after every visit. From pre-visit summaries ..." ([YouTube description](https://www.youtube.com/watch?v=Z5-CveKCMJ8)).
- The Series B coverage says triage, scheduling and patient communications are *planned* ([TNW](https://thenextweb.com/news/tandem-health-100m-series-b-scaleup-europe-fund)).

**Not publicly documented:**
- any patient-facing pre-visit questionnaire or chat;
- its UI;
- languages for Front Desk.

**Measured outcome (scribe, not intake).** At Capio Ramsay Santé, documentation time per note fell 29%, from 6.69 to 4.72 minutes, across 236,153 notes ([JMIR Med Inform 2026](https://medinform.jmir.org/2026/1/e90052)).

**Relevance to Önvizit.** The staff inbox with "summary + category + risk indication" is a useful pattern for the staff/doctor side.

---

## 3. Google: AMIE and related work

### 3.1 AMIE (Nature 2025): "Towards conversational diagnostic AI"

**Interview flow.** Before each reply, AMIE runs a three-step chain ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC12158756/)):
1. Analyse what the patient has said: summarise it, form a differential, identify **missing information**, and assess confidence and urgency.
2. Formulate a response or action, which may include recommending urgent care.
3. Refine the response for factual accuracy, no repetition, empathy and clarity.

Follow-up questions target the missing information. Patient actors were asked to finish within 20 minutes ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC12158756/)).

**UI.** The study used a synchronous text chat. The authors note it was "unfamiliar to PCPs" and not representative of usual practice ([arXiv 2401.05654](https://arxiv.org/pdf/2401.05654)).

**Outcomes (simulated).** AMIE did better on 28/32 specialist axes and 24/26 patient-actor axes, with higher top-k diagnostic accuracy ([Google Research](https://research.google/pubs/towards-conversational-diagnostic-ai/); [IDEAS/Nature](https://ideas.repec.org/a/nat/nature/v642y2025i8067d10.1038_s41586-025-08866-7.html)).

### 3.2 Multimodal AMIE (Nature Medicine 2026)

- A "state-aware" dialogue tracks the patient state, the differential and information gaps.
- Phases change automatically once the current phase's goals are met.
- AMIE can ask for images or documents.
- In 105 simulated consultations it did better on 29/32 axes.

Sources: [Google Research](https://research.google/pubs/advancing-conversational-diagnostic-ai-with-multimodal-reasoning/), [PubMed](https://pubmed.ncbi.nlm.nih.gov/42135531/), [arXiv 2505.04653](https://arxiv.org/abs/2505.04653).

### 3.3 Guardrailed AMIE (g-AMIE): physician-centred asynchronous oversight

All of the following is from the [Google Research blog](https://research.google/blog/enabling-physician-centered-oversight-for-amie/) and [arXiv 2507.15743](https://arxiv.org/abs/2507.15743).

**Flow.** The intake runs in three phases:
1. general history;
2. targeted questions to test the differential;
3. a conclusion that answers the patient's questions.

**Guardrail.** A separate guardrail agent checks every reply and rephrases it so the patient gets **no individualized medical advice**.

**Summary generation.** A SOAP-note agent works in sequential steps:
- It summarises the Subjective and Objective sections separately from the inferential Assessment and Plan.
- It then drafts a patient message.

**Clinician review.** A physician reviews and edits the output in a "clinician cockpit" co-designed with 10 physicians, then approves the patient message. Oversight is **decoupled and asynchronous**.

**Outcomes (simulated, 60 scenarios):**
- No consultation was rated as definitely containing individual advice.
- History-taking was rated better at eliciting key information.
- Notes were "more complete, accurate and readable" but included "confabulations in a few cases", at a rate similar to clinicians misremembering.
- Notes were more verbose, which lengthened oversight time.

### 3.4 Real-world prospective pre-visit study (BIDMC, 2025; arXiv 2603.08448)

Source for this section: [arXiv 2603.08448](https://arxiv.org/html/2603.08448v2).

**Setting.**
- AMIE chatted with urgent-care patients 0–5 days before the visit.
- It used **remote synchronous text chat on a laptop or desktop**.
- The transcript and summary were sent to the PCP before the visit.

**Safety.**
- A board-certified internist watched each chat live, invisible to the patient, and could stop it.
- Stop criteria were: harm to self or others, distress, potential clinical harm, or patient request.
- Pregnancy, mental health and emergency cases were excluded.
- There were zero safety stops and three supervisor remarks, one of which corrected a surgery date AMIE got wrong.

**Outcomes.**
- 114 patients started and 100 completed (**87.7%**).
- 90% of differentials contained the final diagnosis; the top-1 diagnosis was correct in 56%.
- 75% of PCPs found AMIE's pre-visit preparation helpful.
- Patients' attitudes toward AI improved (p<0.001). Fewer than half felt the system was confidential or trustworthy, but most would use it again.
- Supervisors noted that **older patients often needed long sessions**.

### 3.5 Visit-preparation agent in the Google Health app (arXiv 2610.41437, Oct 2026)

Source for this section: [arXiv 2610.41437](https://arxiv.org/abs/2610.41437).

**Design.** A randomized study with 802 US adults compared:
- a structured visit-preparation agent, which gathers context, sets expectations, builds a prioritized question list and writes a summary;
- against a minimally prompted chatbot on the same LLM.

**Outcomes for the structured agent vs. the control:**
- Clinician-rated comprehensive preparation: 67.2% vs 50.6%.
- Patient preparedness: 73.8% vs 57.0%.
- Satisfaction: 74.0% vs 62.0%.

The paper's abstract page does not list affiliations.

**Takeaway:** a structured workflow beats an open chatbot.

### 3.6 Google Health / Fitbit consumer UI

- Google Health Coach is a Gemini chat. Google says it is "not intended for medical purposes" ([Google blog](https://blog.google/products-and-platforms/products/google-health/google-health-app/?pubDate=20260507)).
- The Mobbin screen shows:
  - a "Resume later" link;
  - suggestion chips under the assistant message;
  - a composer with a mic button;
  - the footer "Coach is AI and can make mistakes. Not for medical advice." ([Mobbin](https://mobbin.com/screens/536d3e34-a4b5-40eb-8e16-6246f6ab9fcc)).
- **No Google patient-facing clinical intake product is publicly documented.**

---

## 4. Pre-visit and symptom-intake products

### 4.1 Ada Health

**Flow.** One free-text or search chief complaint, followed by an adaptive "logical sequence of questions" ([Ada IFU v3](https://ada.com/ifu/ada-assess/3/)).

**UI** (observed in Mobbin screens):
- one question per screen;
- answer chips stacked on the right like chat replies, always including **"I don't know"** ([duration question](https://mobbin.com/screens/eea76783-e15c-4ca4-8908-0b7c5d3bc389));
- a "Previous" back link on every screen;
- symptom search with an example ("For example, you can search 'runny nose'") and **(?) explainers** for each term ([search](https://mobbin.com/screens/941e4c8b-e48c-475a-8621-9fc0c9a98db3), [results](https://mobbin.com/screens/0d3c8ead-672e-48e2-898d-d45c41077701));
- a pre-start banner saying "If you're experiencing serious symptoms, do not use Ada" ([intro](https://mobbin.com/screens/8fcc2faf-8b96-4b20-b99f-8845c91cfd92)).

**Other UI notes.**
- Ada uses photos of body parts to explain terms ([PMC7382011](https://pmc.ncbi.nlm.nih.gov/articles/PMC7382011)).
- Natural-language symptom input is available in the US only ([App Store](https://apps.apple.com/us/app/1099986434)).

**Safety.**
- A **roadblock** stops the assessment for emergencies such as suicidal ideation or chest pain; the user may choose to continue.
- There are 8 advice levels.
- The report lists present **and absent** findings.
- A Handover module shares the report with providers, with consent.
- Users need grade-8 language skills; the IFU says not to use Ada with insufficient language skills.

Source: [IFU](https://ada.com/ifu/ada-assess/3/).

**Outcomes.**
- **GP waiting room, London:**
  - 97.8% (511/522) rated it very or quite easy to use.
  - Helpful advice was reported by 93% of 18–24-year-olds but only 59% of those aged 70+ ([JMIR Hum Factors 2020](https://humanfactors.jmir.org/2020/3/e19713)).
- **US ED study:** triage was judged unsafe in 14% (5/37) of cases ([JMIR mHealth 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC9531004/)).
- **Vendor-led vignette study:** top-3 accuracy of 70.5% ([Ada help](https://ada.com/help/how-accurate-is-adas-assessment)).

### 4.2 Infermedica (Intake / Triage)

**Flow.**
- Fixed sections cover symptoms (search and select), chronic diseases, specialist care, hospitalisation, drugs and allergies (mostly yes/no).
- A dynamic AI-chosen section follows, which includes `red_flags` ("identifies urgent symptoms that may require immediate medical attention").
- A free-text `comment` to the doctor closes the interview.

Source: [developer docs](https://developer.infermedica.com/documentation/platform-api/interview-types/intake/).

**UI.**
- Chat, voice and form modalities are offered.
- The interview "understands free text".
- It has drop-down and multiple-choice questions and **body-avatar symptom selection**.
- The CE mark covers the form modality only; chat and voice are under conformity assessment.

Source: [Intake page](https://infermedica.com/solutions/intake).

**Clinician side.** The Doctor's Panel shows the summary, structured history and a ranked list of conditions, coded in SNOMED CT and ICD-10 ([Intake API](https://infermedica.com/intake-api)).

**Learnings from their pilot.**
- Don't re-ask data the clinic already has, such as age and sex.
- Balance interview length against completeness.

Source: [blog](https://infermedica.com/blog/articles/the-intake-module-from-research-to-launch).

**Outcomes.**
- Vendor-reported: visit time fell from 20 to 12.5 minutes ([Intake API](https://infermedica.com/intake-api)).
- Not publicly documented: "I don't know" handling, progress UI and language list.

### 4.3 Ubie (AI Monshin, Japan)

**Flow.**
- Patients enter age, sex and symptoms, with free text allowed.
- About **20 questions are chosen adaptively from 3,500 and shown one at a time**, taking about 3 minutes.
- Answers are converted to medical terms in the EMR, with a top-10 differential.
- **Five tablets sat in the waiting room, and a clerk helped patients who could not use them.**

Source: [JMIR Med Inform 2020 / PMC7490680](https://pmc.ncbi.nlm.nih.gov/articles/PMC7490680).

**Outcomes** ([same](https://pmc.ncbi.nlm.nih.gov/articles/PMC7490680)):
- In 21,615 visits, median waiting time did not change (74.4 vs 74.3 min, P=.12).
- Examination time rose slightly, from 5.7 to 6.0 min.
- One nurse was redeployed to other work.

**Claims and gaps.**
- A government publication claims the doctor interview fell from about 10 to about 3.5 minutes and that Ubie was in 100+ hospitals ([gov-online](https://www.gov-online.go.jp/eng/publicity/book/hlj/html/201912/201912_10_en.html)).
- The consumer US version asks about 20 questions before showing results ([MobiHealthNews](https://mobihealthnews.com/news/asia/japanese-startup-ubie-brings-ai-symptom-checker-us)).
- Not publicly documented: "I don't know" handling and accessibility.

### 4.4 K Health

- The AI chat collects symptoms and history and turns them into a structured summary in the clinician workflow.
- It decides between virtual and in-person care at Northwell ([MobiHealthNews](https://www.mobihealthnews.com/news/northwell-health-adopts-k-healths-ai-intake-tech-virtual-primary-care)).
- At Cedars-Sinai Connect, the chatbot collects details and generates a summary for clinicians ([Becker's](https://www.beckershospitalreview.com/healthcare-information-technology/digital-health/cedars-sinai-launches-virtual-care-app-with-ai-chatbot/)).
- AI Physician Mode automates intake and HPI with EMR integration ([HIT Consultant](https://hitconsultant.net/2025/05/13/k-healths-ai-physician-mode-now-available-on-mayo-clinic-platform/)).
- Not publicly documented in sources I could reach: UI details, "I don't know" handling, accessibility. K Health was not in Mobbin.

### 4.5 Hippocratic AI

- The voice agents include a "patient intake" agent that collects medications, allergies, symptoms and visit reason before the appointment ([site](https://hippocraticai.com/ai-agents-that-call-your-patients/)).
- **Live mid-call handoff to a human nurse.**
- The agents "never diagnose conditions or prescribe medications".
- Exclusions include mental health, hospice and children under 2.
- "30 specialist supervisor models and 142 live production monitors".
- Clinicians grade responses on a harm scale.

Source for the above: [Why Hippocratic](https://hippocraticai.com/why-hippocratic-ai/).

- Self-reported: a 99.9% clinical safety score over 10M+ calls, and a patient rating of 8.95 ([arXiv 2603.29893](https://arxiv.org/abs/2603.29893)).
- A third-party review says the system gets confused by unexpected questions ([AWS Marketplace reviews](https://aws.amazon.com/marketplace/reviews/reviews-list/prodview-gok3uoklc2efo)).

### 4.6 Phreesia

- Kiosk, tablet and own-device intake ([Phreesia](https://www.phreesia.com/modalities/)).
- Aims for WCAG 2.1 AA ([accessibility statement](https://www.phreesia.com/?p=58489)).
- Preferred-language intake ([white paper](https://www.phreesia.com/wp-content/uploads/2022/07/White-Paper-How-Preferred-Language-Communication-Improves-Care-and-the-Patient-Experience.pdf)).
- Not publicly documented: large-text specifics and conversational intake UI.

### 4.7 Notable

All figures are vendor-reported:
- Augusta Health: digital intake completion was 63.5% for ages 65–74 and 56.7% for ages 75–84 ([case study](https://www.notablehealth.com/customer-story/augusta-health)).
- Montage Health: completion rose from under 20% to about 50% ([case study](https://www.notablehealth.com/customer-story/montage-health)).
- Austin Regional Clinic: 74% conversion. The same case study cites a 20–25% MyChart pre-visit completion benchmark ([ARC case study](https://resources.notablehealth.com/hubfs/ARC_CaseStudy_Dec2021-final.pdf?hsLang=en)).

### 4.8 Clearstep

- Chat self-triage built on Schmitt-Thompson nurse-triage content, covering 120+ symptoms.
- Vendor claims more than 95% accuracy against ER physicians ([Yahoo/press](https://ca.finance.yahoo.com/news/clearstep-health-unveils-smart-care-110000504.html)).
- Mount Sinai reported 88–96% concordance ([Newswise](https://www.newswise.com/articles/check-symptoms-get-care-mount-sinai-s-ai-triage-solution); I could not open the page, so this comes from the search snippet).
- Relevance to Önvizit: it is a deterministic, protocol-based triage core behind a chat UI, which is the same architecture Önvizit uses.

### 4.9 Mediktor

- Evaluated prospectively in the Hospital Clínic Barcelona ED, Oct 2016 to Jan 2017 ([Emergencias 2017](https://revistaemergencias.org/wp-content/uploads/2023/09/Emergencias-2017_29_6_391-396-396_eng.pdf)).
- I did not extract the agreement figures; the snippet only says the public found it easy to use.
- Not publicly documented in what I found: its UI.

### 4.10 Diagnostic Robotics

- ED, urgent-care and home intake via "a simple, intuitive questionnaire" ([HIT Consultant](https://hitconsultant.net/?p=56779)).
- Not publicly documented: UI details and outcomes.

### 4.11 Klara / ModMed

- Forms are sent by text.
- Intake can be saved and resumed across mobile, **kiosk** and portal ([ModMed](https://www.modmed.com/what-we-do/patient-engagement/workflow-automation/)).
- Not publicly documented: conversational AI intake.

### 4.12 Epic MyChart / Welcome

- History and review-of-systems questionnaires are completed via MyChart eCheck-In or Welcome kiosks and tablets ([U Iowa](https://epicsupport.sites.uiowa.edu/node/651)).
- **Patient-entered data is flagged with a patient icon. Clinicians tick which items to file into the chart, then mark them reviewed** ([WashU guide](https://fpp.wustl.edu/wp-content/uploads/2020/04/Sending-History-Questionnaires-via-MyChart.pdf)).
- In one study, 26.4% of patients completed the questionnaire before a visit ([PMC11393498](https://pmc.ncbi.nlm.nih.gov/articles/PMC11393498)).

### 4.13 Other relevant evidence

- **German ED RCT (AKUSYM):** a symptom checker app for walk-in patients did not improve satisfaction with the patient-physician interaction. 40.2% of users felt it helped and 1.8% felt it hurt ([JMIR 2025 / PMC12004029](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12004029/)).
- **German DASI trial:** a structured history app in urgent care did not improve diagnostic accuracy ([PMC12931775](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12931775/); protocol [PMC10133907](https://pmc.ncbi.nlm.nih.gov/articles/PMC10133907)).
- **LLM history-taking simulation (JMIR Med Inform 2026):**
  - A detailed prompt with reasoning reached 72.3% coverage of an OSCE checklist.
  - A rule-based "choice mode" reached about 51–54%.
  - Coverage was weakest for past medical and family history.

  Source: [Semantic Scholar](https://www.semanticscholar.org/paper/29d3916e03d54c1c8658038fe8002493daafd16c), DOI 10.2196/94614.

### 4.14 Turkish hospital pre-visit tools

- **I found no Turkish hospital with a publicly documented patient-facing pre-visit AI history tool.** Searches in Turkish and English covered Acıbadem, Memorial, Medicana, Medical Park and Florence Nightingale.
- Related projects:
  - **HealthGPT** (OMU + industry, TÜBİTAK-supported): an LLM routes patients to the right department via call centres and websites; status unclear ([OMU](https://www.omu.edu.tr/en/node/17966)).
  - **"Digital Health Navigator"**: a symptom-selection chatbot for appointment routing ([İSTÜN](https://openaccess.istun.edu.tr/bitstreams/78ed2c2e-bc0a-47da-973f-95a7c3d5e379/download)).
- Turkish expert commentary stresses that AI can only be a pre-assessment and must be confirmed by a physician ([Sözcü](https://www.sozcu.com.tr/saglikta-yapay-zeka-kullanimi-uyarisi-p290107)).

---

## 5. Cross-product synthesis

| Pattern | Who does it | Source |
|---|---|---|
| One free-text chief complaint, then adaptive targeted questions | Ada, Infermedica, Ubie, AMIE, g-AMIE | §3.1, 3.3, 4.1–4.3 |
| Tappable answers including "I don't know" | Ada (Mobbin), symptom-checker apps generally (yes/no/don't know) | [Mobbin](https://mobbin.com/screens/eea76783-e15c-4ca4-8908-0b7c5d3bc389), [PMC7382011](https://pmc.ncbi.nlm.nih.gov/articles/PMC7382011) |
| Example text under open prompts | Ada ("For example, you can search 'runny nose'"); Oura/Counsel ("For example, you can say things like ...") | Mobbin [Ada](https://mobbin.com/screens/941e4c8b-e48c-475a-8621-9fc0c9a98db3), [Oura](https://mobbin.com/screens/65bcdd03-2d10-4b33-9482-f0fc04263e27) |
| Term explainers / pictures | Ada (?) icons and body-part photos; Infermedica body avatar | §4.1, 4.2 |
| Red-flag roadblock that interrupts the interview | Ada, Infermedica `red_flags`, AMIE step 1 urgency | §4.1, 4.2, 3.1 |
| No diagnosis or advice to patient; clinician signs off | g-AMIE, Hippocratic, Abridge PVS review, Tandem approval | §3.3, 4.5, 1, 2 |
| Separate the factual summary from the inference | g-AMIE SOAP agent (S/O vs A/P) | §3.3 |
| Traceability of facts to the patient's words | Abridge Linked Evidence | §1 |
| Patient-entered data flagged and filed item by item | Epic | §4.12 |
| Human help at the device | Ubie (clerk); Ada pilot (assistance if needed) | §4.3, §4.1 |
| Structured workflow beats an open chatbot | Google Health app RCT; JMIR 2026 simulation | §3.5, 4.13 |

**Outcome caveats:**
- Intake tools have **not** shown reductions in waiting time (Ubie), gains in satisfaction (AKUSYM) or gains in diagnostic accuracy (DASI).
- The benefit shows up as clinician preparedness (AMIE BIDMC 75% helpful) and patient preparedness (Google Health app +16.8 points).

---

## 6. Design recommendations for the Önvizit kiosk (elderly, low-literacy, tr/en/ar/ru)

1. **Hybrid flow: one open question first, then deterministic targeted questions.**
   - Open with "Bugün sizi buraya getiren şikayet nedir?" and examples.
   - Let the rule engine pick follow-ups. Use the LLM only to map free speech to slots.
   - From: Ada, Infermedica, Ubie, g-AMIE phases; Google Health app RCT (structured > open).
2. **Show one question at a time in the chat.**
   - Keep only the current question large and active. Collapse earlier turns into small confirmed "fact cards".
   - From: Ada and Ubie one-at-a-time; the AMIE BIDMC observation that older patients needed long sessions.
3. **Use chips as answers, not just hints.**
   - Large stacked buttons, at least 3 options plus **"Bilmiyorum / Emin değilim"**, always present and stored as `unknown`, never guessed.
   - From: Ada's "I don't know" chip; Ada store-review demand for an "at times" option.
4. **"Yani …, doğru mu?" as a structured confirmation card.**
   - Show the extracted facts as rows with ✓ Evet / ✎ Düzelt buttons, plus a play-back of the patient's own words.
   - Triage uses only ✓ facts.
   - From: Abridge Linked Evidence; Epic item-by-item filing; Mobbin SHEIN and Bolt confirmation cards.
5. **Ask about absent findings explicitly and record them.** "Göğüs ağrınız var mı?" → Hayır is a recorded negative. From: the Ada report's present/absent findings.
6. **Red-flag roadblock UI.**
   - A full-screen interrupt in red with a large icon, spoken aloud.
   - It alerts staff immediately and does not let the patient "continue" alone. This is stricter than Ada, which allows continuing.
   - From: Ada roadblock; Infermedica `red_flags`; Hippocratic live nurse handoff.
7. **Never give a diagnosis or advice to the patient.**
   - The closing message says only "Doktorunuz bu özeti inceleyecek."
   - A guardrail check runs on every assistant message.
   - From: the g-AMIE guardrail agent; Hippocratic "never diagnose".
8. **The read-back summary keeps facts and interpretation separate.**
   - The patient signs only the factual history, in plain language.
   - Any triage category stays on the staff side.
   - From: g-AMIE S/O vs A/P split; Abridge 8th-grade PVS.
9. **Explain terms with pictures.**
   - A body-map chip for location, and (?) icons with an illustration and a spoken explanation.
   - From: Ada body-part photos; Infermedica body avatar.
10. **Make human help easy to call.**
    - A persistent "Görevli çağır" button, and a staff dashboard showing stuck sessions.
    - From: the Ubie clerk; Ada pilot assistance; Tandem's staff inbox with a risk indication.
11. **Don't re-ask what the hospital knows.** Pre-fill name, age, sex and allergies from HBYS/e-Nabız when staff start the session. From: Infermedica pilot learning; Ada SSO onboarding.
12. **Voice design.**
    - A big "Konuşun" mic state with a visible live transcript.
    - Stop and replay controls on every spoken message.
    - The patient can always switch to the chips.
    - From: Mobbin Google Search Live (Mute / Transcript), Meta AI "Talk or type…" with Stop, Alta "Listening…" with ✓/✕.
13. **Progress and time expectations.**
    - Show a section indicator ("Şikayet → Geçmiş → İlaçlar → Alerjiler → Özet"), not a percentage for an adaptive interview.
    - Aim for about 20 questions, or 3–5 minutes for the core.
    - From: CVS "Symptoms 3 of 4" plus checklist; Ubie about 20 questions in about 3 min.
14. **Language choice before the first question.** Use flag and native-script buttons (Türkçe / English / العربية / Русский), with RTL layout for Arabic. Expect a weaker experience for low-literacy users, because Ada's IFU requires grade-8 language skills and excludes users who lack them. From: Ada IFU; Phreesia preferred-language intake.
15. **Doctor view with provenance.** Each fact shows "hasta beyanı", the confirmation timestamp and the original utterance. Unconfirmed or `unknown` items are flagged. From: Epic's patient-entered icon; Abridge Linked Evidence.

## 7. Mobbin screens worth looking at

| App | Screen | Why |
|---|---|---|
| Ada | ["How long has this been troubling you?"](https://mobbin.com/screens/eea76783-e15c-4ca4-8908-0b7c5d3bc389) | Right-aligned answer chips incl. "I don't know", "Previous" link |
| Ada | [Symptom search with example](https://mobbin.com/screens/941e4c8b-e48c-475a-8621-9fc0c9a98db3) / [results with (?) explainers](https://mobbin.com/screens/0d3c8ead-672e-48e2-898d-d45c41077701) | Example hint and term explainers |
| Ada | [Intro "do not use if serious symptoms"](https://mobbin.com/screens/8fcc2faf-8b96-4b20-b99f-8845c91cfd92) | Up-front emergency disclaimer |
| Ada | [Report "Needs immediate attention"](https://mobbin.com/screens/7c4637e5-2e41-4267-88d1-5a34711a2136) | Red urgency styling (we would show this to staff, not as a diagnosis) |
| Oura (Counsel medical AI) | [Opening with "For example, you can say…"](https://mobbin.com/screens/65bcdd03-2d10-4b33-9482-f0fc04263e27); [family-history multi-select answer then next question](https://mobbin.com/screens/d9c75407-2a3c-41ed-aed1-9dee47613a44); [flow "Chatting with a medical AI"](https://mobbin.com/flows/bac4e395-7f36-4218-b381-156e257ccb0c) | Closest to the chat-interview target: inline structured widgets (height/weight form) inside chat |
| CVS Health | [Flow "Answering symptom questions"](https://mobbin.com/flows/992c0a32-7a1e-41dc-8ec8-f9000f860b38) | "Symptoms 3 of 4", "More questions will appear based on your responses", multi-select chips, visit checklist with % complete |
| Wysa | [Mood chips under bot bubble](https://mobbin.com/screens/f75c2739-0a09-447a-8c6f-881b0509ec9b) | Large pill chips in a chat, plus "Reply or say Help" |
| Alan | [Pain duration with emoji cards](https://mobbin.com/screens/8a157add-03e8-4952-b834-1d9138fe631c) | Pictorial answer cards and a progress bar |
| Google Health (Fitbit) | [Coach welcome](https://mobbin.com/screens/536d3e34-a4b5-40eb-8e16-6246f6ab9fcc) | Suggestion chips, mic in composer, "Resume later", AI disclaimer |
| Google (Search Live) | [Listening state](https://mobbin.com/screens/b1ede01b-db3f-432e-8df6-2c659f1e96eb) | Mute / Transcript controls during voice |
| Meta AI | [Voice reply with "Talk or type…" and Stop](https://mobbin.com/screens/a13d716b-b9dc-4775-9934-b5c881b221a3) | Mixed voice/text composer with interrupt |
| Alta | [Listening… with ✕ / ✓](https://mobbin.com/screens/74070b41-75a9-4385-9477-84375ab7b844) | Explicit accept or discard of a voice take |
| SHEIN | [In-chat "Please confirm" card with Confirm / Edit](https://mobbin.com/screens/3397c1eb-98a4-4ec7-8721-9d54db6de531) | Template for "Yani …, doğru mu?" |
| Bolt Food | [Full-width Yes / No under bot message](https://mobbin.com/screens/df1db379-6877-460f-b223-8a0c4f6be317) | Large binary confirmation buttons |

Ubie and K Health were not found on Mobbin.
