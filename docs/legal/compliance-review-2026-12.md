# Önvizit: technical compliance review (December 2026)

Date: 2026-12-14. Audience: the hospital's lawyer (hukuk müşaviri) and data protection officer (KVKK irtibat
kişisi / veri koruma görevlisi).

**This is not legal advice and not a sign-off.** It describes what the code in this repository does today, where
each piece of data goes, and the gaps an engineer can see. Statements about the law are the engineering team's
reading, given so counsel can check them. They must be confirmed by counsel before anyone relies on them. Where
the text says "verify", the engineering team is not sure.

Owners in section 10 are roles, never persons.

Sources in the repository: `services/api` (state, consent, signatures, research), `services/inference` (all
model, speech and voice calls), `services/metrics` and `apps/ops-web` (ops console), `apps/patient-web` (booth),
`infra/` (compose, AWS pod, Lambda GPU, Cloudflare tunnel, Keycloak, OpenBao, observability),
`infra/egress-allowlist.yaml` (every outbound host and its purpose), `docs/contracts/api.md`.

---

## 1. What the system processes

| Data | Where it is stored | Protection today | Kept for |
|---|---|---|---|
| Patient first name, last name, protocol number (typed by staff at session start) | `pii_vault` (PostgreSQL), envelope-encrypted with an OpenBao transit key | Encrypted at rest; never in logs or metrics; never shown in the ops console | Indefinitely (table is append-only, see 4.5) |
| Answers, story text, summary, triage, red flags (health data, KVKK art. 6 special category) | `events` (append-only, per-session hash chain); free text in `pii_vault` | Hash chain (tamper-evident); free text encrypted | Indefinitely |
| Consent ledger: scope, grant or withdrawal, terms version, hash of the text shown, time, actor | `consent_ledger` (append-only) | Each row is also written to the hash-chained `data_access.v1` audit stream (added in this change) | Indefinitely |
| Signed document (summary, consents, attestations) and the drawn signature image | `signed_documents` + `pii_vault` + object storage (`signatures/…png`) | Ed25519 signature by the hospital's OpenBao key; payload hash; SSE at rest | Indefinitely; a due date is now computed from `ONVIZIT_RECORD_RETENTION_YEARS` but nothing is destroyed |
| Raw intake voice (only with voice consent and research available) | Object storage `intake/` | SSE at rest | Deleted at the research answer, at withdrawal, or after 24 h |
| Research record (only with separate research consent and an ethics approval reference) | Object storage `research/<random id>/`, row in `research_records` | No session id, no name, no protocol number; pattern-based text anonymisation; voice converted to a stock voice | Until withdrawn with the code, or `ONVIZIT_RESEARCH_RETENTION_DAYS` (unset = no automatic deletion) |
| Audit streams `admin_audit.v1`, `data_access.v1`, MEDLOG (model call records) | PostgreSQL, append-only hash chains | Ids and codes only, no PHI by design | Indefinitely |
| Operational logs, metrics, traces, error reports | Loki, Prometheus, Tempo, GlitchTip on the same pod | Redaction filter (`onvizit_obs.redaction`); no PHI by design | Loki 30 days, Prometheus 30 days, Tempo 14 days, GlitchTip 30 days |
| Dynamic text-to-speech clips (booth reads text aloud, including the patient's own summary when the AI consent was given) | Inference clip store (object storage / disk), key = sha256 of the text, marked as session clips | Served only to a booth session holding a cookie; never cached by the browser | 30 days (`ONVIZIT_SESSION_CLIP_RETENTION_DAYS`), then deleted; pre-rendered static clips (no patient data) are kept |

---

## 2. KVKK (Law 6698)

### 2.1 Special-category data and the legal basis

What the code does: the booth asks for four separate, unticked consents (`apps/patient-web` consent screen,
`services/api/consent.py`):

- `health_data_processing`: required to continue;
- `ai_processing_cross_border`: optional; without it, no text or audio leaves Türkiye for the language model or
  speech service (the booth works without the assistant);
- `voice_recording`: optional;
- `research`: asked separately after signing, only when research is enabled and an ethics approval reference is
  set; the read-aloud passage has its own line (`research_passage`).

Each grant stores the terms version and the sha256 of the exact text shown, with the time and the language of the
text (`<version>:<lang>` for non-Turkish texts).

Points for counsel:

- Since the 2024 amendment (Law 7499), art. 6 allows health data to be processed without explicit consent by
  persons under a duty of confidentiality for medical diagnosis, treatment and care. The booth instead makes
  explicit consent a condition of the pre-visit interview (`health_data_processing` is required). If the hospital
  relies on art. 6(3) for the care purpose, the required consent is a different legal basis. A required consent
  may also not be "freely given". **Decision for counsel:** which basis applies to the care-purpose processing,
  and whether the consent wording must change (needs sign-off; the code does not change it).
- Explicit consent stays the right basis for the optional purposes: AI assistant, voice recording, research.
- The Board's decision on adequate measures for special-category data (2018/10) expects, among other things,
  encryption, access logging, two-factor access for staff and periodic access review. The code has encryption at
  rest (vault, SSE), hash-chained access audit, security-key-only ops login (WebAuthn) and an access review
  screen. Staff booth login is ordinary Keycloak login (no second factor enforced by the code). **Verify** whether
  the hospital's staff identity provider adds the second factor.

### 2.2 Information notice (aydınlatma metni)

The booth shows a short notice and a longer text (`apps/patient-web/src/i18n/*.ts`, `consent.text`). Compared
with what the Communiqué on the information obligation (Aydınlatma Yükümlülüğü Tebliği) asks for, the engineering
reading is that the text does **not** state:

- the controller's identity and contact details (it says "hastane");
- the legal basis for each purpose;
- the recipients and the countries data goes to (it says "yurt dışındaki bir yapay zekâ hizmeti"; it does not
  name the United States, the GPU provider, the speech provider, or the edge/TLS provider; see section 3);
- that, with the AI consent, the patient's **voice** is sent abroad for speech-to-text (the voice line says the
  voice is turned into text and recorded, not where);
