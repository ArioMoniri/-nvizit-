# Dead code: first sweep (2026-12-22)

The owner wants the on-prem kit and the code base free of dead code. This first sweep removes only what is
clearly unreferenced **and** sits in no file that an open pull request touches (#254, #260, #262, #271, #279,
#281, #282, #285 and the branch `claude/release-gaps`; `claude/site-safety`, `claude/form-fill` and
`claude/kiosk-nocert` had no branch on GitHub yet). The rest is listed here for a second sweep once those
are merged. Never candidates: signed content, revision records, earlier-revision tests and pins, migrations.

How it was found (repeat it for the second sweep):

```sh
uv run --no-project --with vulture vulture --min-confidence 80 services/*/src packages/*/src evals/onvizit_evals scripts tools
uv run --no-project --with vulture vulture --min-confidence 60 ...          # the wider, noisier list
npx knip@5 --config <knip.json> --reporter compact   # workspaces apps/patient-web, apps/ops-web, packages/ui;
                                                    # entries: Next.js app files, instrumentation.ts,
                                                    # proxy.ts, tests/**; tsup plugin off
```

## Counts

| Tool | Findings | Removed now | Kept (not dead) | For the second sweep |
| --- | --- | --- | --- | --- |
| vulture ≥ 80 % (Python) | 3 | 0 | 3 (callback signatures, below) | 0 |
| vulture ≥ 60 % (Python) | 623 | 0 | most: FastAPI routes, pydantic validators, fixtures, protocol members | 623 to review by hand |
| knip: exports referenced nowhere (TS) | 3 | 0 | 0 | 3 (all in files open PRs touch) |
| knip: exports no other file imports (TS) | 141 | 0 | | 141 (drop the `export`) |
| knip: unused files / dependencies | 2 / 0 | 0 | 2 (`scripts/bundle/static_export.test.mjs` runs under `node --test`; `scripts/tests/semgrep/phi.ts` is a semgrep fixture) | 0 |
| superseded code in this change | 1 | 1 | | |

Removed now: the release loop at the end of `install.sh --upgrade` (replaced by `onvizitctl release prune`,
which is tested and audited). The kit itself lost every part the server never runs (see the PR and
`docs/ops/install.md`, *What the bundle holds*).

## Kept: vulture ≥ 80 %

| Where | Name | Why it stays |
| --- | --- | --- |
| `evals/onvizit_evals/optimise.py:158` | `pred_name`, `pred_trace` | GEPA calls the metric with these keyword arguments |
| `packages/observability/src/onvizit_obs/error_tracking.py:108` | `crumb` | Sentry's `before_breadcrumb(crumb, hint)` signature |

## Second sweep: TypeScript exports referenced nowhere

| File | Name | Open PR touches it |
| --- | --- | --- |
| `apps/ops-web/src/onprem/nav.ts` | `RECORD_VIEWERS` | yes |
| `apps/patient-web/src/chat/useConversation.ts` | `AskOf` | yes |
| `apps/patient-web/src/stage/icons.tsx` | `GlyphName` | yes |

## Second sweep: TypeScript exports no other file imports

knip finds no import of these names outside their own file (tests included); each is used inside its file,
so only its `export` is unneeded. "PR" marks a file an open pull request
touches.

