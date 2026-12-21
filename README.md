# Önvizit

Pre-visit history taking for one private hospital in Türkiye. A patient sits at a booth before seeing
the doctor, answers questions in Turkish by voice or by typing, reads their own summary back aloud,
and signs it. The summary is shown only to the patient: it is not sent to the doctor, the hospital
information system or anywhere else.

Booth staff start each session with the patient's name and protocol number. Nothing else is asked of
staff.

The sections below describe the cloud deployment. On the hospital's own server (the on-prem pod,
`docs/contracts/onprem-v1.md`) the patient starts alone with the T.C. number, the interview is the same for
everyone, the patient approves their own story, and the result is written to the pre-visit table for the
doctor's side (red is only a column there); see *Moving to the hospital's server* below.

## How a session goes

1. Staff sign in and open a session (name, surname, protocol number, department).
2. The patient reads the aydınlatma metni and gives consent per scope. Health data processing is
   required; AI processing, voice recording and research are separate and optional.
3. The patient describes the complaint in their own words. With AI consent, facts are extracted from
   an anonymised copy of that text.
4. Questions follow from the department's protocol pack. The next question is ranked by the model
   within 800 ms, otherwise the pack's static order is used.
5. Triage is computed by deterministic rules. The model can only flag a case for review
   (`YELLOW_REVIEW`); it can never raise or lower a rule result. A RED result stops the flow and
   shows a fixed script until staff acknowledge it.
6. The patient sees a first-person summary, can correct it, reads it aloud, and signs. The server
   signs the document, triage included, and appends it to a hash-chained audit log.
7. With research consent (only when research is enabled with an ethics approval), an anonymised
   transcript and voice-converted audio are stored for research under a random id with no link to the
   visit; raw voice is deleted at that answer or within 24 h. The patient gets a withdrawal code.

Without AI consent the same flow runs with static question order and no extraction.

## Repository

| Path | What it is |
|---|---|
| `apps/patient-web` | Booth UI (Next.js 16, React 19) and its BFF |
| `apps/ops-web` | Ops console at `ops.<domain>`; Keycloak realm `ops`, WebAuthn required |
| `packages/ui` | Shared design system (Manrope, semantic colours, charts) |
| `packages/protocols` | Protocol DSL, compiler, triage rules, question frontier, event replay |
| `packages/clinical-schemas` | Patient-view summary models |
| `packages/observability` | OTel setup, HTTP metrics middleware, PHI-safe logging |
| `packages/ctl` | `onvizitctl`: the pod's command-line tool (on-prem rebuild) |
| `services/api` | FastAPI + Postgres 16: sessions, event store, consent, signing, audit, ops routes |
| `services/inference` | Model lanes (ranker, extraction), STT/TTS, GPU lifecycle, clip cache |
| `services/metrics` | Read model for the ops console (Prometheus, Loki, Tempo, event store) |
| `services/gateway` | Pod gateway: static panel, security headers, loopback proxy (on-prem rebuild) |
| `tools/devtools` | Developer stand-in servers and contract kits; never in the pod bundle |
| `content/packs` | Department question packs (YAML) |
| `content/clips` | Manifest of pre-rendered Turkish audio clips |
| `knowledge`, `config` | Code tables and the example bootstrap file for the pod (on-prem rebuild) |
| `tests/sim` | Simulator: synthetic personas drive the booth, checks read the logs |
| `evals` | Model evaluation and prompt optimisation |
| `infra` | Compose, Kubernetes, Keycloak realms, observability, OpenBao, AWS, Lambda |
| `docs` | Goals, roadmap, definition of done, contracts, ADRs, SLOs |

The on-prem rebuild (no containers, no internet) is planned in `docs/roadmap/onprem-rebuild.md`; its contract is
`docs/contracts/onprem-v1.md`.

## Running it locally

Requires Docker, `uv` and `pnpm`. `make dev-up` creates `.env` with random secrets on first run;
ElevenLabs and Lambda keys stay empty until you add them.

```bash
make dev-up
```

Booth: http://onvizit.localhost:8080. Ops console: http://ops.localhost:8080.

```bash
make ci-local
```

That runs the same gates as CI except e2e, image scans and nightly jobs.

## Moving to the hospital's server (on-prem pod)

One Linux x86-64 machine; no internet, Docker or PostgreSQL needed. Options and troubleshooting:
`docs/ops/install.md`. `<v>` is the version, `<sha>` the media pack's hash.