- retention periods;
- that, with the AI consent, the summary may be read aloud by a speech service abroad (G3; the booth no longer does this without that consent).

**Needs sign-off** (patient-facing wording; not changed by this work): a revised notice per language, reviewed by
counsel, then re-hashed (the text hash in the ledger changes with it, which is intended).

### 2.3 VERBİS

The hospital, as controller, must register in VERBİS and keep its personal data inventory current. Önvizit adds
processing activities the inventory must list: pre-visit interview (health data, identity), AI-assisted
interpretation (cross-border), voice recording, research corpus, audit logs. The processors and countries are in
section 3. Nothing in the code registers anything; this is an action for the controller.

### 2.4 Retention and destruction policy (saklama ve imha politikası)

Today:

- Raw intake audio: 24 h at most (code-enforced).
- Research records: deleted on withdrawal; automatic deletion only when `ONVIZIT_RESEARCH_RETENTION_DAYS` is set
  (added in this change; unset = never, and the ops screen says "Belirlenmedi").
- Care records (events, vault, ledger, signed documents, signature images, audit): **no deletion at all**. The
  tables are append-only by database trigger, so destruction would need a deliberate, recorded procedure (for
  example crypto-shredding of per-record keys, which the current single transit key does not allow). The staff
  record view now shows a due date from `ONVIZIT_RECORD_RETENTION_YEARS` (unset = none) and says destruction is
  manual.
- On-demand TTS clips: deleted after 30 days (configurable); browsers are told not to keep them. Clips rendered before this change carry no session mark and are not purged (one-off clean-up, see A7).

**Decision for counsel and the controller:** the retention period of the pre-visit record (is it part of the
medical record, and if so which archive rules apply?), the research retention period from the ethics approval,
and an approved destruction method with a periodic destruction schedule (the Regulation on deletion, destruction
or anonymisation of personal data asks for one, with destruction at most every six months: **verify**).

### 2.5 Data subject rights (art. 11)

- Withdrawal of consent: at the booth during the session; research with the printed code at any time (deletes
  the record). Withdrawing research by the session route is now refused, because it could not delete the
  unlinked record (fixed in this change).
- Access, correction, deletion requests: **no tooling**. Staff can now read a session's acceptance and signature
  record (`GET /api/v1/sessions/{id}/records`), but there is no search by patient, no export, no deletion or
  correction workflow, and the booth sessions are not linked to the hospital's patient master record. Requests
  would have to be handled by the platform operator with database access, which is itself a risk.