| File | Names | PR |
| --- | --- | --- |
| `apps/ops-web/src/components/ResetStats.tsx` | `resetText` | yes |
| `apps/ops-web/src/components/Shell.tsx` | `activeTab` | yes |
| `apps/ops-web/src/components/ShortId.tsx` | `shortId` |  |
| `apps/ops-web/src/components/TrendPanels.tsx` | `TS_RANGE_OPTIONS` |  |
| `apps/ops-web/src/lib/adminApi.ts` | `CSRF_HEADER` | yes |
| `apps/ops-web/src/onprem/authMode.tsx` | `useAuthMode` |  |
| `apps/ops-web/src/onprem/i18n.tsx` | `LANGS` | yes |
| `apps/ops-web/src/onprem/nav.ts` | `PANEL_PAGES` | yes |
| `apps/ops-web/src/screens/Access.tsx` | `inactivity` | yes |
| `apps/ops-web/src/screens/Errors.tsx` | `errorsSentence` | yes |
| `apps/ops-web/src/screens/Models.tsx` | `headroomText` | yes |
| `apps/ops-web/src/screens/Overview.tsx` | `monitorCounts`, `monitorMeta`, `MonitorTable` |  |
| `apps/ops-web/src/screens/Research.tsx` | `errorText` | yes |
| `apps/ops-web/src/screens/Safety.tsx` | `agreementRate` |  |
| `apps/ops-web/src/screens/onprem/Connections.tsx` | `SECRET_TR`, `ENDPOINT_TR`, `PROBE_CODE_TR`, `certLine`, `CertificatesCard`, `SloCard`, `ModelEvalCard` | yes |
| `apps/ops-web/src/server/metrics.ts` | `inFlight` |  |
| `apps/ops-web/src/server/oidc.ts` | `redirectUri` |  |
| `apps/patient-web/src/chat/ChatHeader.tsx` | `FEW_LEFT` |  |
| `apps/patient-web/src/chat/CollectedPanel.tsx` | `FRESH_MS`, `CollectedList` |  |
| `apps/patient-web/src/chat/Composer.tsx` | `appendWords`, `MAX_RECORDING_S` |  |
| `apps/patient-web/src/chat/Waveform.tsx` | `BARS` |  |
| `apps/patient-web/src/chat/answer.ts` | `OPTIONS_ALL`, `EXAMPLE_LIMIT`, `dateLabel`, `fold` |  |
| `apps/patient-web/src/chat/model.ts` | `stateKey`, `lowerFirst`, `guideReply` | yes |
| `apps/patient-web/src/chat/usePhrases.ts` | `PHRASES_TIMEOUT_MS` |  |
| `apps/patient-web/src/chat/widgets.tsx` | `ONSET_CODES` |  |
| `apps/patient-web/src/child/Celebrate.tsx` | `CELEBRATE_MS`, `CHEER_MS`, `REWARD_MS` |  |
| `apps/patient-web/src/components/Milestone.tsx` | `MILESTONE_MS` |  |
| `apps/patient-web/src/hooks/useReadProgress.ts` | `READ_VISIBLE_RATIO`, `READ_VISIBLE_MS` |  |
| `apps/patient-web/src/hooks/useStt.ts` | `VOICE_LEVEL`, `STT_DRAIN_MS` |  |
| `apps/patient-web/src/lib/api.ts` | `API_PREFIX` | yes |
| `apps/patient-web/src/lib/schemas.ts` | `QUESTION_KINDS`, `QuestionKind`, `QuestionExample`, `Decoration`, `AnswererState`, `ChildPresentation`, `ParentCheck`, `CLARIFY_QUESTIONS`, `Span`, `NarrativeState`, `RedCore`, `AiState`, `EditResult`, `COLLECTED_STATUSES`, `CollectedStatus`, `SummaryItemStatus`, `SummarySection`, `TriageLevel`, `Utterance` | yes |
| `apps/patient-web/src/lib/textSize.ts` | `TEXT_SIZE_KEY`, `setLargeText` | yes |
| `apps/patient-web/src/lib/voiceMatch.ts` | `NONE_CODES` |  |
| `apps/patient-web/src/server/catalog.ts` | `CATALOG_TTL_MS`, `FALLBACK_LANGUAGES` |  |
| `apps/patient-web/src/server/oidc.ts` | `staffConfig`, `redirectUri` |  |
| `apps/patient-web/src/server/upstream.ts` | `INFERENCE_CALLER`, `apiBoothCookie` |  |
| `apps/patient-web/src/stage/Dock.tsx` | `Keyboard` | yes |
| `apps/patient-web/src/stage/Panels.tsx` | `SheetHead` | yes |
| `apps/patient-web/src/stage/lineVideos.ts` | `LINE_VIDEO_BASE` |  |
| `apps/patient-web/src/stage/notepad.ts` | `CAMERA_OUT`, `ease` |  |
| `apps/patient-web/src/stage/view.ts` | `currentSectionIndex`, `PAD_UPCOMING` |  |
| `apps/ops-web/src/components/Screen.tsx` | type `FocalSpec` | yes |
| `apps/ops-web/src/lib/adminApi.ts` | type `Role`, `SignedOutReason`, `Opened`, `SettingSaved` | yes |
| `apps/ops-web/src/lib/catalogue.ts` | type `Master`, `Speaker` | yes |
| `apps/ops-web/src/lib/icd.ts` | type `IcdStatement` |  |
| `apps/ops-web/src/lib/sentence.ts` | type `CoverageRow`, `SafetyHealth` |  |
| `apps/ops-web/src/onprem/authMode.tsx` | type `AuthMode` |  |
| `apps/ops-web/src/onprem/nav.ts` | type `PanelPage` | yes |
| `apps/ops-web/src/onprem/session.tsx` | type `AdminSession` | yes |
| `apps/ops-web/src/onprem/settingTexts.ts` | type `SettingTextKey` | yes |
| `apps/ops-web/src/onprem/settingsModel.ts` | type `Problem`, `Parsed`, `SettingGroup` | yes |
| `apps/ops-web/src/server/errorReport.ts` | type `ReportEvent` |  |
| `apps/ops-web/src/server/session.ts` | type `OidcTx` |  |
| `apps/patient-web/src/chat/CollectedPanel.tsx` | type `LeftRow`, `ListMotion` |  |
| `apps/patient-web/src/chat/speech.ts` | type `SpeechIo` |  |
| `apps/patient-web/src/chat/spoken.ts` | type `WordNumber` |  |
| `apps/patient-web/src/chat/useConversation.ts` | type `Conversation` | yes |
| `apps/patient-web/src/components/Shell.tsx` | type `Wash`, `LanguageOption` |  |
| `apps/patient-web/src/components/presence.ts` | type `PresenceState` |  |
| `apps/patient-web/src/hooks/usePcmRecorder.ts` | type `PcmTake`, `PcmStatus` |  |
| `apps/patient-web/src/hooks/useRecorder.ts` | type `RecorderStatus` |  |
| `apps/patient-web/src/hooks/useStt.ts` | type `SttStatus`, `SttResult` |  |
| `apps/patient-web/src/i18n/context.tsx` | type `I18n` |  |
| `apps/patient-web/src/lib/lineTiming.ts` | type `SpokenLine` |  |
| `apps/patient-web/src/lib/speechRate.ts` | type `RateSettings` |  |
| `apps/patient-web/src/lib/storyTakes.ts` | type `StoryTake` |  |
| `apps/patient-web/src/lib/voiceMatch.ts` | type `MetaIntent` |  |
| `apps/patient-web/src/server/cookies.ts` | type `StaffCookie`, `OidcTx` |  |
| `apps/patient-web/src/server/errorReport.ts` | type `ReportEvent` |  |
| `apps/patient-web/src/server/upstream.ts` | type `ApiCall` |  |
| `apps/patient-web/src/stage/Glass.tsx` | type `GlassSize` |  |
| `apps/patient-web/src/stage/Notch.tsx` | type `NotchMoment` |  |
| `apps/patient-web/src/stage/StageOnboarding.tsx` | type `Verified` |  |
| `apps/patient-web/src/stage/StageRoot.tsx` | type `StageKind` | yes |
| `apps/patient-web/src/stage/celebrate.ts` | type `Mote` |  |
| `apps/patient-web/src/stage/icons.tsx` | type `LineIcon` | yes |
| `apps/patient-web/src/stage/lineVideos.ts` | type `LineIndex`, `LineVideos` |  |
| `apps/patient-web/src/stage/notepad.ts` | type `Rect` |  |
| `apps/patient-web/src/stage/place.ts` | type `PeekMode`, `Placement`, `PlaceInput` | yes |
| `apps/patient-web/src/stage/scene.ts` | type `Step`, `SceneClip` | yes |
| `apps/patient-web/src/stage/tablet.ts` | type `NoteSound` |  |
| `apps/patient-web/src/stage/useScene.ts` | type `ScenePhase` |  |

## Second sweep: Python (vulture ≥ 60 %)

623 findings, 281 of them in files open PRs touch. Nearly all are false positives of the kind vulture cannot
see through: FastAPI handlers registered by a multi-line decorator (`routes_*.py`, `services/metrics`),
pydantic validators (`_not_asked_is_not_negative`, `_one_form`, ...), pytest fixtures, attributes set for a
library (`ZipInfo.compress_type`, `external_attr`), adapter properties named by a protocol. Review them by
hand with the commands above; a whitelist file for vulture would make the next run quiet.

## Second sweep: dependencies the on-prem kit carries but never needs

`boto3`/`botocore`/`s3transfer` (17.5 MB of the 48 MB of wheels: S3 is the cloud's object store; on-prem
writes `var/objects`), `hvac` (OpenBao, cloud only) and `sentry-sdk` (GlitchTip, cloud only). They are
imported at module level in `services/inference/src/onvizit_inference/app.py` and lazily in
`services/api/src/onvizit_api/app.py`, both touched by open PRs; making them an optional `cloud` extra
(lazy imports, `uv export` without it in `build_bundle.sh`) is the next step.