1. **Download** `onvizit-<v>-linux-x86_64.run` and its `.sha256` from the GitHub Release of `v<v>` (or the
   `bundle` workflow's artifact for a main build), and the media pack `onvizit-media-<sha>.tar` with its
   `.sha256` (voices and videos are not in git; making it: below). Copy all four to `/var/tmp` on the server.
2. **Check:** `cd /var/tmp && sha256sum -c onvizit-<v>-linux-x86_64.run.sha256 onvizit-media-<sha>.tar.sha256`
3. **Install:** `sudo sh onvizit-<v>-linux-x86_64.run --local-db --media onvizit-media-<sha>.tar`
   It asks for the first admin's work alias, then prints the booth and admin panel links and a one-time
   password. (`--local-db`: the bundled PostgreSQL; the hospital's own: `docs/ops/install.md`.)
4. **Sign in** to the admin panel with that password; set a new one and the authenticator code.
5. **Addresses:** *Ayarlar*: for speech-to-text, text-to-speech, the appointment service and the model, enter
   the address and key, press *Bağlantıyı dene*, then *Bunu kullan*.
6. **Forms and ICD lists:** upload each department's examination form and the ICD-10 / ICD-11 lists.
7. **Accept:** add the three test patients on *Test hastaları* (one per department), then
   `sudo onvizitctl acceptance` prints a pass/fail table. Open the booth link on each kiosk in Chrome.
8. **Find issues:** *Görüşme izleri* (admin role only) shows each conversation as an anonymised trace: the
   question asked, the patient's de-identified reply, how it was read, the model calls. Filters, the questions
   most often unread or re-asked, and a JSONL download; no link to the visit, kept 90 days (*Ayarlar*).
   *Gecikmeler* on the same page shows p50 / p95 per day for the model, clips, live speech and speech to text;
   *Satır bildirimleri* lists problems reported at the booth (switch on with `reports.enabled` once its texts
   are signed) with a link to the line in *Sorular* to make its clip again.

**After any container restart:** `/opt/onvizit/bin/onvizitctl boot` (owner decision 109; the services do not
start on their own in a container without systemd).

**Upgrade:** `sudo sh onvizit-<new>-linux-x86_64.run --upgrade` (add `--media <pack>` when the new version
names another clip manifest). **Roll back:** `sudo /opt/onvizit/current/install.sh --rollback`.
**Back up:** `sudo onvizitctl db backup`. **Voices or videos only:** `sudo onvizitctl media import - < <pack>`
then `sudo onvizitctl restart`; the same pack again changes nothing.

**Making the media pack** (once per clip manifest, on a machine with this checkout):

```sh
# on the current cloud server: the clip folder of the inference container
docker exec onvizit-inference-1 tar -C /var/lib/onvizit -cf - clips > clip-store.tar
# on the build machine, after copying clip-store.tar there
mkdir clip-store && tar -C clip-store -xf clip-store.tar
python3 scripts/bundle/collect_clips.py export --clips clip-store --manifest content/clips/manifest.json --out clip-export
scripts/bundle/media_pack.sh --clips clip-export --videos <lip-sync render folder>   # dist/onvizit-media-<sha>.tar
```

The render folder holds the lip-synced line videos as `<text sha>.mp4`; every one is checked against
`assets/mascot/line_videos.json` and every clip against `content/clips/manifest.json`. Original masters
(decision 110) travel beside the playback copies and are restored with them (`--masters DIR`; the pack then
grows to hundreds of MB or more: `docs/ops/install.md`, *Voices and videos*).

## Models

- Language model: `Qwen/Qwen3-30B-A3B-Instruct-2507` on vLLM with guided JSON decoding. It runs on a
  Lambda Cloud GPU that starts when staff sign in and is terminated after 20 minutes idle.
- Speech to text: ElevenLabs `scribe_v2_realtime`, Turkish.
- Text to speech: ElevenLabs `eleven_multilingual_v2`. Every scripted sentence is rendered once and
  cached by content hash; the booth never synthesises scripted text live. Every request, pre-rendered
  or on demand, pins the same calm voice settings (stability 0.75, similarity 0.8, style 0, speaker
  boost, speed 1.0, fixed seed; `ONVIZIT_TTS_*`), and a clip rendered with other settings is
  re-rendered rather than reused.

Only anonymised text is sent to the model: names, protocol number, T.C. kimlik no, phone, e-mail,
address and date of birth are removed first. See `docs/adr/0002-models.md`.

## Safety and quality gates

- P1–P15 safety properties (`docs/contracts/safety-properties.md`) are property-tested.
- Coverage gates: api ≥ 85%, protocols ≥ 95%, triage 100% branch.
- `scripts/ci/no_placeholders.sh` fails the build on mock, demo or placeholder data in shipped code.
- Egress allow-list, metrics catalogue, gitleaks, semgrep (with PHI rules), trivy, axe and Playwright
  run on every pull request.

## Before a pilot

- Every question, threshold and triage rule in `content/packs` needs clinical sign-off.
  `PackRegistry.unsigned_values()` lists what is still unsigned.
- The production domain replaces `*.saglik.example`.

## Further reading

- `docs/GOALS.md`, `docs/ROADMAP.md`, `docs/DEFINITION_OF_DONE.md`
- `docs/contracts/` for the API, UI and safety contracts
- `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`