- Breach notification (72 hours to the Board): the code has alerts for platform health, not a breach process.

---

## 3. Cross-border transfer (KVKK art. 9 as amended in 2024)

### 3.1 The law as the engineering team reads it (verify)

Since 1 June 2024 (consent-based transfers allowed until 1 September 2024), a transfer abroad needs, in this
order: an adequacy decision; or appropriate safeguards (the Board's standard contract, notified to the Authority
within five business days of signing; binding corporate rules; or a written undertaking approved by the Board);
or, only for incidental (arızi) transfers, one of the listed exceptions, explicit consent among them. The booth's
transfers are systematic, not incidental. **So the patient's AI consent alone is probably not a sufficient basis
for these transfers.** Standard contracts with each recipient would be needed. The engineering team knows of no
adequacy decision covering the United States.

The anonymiser (`services/api/anonymise.py`, `services/inference/pii.py`) removes names, the protocol number, ID,
phone, e-mail, addresses and dates from text before it leaves. It is pattern-based. Free-text health narratives
can still identify a person (occupation, relatives, rare events), so the text should be treated as **personal
data**, not anonymous data.

### 3.2 Data flows

| # | Flow | Recipient and location | Patient data? | Basis today | Note |
|---|---|---|---|---|---|
| F1 | Everything the booth and staff browser send and receive (names typed by staff, answers, audio stream, summary, signature) | **Cloudflare** tunnel. TLS ends at Cloudflare's edge, then goes over the tunnel to the pod. Cloudflare is US-headquartered with a global edge; the edge location depends on the client. | **Yes, everything, in clear at the edge** | None recorded | Quick tunnels (`trycloudflare.com`) have no contract at all. A named tunnel under a contract with a DPA is the minimum. Ending TLS on the pod would avoid it. |
| F2 | Application, database, vault, object storage, logs, Grafana, GlitchTip | **AWS EC2, eu-central-1 (Frankfurt)**, single pod; Grafana and GlitchTip run on the same pod and are not routed publicly | Yes (all stored data) | Hosting outside Türkiye | Frankfurt is abroad. Storage abroad is itself a transfer. For a public hospital, the Presidential Information and Communication Security Guide expects critical data to stay in Türkiye (**verify** its reach for this hospital). |
| F3 | Language-model calls (story reading, question ranking, summary helpers) | **Lambda Cloud** on-demand GPU, default regions `us-east-1, us-west-1, us-west-2, us-south-2, us-west-3` (`ONVIZIT_GPU_REGIONS`); TLS certificate for the node's `sslip.io` name | Yes: anonymised (pseudonymised) health text, only with `ai_processing_cross_border` | Patient consent only | ADR 0001 already says: move the GPU to eu-central-1 or get explicit approval. Neither has happened. `sslip.io` resolves the node name (metadata, no patient data). |
| F4 | Speech-to-text (realtime) | **ElevenLabs** (`api.elevenlabs.io`, US company; processing region not configured in code) | **Yes: the patient's raw voice**, only with voice + AI consent | Patient consent only | Voice is personal data; the content is health data. Not anonymised before sending. |
| F5 | Text-to-speech of scripted prompts | ElevenLabs | No (fixed texts) | n/a | |
| F6 | Text-to-speech of the patient's own summary ("Dinle" on the read-back screen) | ElevenLabs | Yes: the summary text, **only with `ai_processing_cross_border`** (the api builds the text and refuses without it) | Patient consent only | G3 fixed; clips deleted after 30 days. |
| F6b | Text-to-speech of other dynamic booth texts (intro steps, RED script, assistant chat bubbles when the speaker is on) | ElevenLabs | Chat bubbles (which can repeat the patient's words) **only with `ai_processing_cross_border`**; without it only fixed texts: the booth's own intro and RED lines and signed static texts (booth phrases, pack questions, RED scripts) | Patient consent for session text; fixed texts carry no personal data | G14 fixed: the speaker toggle is hidden without the consent and the api refuses other text. |
| F7 | Voice conversion of research audio (speech-to-speech to a stock voice) | ElevenLabs | Yes: raw intake voice, only with research consent | Research consent | The converted audio keeps the words: a name spoken aloud stays in the research audio (gap G5). |
| F8 | GPU lifecycle (launch/terminate) | Lambda Cloud API | No (instance metadata) | n/a | |
| F9 | Container images, model weights | GitHub Container Registry, Hugging Face | No | n/a | |
| F10 | Staff and ops identity (Keycloak) | On the pod (F2) | Staff identities, not patients | n/a | Keycloak's public pages also go through F1. |

---

## 4. Ministry of Health (Sağlık Bakanlığı) rules on personal health data; e-Nabız and HBYS

- The Regulation on Personal Health Data (Kişisel Sağlık Verileri Hakkında Yönetmelik, 2019) and the Ministry's
  information security rules apply to the hospital's processing. The engineering team cannot say which articles
  bind a pre-visit tool that is not a hospital information system; **counsel to confirm**.
- **No integration exists.** There is no HBYS (hospital information system), e-Nabız, MEDULA or FHIR link. The
  FHIR export was removed in migration 0003. The summary is shown to the patient and to booth staff only.
- Consequence: if clinicians use the summary in care, it arguably becomes part of the medical record, but it
  lives outside the HBYS and outside the Ministry's reporting. Either the hospital decides the summary is a
  working note that is not part of the record (and sets a short retention), or it must reach the HBYS through an
  integration that meets the Ministry's conformance rules (SKRS codes, HBYS vendor conformance, e-Nabız data
  submission is the HBYS's duty). **Decision for the controller and counsel.**
- Staff identity: booth sessions are opened by a staff account; there is no link to the hospital's staff
  directory, so "which staff member saw which patient" relies on Keycloak accounts being personal and current.

---

## 5. Research

What the code does:

- Research is off unless both `ONVIZIT_RESEARCH_ENABLED=true` and `ONVIZIT_ETHICS_APPROVAL_REF` are set; the
  reference is written into the session's event chain with the answer.
- Research consent is separate from care consent: its own scope, own text hash, asked after signing, "your care is
  not affected" on the screen; the passage recording is a further separate line.
- The research record has a random id, no session id, no name or protocol number, the date only. The only way
  back is the withdrawal code, stored as two domain-separated hashes.
- New in this change: the ops "Araştırma" screen lists records with their consent version, which anonymisation
  rules ran, the voice conversion outcome and the retention due date; transcripts and clips open only for the
  admin role `platform_operator` (owner decision 2026-12-14: research access is the admin role, there is no
  separate researcher role or panel); every view and play is audited; records failing the consent check are
  hidden and reported.

Gaps:

- **G4 Ethics approval content is not checked.** Any non-empty reference turns research on. The approval's
  scope (purposes, data items, retention, who may access) is not encoded; the retention period has to be set by
  hand.
- **G5 Anonymisation standard.** The text anonymiser is pattern-based, with no re-identification risk assessment
  (k-anonymity or similar). The record keeps quasi-identifiers: exact date, department, language, triage level and
  coded answers. In a single hospital with low daily volumes, date + department can single out a patient. The
  converted audio keeps every spoken word. Under KVKK, anonymised data is outside the law only if it cannot be
  linked back with reasonable effort; the Board's anonymisation guide describes the expected methods. Until a
  method is approved, the corpus should be treated as pseudonymised personal data (KVKK applies in full).
- **G6 Withdrawal-code hashes are unkeyed.** The 12-character code (about 58 bits) is hashed with plain sha256.
  Someone with full database access and a large compute budget could brute-force a code from the consent ledger
  and so link a session to its research record. A keyed hash (HMAC with a key held in OpenBao) would close this.
  **Fixed 2026-12-14** (keyed hashes, see section 9).
- Research data is transferred abroad for voice conversion (F7); the ethics application must say so.

---

## 6. Electronic signature (Law 5070) and what the booth signature is

What the code does (`services/api/booth_service.py` `sign`, `signing.py`): the patient draws a signature on the
screen (PNG). The server builds a canonical JSON document (summary, read-back text, consents with text hashes,
attestations, signature image hash, times) and signs it with an Ed25519 key held in OpenBao (the hospital's
system key, not the patient's). The signature, payload hash and image hash go into the session's hash chain.

Reading for counsel (verify):

- This is **not** a secure electronic signature (güvenli elektronik imza) under Law 5070: there is no qualified
  certificate and no secure signature-creation device in the patient's sole control. It does not have the effect
  of a handwritten signature (5070 art. 5) and is not a "senet" under the Code of Civil Procedure.
- It is an electronic record with a drawn signature image, sealed for integrity by the hospital's key. Its value is
  as evidence (free assessment by the court), supported by the hash chain, the audit trail and the stored text
  hashes.
- For KVKK, explicit consent has no form requirement, but the controller carries the burden of proof. The record
  now shows each consent with its text hash, time, language and an audit-chain check, which helps.
- If any form signed at the booth must legally be in writing (for example consent to a medical intervention),
  the booth signature is not enough. The booth today collects an attestation that the summary is correct and an
  acknowledgement of the notice, not consent to treatment.

---

## 7. Is the triage software a medical device? (TİTCK, MDR)

Türkiye applies the EU Medical Device Regulation 2017/745 through the Medical Device Regulation (Tıbbi Cihaz
Yönetmeliği, 2021), supervised by TİTCK. Software is a medical device when its intended purpose is medical.

What the software does that a regulator could see as a medical purpose:

- it computes a triage level (RED / YELLOW / GREEN) and red flags from the patient's answers and alerts staff on
  RED;
- it chooses which questions to ask from a hidden differential diagnosis score (`ddx_scorer`) and a decision model;
- it summarises and interprets free text with a language model.

Under MDR Annex VIII Rule 11, software that provides information used to take decisions with diagnostic or
therapeutic purposes is at least class IIa, and higher if a wrong decision could cause serious harm. Prioritising
or alerting on urgency looks like such a decision. The software is not CE-marked and not registered in ÜTS.
MDCG 2019-11 is the usual guide to qualification and classification.

**Decision for counsel, the clinical lead and the controller:** obtain a regulatory qualification opinion (device
or not, class) before use with real patients beyond a supervised study. If it is a device and used before
certification, the use would have to be a clinical investigation (TİTCK approval and an ethics committee).
Turning triage alerts and the DDx scorer off would narrow the intended purpose, but does not settle the question
alone.

---

## 8. Audit log retention, the 5651/BTK timestamp question, accessibility

### 8.1 Audit logs

- Audit streams (`admin_audit.v1`, `data_access.v1`), the per-session event chains and MEDLOG are hash chains in
  PostgreSQL, append-only by trigger, kept forever. `GET /internal/ops/chains` verifies them.
- New in this change: every consent ledger row is in `data_access.v1`; staff reading a patient's record and
  every research view or play are audited.
- Write-once (added 2026-12-14): besides the refusal triggers, the application role that owns these tables holds no
  `UPDATE`, `DELETE` or `TRUNCATE` privilege on them (migration 0007), so a change needs a deliberate DDL step or the
  database superuser. No AWS resource (no S3 Object Lock) is involved.
- Daily chain-head checkpoints (added 2026-12-14): the head of every chain is recorded once a day in a write-once
  table and checked against the chains by `GET /internal/ops/chains`, so a consistent rewrite of a whole chain
  after a checkpoint is detected. With `ONVIZIT_TSA_URL` set, each day's checkpoint digest gets an RFC 3161
  time-stamp from a qualified time-stamp provider, which anchors it outside the database (A18 tooling ready;
  the provider subscription is not in place yet, so the status is "not configured").
- Gaps: event timestamps come from the server clock. Until a time-stamp provider is configured, the checkpoints
  sit in the same database, so a superuser could rewrite chains and checkpoints together. Operational logs (Loki)
  are kept 30 days; there is no decision on how long audit logs must be kept.

### 8.2 Law 5651 and BTK-approved timestamps

- Law 5651 (internet publications) puts log duties on access providers, hosting providers and public-use
  providers (toplu kullanım sağlayıcı: for example a hospital that offers guest Wi-Fi). Their traffic or IP
  assignment logs must be kept for a set period and made tamper-proof with a timestamp from an authorised
  timestamp provider (an electronic certificate service provider, ESHS). **Engineering reading (verify):** the
  booth application gives no one internet access, so 5651 log duties most likely sit with the hospital network
  (guest Wi-Fi), not with Önvizit.
- Separately, anchoring the audit chain heads with a qualified RFC 3161 timestamp from a Turkish ESHS (for example
  daily) would make the audit trail much stronger as evidence. That is a recommendation, not a known legal duty.

### 8.3 Accessibility

What exists: voice and typed modes; Turkish, English, Arabic (right-to-left) and Russian; large touch targets
(44 px, 72 px on the booth); automated accessibility checks (axe) in the booth and ops end-to-end tests; the
booth reads the summary aloud for patients who gave the AI consent (patients without it read the text on screen).

Gaps: no Turkish Sign Language support; no formal WCAG conformance statement; no testing with assistive-technology
users. Disability law (Law 5378) and the national accessibility rules for public services may apply to a public
hospital; **counsel to confirm** which standard (WCAG 2.1 AA is the usual reference).

---

## 9. Gaps found in the code

| Id | Gap | Status |
|---|---|---|
| G1 | Research withdrawn by the session route left the research record in place without consent | **Fixed** (route refuses; withdraw by code) |
| G2 | Consent ledger rows were not tamper-evident | **Fixed** (each row in the `data_access.v1` hash chain; staff record view checks it) |
| G3 | The patient's own summary was sent to ElevenLabs (US) for read-aloud without checking the AI cross-border consent, and every dynamic clip was kept forever | **Fixed** (owner decision 2026-12-14: gate on consent + 30-day clips). "Dinle" is shown and served only with the AI consent; the api builds the text and refuses otherwise. On-demand clips are deleted after 30 days and not cached by browsers; static clips unaffected. Remaining: clips rendered before the change have no session mark (A7) |
| G14 | Assistant chat bubbles, which can repeat the patient's words, were spoken through the same speech service without checking the AI consent | **Fixed** (owner decision 2026-12-14: same rule). Speaker toggle shown only with the consent; the booth BFF sends only its own fixed texts to the speech service directly; any other text goes through the api, which speaks it with the consent or, without it, only when it is a signed static text |
| G4 | Ethics approval scope not encoded; any reference enables research | Open |
| G5 | Anonymisation is pattern-based; quasi-identifiers kept; spoken names stay in converted audio | Open |
| G6 | Withdrawal-code hashes are unkeyed (brute-force link possible with full DB access) | **Fixed** (2026-12-14: HMAC from the OpenBao transit key `withdrawal-codes`, domain-separated per table; codes issued before still work; old research records are re-keyed by the daily job or at next use, which breaks the link; the ledger's old rows keep their unkeyed hash because the ledger is write-once) |
| G7 | No destruction mechanism for care records (append-only tables, one transit key) | Open (due date shown; destruction manual) |
| G8 | No data-subject access, export or correction tooling | Open |
| G9 | All traffic decrypted at the Cloudflare edge; quick tunnels without a contract | Open (config and contract) |
| G10 | LLM GPU in US regions by default | Open (config: `ONVIZIT_GPU_REGIONS`, or move to eu-central-1) |
| G11 | Notice text lacks controller identity, legal bases, recipients and countries, retention; voice abroad not said | Open, **needs sign-off** (patient-facing wording) |
| G12 | Built-in dev database password accepted outside dev | **Fixed** (refused in staging and production) |
| G13 | The live pod runs `ONVIZIT_ENV=staging` (pod default), so production-only refusals (for example unreviewed translations) do not apply | Open (operator decision before real patients) |

---

## 10. Open actions (owners by role)

| # | Action | Owner (role) |
|---|---|---|
| A1 | Decide the legal basis for care-purpose processing (art. 6(3) or explicit consent) and whether a required consent stays | Hukuk müşaviri, veri koruma görevlisi |
| A2 | Rewrite the information notice per language (controller, bases, recipients, countries, retention, voice abroad, read-aloud); counsel review; then deploy and re-hash (**needs sign-off**) | Veri koruma görevlisi, hukuk müşaviri; platform operatörü for deployment |
| A3 | Sign the Board's standard contracts (or other art. 9 safeguards) with each recipient in section 3 (Cloudflare, AWS, Lambda Cloud, ElevenLabs) and notify the Authority within five business days; or remove the flow | Hukuk müşaviri, satın alma birimi |
| A4 | Decide whether hosting in Frankfurt is acceptable or data must stay in Türkiye (check the Information and Communication Security Guide for this hospital) | Bilgi işlem müdürü, hukuk müşaviri |
| A5 | Move the GPU to a region the hospital approves (`ONVIZIT_GPU_REGIONS`) or obtain written approval for US processing | Platform operatörü, veri sorumlusu temsilcisi |
| A6 | Replace quick tunnels with a contracted named tunnel, or end TLS on the hospital's own edge | Platform operatörü, bilgi işlem müdürü |
| A7 | G3 and G14 are fixed in code. Delete the on-demand clips rendered before the change (clip objects not listed in `content/clips/manifest.json`), once. **Tooling ready; run once**: `python -m onvizit_inference.voice.purge_legacy` (dry run by default, `--apply` deletes, counts only; command in `infra/aws/README.md`, "One-off: legacy TTS clip clean-up") | Platform operatörü (four-eyes) |
| A8 | Approve a retention and destruction policy (pre-visit record, signatures, audit logs, research); set `ONVIZIT_RECORD_RETENTION_YEARS` and `ONVIZIT_RESEARCH_RETENTION_DAYS`; design the destruction procedure (G7) | Veri sorumlusu temsilcisi, arşiv birimi, veri koruma görevlisi; yazılım ekibi for G7 |
| A9 | Update VERBİS and the personal data inventory with the Önvizit activities and recipients | Veri koruma görevlisi |
| A10 | Decide whether the summary is part of the medical record; if yes, plan an HBYS integration meeting Ministry conformance | Başhekimlik, bilgi işlem müdürü, hukuk müşaviri |
| A11 | Obtain a medical-device qualification and classification opinion (MDR Rule 11, MDCG 2019-11); until then limit use to a supervised study approved by an ethics committee (and TİTCK if required) | Klinik sorumlu hekim, hukuk müşaviri, kalite birimi |
| A12 | Obtain ethics committee approval for the research corpus naming: data items, cross-border voice conversion, retention, who may read transcripts and clips (the admin role `platform_operator`, see A15); then set `ONVIZIT_ETHICS_APPROVAL_REF` and the retention period | Araştırma yürütücüsü, etik kurul |
| A13 | Approve an anonymisation method (coarser dates, k-anonymity threshold, audio content redaction or text-only corpus) before any data leaves the research team (G5) | Araştırma yürütücüsü, veri koruma görevlisi; yazılım ekibi |
| A14 | Key the withdrawal-code hashes (HMAC with an OpenBao key) (G6). **Done in code** (2026-12-14); the platform operator runs `openbao-init` once on deploy (creates the key) | Yazılım ekibi |
| A15 | ~~Create the `researcher` role in the live ops realm~~ **Resolved by owner decision 2026-12-14**: research access is the admin role `platform_operator`; there is no separate researcher role or panel. Every corpus view, transcript view and clip play is audited with the operator's identity; the consent check, ethics reference requirement and no-store headers are unchanged | Platform operatörü |
| A16 | Data-subject request procedure and tooling (access, export, correction, deletion) (G8); breach response procedure (72 h) | Veri koruma görevlisi; yazılım ekibi |
| A17 | Confirm the staff second factor in the staff identity provider | Bilgi işlem müdürü |
| A18 | Decide audit log retention; consider daily qualified timestamps on chain heads from a Turkish ESHS. **Tooling ready** (2026-12-14): write-once tables, daily chain-head checkpoints and an RFC 3161 client; to do: choose an ESHS (BTK-authorised) time-stamp subscription and set `ONVIZIT_TSA_URL` (and credentials) as in `infra/aws/README.md`; the retention decision stays open | Veri koruma görevlisi, bilgi işlem müdürü; platform operatörü for the configuration |
| A19 | Confirm 5651 duties sit with the hospital network (guest Wi-Fi), not the booth | Hukuk müşaviri, bilgi işlem müdürü |
| A20 | Accessibility: choose the conformance target, test with assistive-technology users, decide on sign language support | Kalite birimi, hasta hakları birimi |
| A21 | Set `ONVIZIT_ENV=production` on any deployment that serves real patients, and replace the `*.saglik.example` hostnames in `infra/k8s/overlays/*/params.env` | Platform operatörü |
