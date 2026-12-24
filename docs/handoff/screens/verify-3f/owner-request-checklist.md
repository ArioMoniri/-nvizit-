## C-VERIFY-3F: owner-request checklist (v5, 24 Dec ~00:55 UTC; v5: kit-3f1@49e62af4 tested as a whole: FAIL on voice)

**Heads checked**
- **3f.1:** `claude/kit-3f1` @ 49e62af4 (pushed 23:51). Whole-head verdict: **FAIL on voice**, #271 8014974409. Earlier rows were checked on `claude/kit-3f` @ 7b6d7f8e.
- **Train:** `claude/release-train` @ 74d631b0.

**Evidence keys**
- **T:** I tested it tonight, with real input on the pod's static export (reports on #425, #441, #443, #449, #458, #468 and this PR).
- **G:** the feature's code is present (a grep for its signature); it isn't a behaviour test.
- **—:** not found.

### A. Kit 3f.1 (owner, 22:38 list)
| # | Request | 3f / 3f.1 | Train | Evidence / branch |
|---|---|---|---|---|
| A1 | **Voice P0:** native clips with lip sync, no live TTS for every question, no stuck hearing prompt | **in 3f.1 but INCOMPLETE**: kit-3f1 lacks the hearing-order fix `03da04d4` (the prompt replaces the next question). Earlier: PASS with an install condition (`claude/voice-p0-3f@8c9afbed`; #271 8013458792). (b) The hearing loop is fixed: silent mic 0 prompts (kit 3f: 3), one per screen, none near her voice, `/hearing` 202. (a) A cloud re-render stays Viva's. **An `on_prem` row still goes to Vela live**, so on-site must run the `media_asset` SQL and re-apply 082b before installing | **missing** | — |
| A2 | Retraction keeps unrelated RED inputs | ready (`k3f-retract-keep@398db87b`) | **missing** (`train-retract-keep@86ee059f` not merged) | — |
| A3 | Head strike (P1, 728d7f41) | ready (`k3f-defer-red@28043d99`) | **missing** (`train-defer-red@d63d10d8` not merged) | — |
| A4 | #463: an absent function read as no | interim `c771bd98` (approved by both medical reviewers); `k3f-deficit-inv` is now at 5b1cca3f | **missing** (`train-deficit-inv@cc8154b9` not merged) | — |
| A5 | Team intro: Viva introduces Vida with his clip; Vela speaks voice-only | **ready, PASS** (T: 3 sizes × video/voice_only, 4/4 each; #271 8012739739) | **missing** (train has #354; the builder is checking it for the cache fix) | `claude/k3f1-intro@e248f4ba` |
| A6 | Video edge and background blend; speed-label duplicate | **ready, Chromium PASS; Safari unverified** (T: no box, ≤7 levels from the page; speed shows "1,2×"; e2e 66/66; #271 8012833701) | **missing** | `claude/booth-blend-3f@c17c72ab` |
| A7 | Notepad turn → page continuity (a zoom, not a snap) | partial: 3f has the turn → page (T, `notepad_turn`, `fullTarget`) | partial (G) | no branch for the zoom continuity (queued) |
| A8 | Safari wheel and trackpad scroll | ready, Chromium side only (T); **real WebKit not verified** (needs the on-site Mac) | **missing** | `booth-scroll-3f@56b04e7d`, #468 |
| A9 | T.C. paste | **missing** | **missing** | no branch |
| A10 | Mic → keyboard carries the heard text, editable in place | **in 3f.1, PASS** (T: A/B/C 9/9 at 3 sizes; #271 8013716138) | **missing** | `stt-carryover-3f@4cdd3fb0` |
| A11 | Voice meter redesign | **in 3f.1, PASS** (G + e2e `voiceMeter.spec.ts` on kit-3f1; voice bars 6/6) | **missing** | `voice-meter-3f@2f815815` |
| A12 | Viva's listening loop, transitions without snaps | **missing** | **missing** | `claude/viva-motion-3f` not on the remote |

### B. The owner's booth review requests (decisions 210, 211, 214; #440–#449)
| Request | 3f | Train | Evidence |
|---|---|---|---|
| #440 notepad: whole page, turn, sharp, close button in every state, no tools on the summary | **present** (T) | present (G) | — |
| #441 Dynamic Island never over a control (and the caption lane) | **present** (T, 5 sizes) | **missing** (G: no `data-island`) | #466 (`booth-design-train-3f@1396b223`) not merged |
| #425 Dinle under the caption, not over her eyes | **present** (T) | **missing** (G) | same, #466 |
| #442 duplicate history button removed; tools slot | **present** (T) | present (G) | — |
| #443 voice stops on speech, tap or skip; spoken pick 1.5 s (decision 208) | **present** (T: 40 of 41 beep runs clean, ≤300 ms stops) | **partial**: `heard_pick_ms` is there, but the sustained-speech fix and `RESUME_MS` aren't | `bargein-train@abdd237b` not merged |
| #444 favicon on booth and admin | **present** (G, plus the static export's index.html) | present (G) | — |
| #445 / 214 children page, counters, help line | **present** (T, tr/ar/ru at 3 sizes; API: a pediatri child never sees it) | **missing** (G: no `PageCounts`) | `rev41-children-train@8eb438c4` not merged |
| #446 no "Gönderilen bilgiler geçersiz"; empty end check is safe | **present** (T, plus an API test with facts pending) | present (G) | — |
| #447 banner and presence-prompt buttons | **present** (G, plus their e2e) | present (G) | — |
| #449 approved stamp, then the plane, or the drift only with research consent | **present** (T, 3 sizes, reduced motion) | present (G) | — |
| 212 rev40 green vomit, past and present | present (G) | present (G) | — |
| 202 told confirmations in Vida's voice | **present** (T, kiosk), but the voice P0 (A1) may override it on the pod | present (G) | — |
| T.C. screen speaks in Turkish (32 clips) | **present** (all 8 tr keys in manifest 082bddd31a7c; phrase-clip test 3/3) | partial (G) | — |

### C. v1.0.0 items (train)
| Request | Train | Evidence |
|---|---|---|
| Approved booth redesign (#415 design-polish, #413 Ö fill, #329 fluid) | **partial**: #413 is on the train (merge 123ae58c; its newer head 88cb53a2 is not); #415 and #329 are **missing** | v1 of this list wrongly had #413 as missing |
| Approved admin redesign (#419 grouped menu) | **missing** (#419 head not on the train) | #416 admin polish **is** on the train |
| Expandable admin side nav | **partial, unverified** (`aria-expanded` in `shell.css` and `Menu.tsx`) | needs a page check |
| **New logo** (the Ö orb, with the Ö filling animation; #413 `orb-tc-fill`) | **present on the train** (merge 123ae58c). Not on the kit 3f line: **it reaches the pod with v1.0.0** | Booth (T, static export of the train @74d631b0): the Ö-orb "Önvizit" intro at 600 ms, then the orb wordmark in the T.C. screen's header, and the inline orb favicon in the tab. Assets on the train: `public/brand/orb-icon.svg`, `orb-loop.webm`, `OrbIntro.tsx`, `OrbWipe.tsx`, `booth-orb.css`, and `ops-web/public/brand/orb-icon.svg`. Admin header (G): `Shell.tsx` draws `BrandMark` (the Ö orb, decision 156), not the old speech bubble. The admin favicon is the inline orb (T). Not seen by eye: the admin shell header behind sign-in, and the Ö fill frame by frame. Screens: `docs/handoff/screens/verify-3f/train-orb/` |
| #467 dashboard shows a red visit as red (P0 for v1.0.0) | **missing** (issue open, no branch found) | **no builder found** |
| #434 Vida told via pod TTS, #414 model guard, #418 reader misreads | **missing** (PR heads not on the train) | backlog session |
| #328 "Sorun bildir" redesign | **ON THE TRAIN** (`476dfb18` is an ancestor of release-train), but it waits for the owner's signature of its labels | **C-TRAIN, please check** |

### New defect found on 3f.1 (no fix yet)
- **The next question is lost after a tapped answer** («Bilmiyorum»): "Teşekkürler" is cut and the question is never voiced. About 1 in 4 runs with a beeping mic, every run with steady room noise. On the kit-3f line, kit-3f1 and k3f1-booth. For C-BARGEIN (#271 8014974409).

### Missing, with no builder or branch on the remote
A9 (T.C. paste), A10 (`stt-carryover-3f`), A11 (`voice-meter-3f`), A12 (`viva-motion-3f`) and #467. (The new logo is found: it's on the train, see section C.)

I'll re-check and update this when `claude/kit-3f1` is pushed and as READY branches land.

---
_Generated by [Claude Code](https://claude.ai/code)_
