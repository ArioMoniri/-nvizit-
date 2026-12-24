# Media pack (not code)

**Kit 3f / 3f.2, full pack: `onvizit-media-082bddd31a7c.tar`** (81,162,240 bytes, sha256 354b3b89…f3a5, one file, check
with its `.sha256`): the whole pack for kit 3f's clip manifest `082bddd31a7c` (893 entries). It holds 893 voice clips,
the 38 line videos with kit 3f's `line_videos.json`, 190 masters and a mouth envelope for every clip. **No render:**
every 082b entry is identical in the full `75cd` pack (audio and master), and every file was cut from that pack and
checked by hash against the 082b manifest and the 3f video index. Its `MEDIA.json` binds it to 082b, so on a pod whose
release is kit 3f / 3f.2, `onvizitctl media import -` takes it (unlike the pod's pack, which was imported as df07).
Checked with kit 3f.2's onvizitctl (`81188d35`): `media.check`, an import into a pod whose release names 082b (active,
and the same pack again changes nothing), then `apply-delta` 082b→da5b on top: 2,919 clips, still bound to 082b and
active.

**v1.0.0 candidate after C-BARGEIN's renders: clip manifest `cbcbb977bb39`** (3,394 entries) = `75cd360f68e2` + 171
Viva clips. They're the en/ar/ru lines the train's own texts want that 75cd lacked, from C-BARGEIN's 173 (delta
da5b → 4dd0, media/pack 2f9148f7). The other 2 (tr help/why lines) aren't the train's texts and are left out.
150 of the 171 keys were rendered once before (the revision 33 pack 1dd5, the same voice, model and settings,
other audio); these entries are the new renders. With them, every clip the train's texts want is here except the
told-confirmation lines (534 en/ar/ru/tr), which Vida says live on the pod (decision 202).
- Full pack `onvizit-media-cbcbb977bb39.tar` (409,241,600 bytes, sha256 d10c996a…be94, five parts plus `.parts`):
  3,394 clips, 76 videos, 2,691 masters, envelopes for every clip.
- Delta `onvizit-media-delta-75cd360f68e2-cbcbb977bb39.tar` (16,752,640 bytes, sha256 041e93e5…033c): 171 clips and
  171 envelopes on top of the 75cd pack.
- The manifest to commit on the train: branch `claude/train-clips-cbcb` (content/clips/manifest.json only).
- Checked with the train's code (05f1faa9): `media.check`, `verify_manifest.py --profile onprem --check-objects` OK,
  import of the full pack (a second import changes nothing), and the delta applied to the 75cd pack (the same clip
  files as the full pack; a second apply changes nothing).

**Kit 3f, delta: `onvizit-media-delta-da5b22386a15-4dd0872929c8.tar`** (16,967,680 bytes, sha256 fb0593a4…352d): clip
manifest da5b22386a15 → 4dd0872929c8 (3,092 entries), on top of the 082b → da5b delta below. 173 new clips of Viva,
rendered with the voice vendor on 2026-12-24 (owner's approval, voice only): the 171 en/ar/ru lines no pack held (57 a
language) and 2 Turkish help/why lines (beyin cerrahisi `item:allergies:why`, göz `item:retinal_detachment_signs:help`).
Same voice, model, settings `008b12e1c85864c4` and seed as the others; master = the playback copy (mp3_44100_128);
a mouth envelope for each. 13,440 characters sent once (11,257 billed), no retry. Checked like the delta below:
kit-3f's and the train's `onvizitctl` give +173, then unchanged; `verify_manifest.py --check-objects --profile
onprem` on 4dd0 the same as on 082b.

    onvizitctl media apply-delta onvizit-media-delta-082bddd31a7c-da5b22386a15.tar
    onvizitctl media apply-delta onvizit-media-delta-da5b22386a15-4dd0872929c8.tar

**v1.0.0 (release train after #480, b41d7e12), full pack: `onvizit-media-75cd360f68e2.tar`** (376,268,800 bytes,
sha256 c8525406…8a2b, four parts; join and check with its `.parts` as below): the whole pack for clip manifest
`75cd360f68e2` (3,223 entries: the train after #314 plus revisions 38–41), with 3,223 voice clips, 76 line videos,
2,520 masters and a mouth envelope for every clip. Checked with #480's code (2a15e134, the same manifest bytes as
the train at b41d7e12): `media.check`, `verify_manifest.py --profile onprem --check-objects` (134 told lines live
via Vida) and an import into the installer tests' pod (the same pack again changes nothing). This is the pack v1.0.0
installs with `--media`. It replaces fe690cc51a68 as the train's pack.

    cat onvizit-media-75cd360f68e2.tar.part-* > onvizit-media-75cd360f68e2.tar
    grep -E '  onvizit-media-75cd360f68e2.tar$' onvizit-media-75cd360f68e2.tar.parts | sha256sum -c -

**Deltas to v1.0.0's clip manifest `75cd360f68e2`** (#480 merged into the train at b41d7e12)
(3,223 entries). Two deltas, made with `scripts/bundle/media_delta.py` from a checked full `75cd` pack:

- `onvizit-media-delta-fe690cc51a68-75cd360f68e2.tar` (8,355,840 bytes, sha256 1f407d9f…4d65): the train's
  current pack fe690cc51a68 plus 95 clips and their envelopes. Applied to the fe69 pack: 3,223 clips, 76 videos,
  the same clip files as the full pack.
- `onvizit-media-delta-082bddd31a7c-75cd360f68e2.tar` (146,022,400 bytes, sha256 6f985da6…b46f, two parts; join and
  check with its `.parts`): the pod's media as kits 3e/3f leave it (082bddd31a7c), plus 2,330 clips and envelopes.
  Applied to that media, rebuilt with the hotfix line's onvizitctl: 3,223 clips, the same clip files as the full
  pack. **But it keeps the pod's 38 line videos (df07's index), not v1.0.0's 76**, because a delta adds clips only.
  So v1.0.0 on the pod takes the full `75cd` pack (`--media`), and this delta is a fallback for clips only.

Both were applied with #480's onvizitctl (2a15e134). A second apply changes nothing, `media.check` passes, and
`verify_manifest.py --profile onprem --check-objects` passes on the full pack (134 told lines live via Vida). The
full `onvizit-media-75cd360f68e2.tar` is built and checked, and goes on this branch once #480 is approved.

**Kit 3f, delta: `onvizit-media-delta-082bddd31a7c-da5b22386a15.tar`** (123,166,720 bytes, sha256 c5117ca0…2361,
two parts; join and check with its `.parts` as below): clip manifest 082bddd31a7c → da5b22386a15 (2,919 entries),
**no new render**. It adds 2,026 of Viva's clips already rendered for the train (pack fe690cc51a68, same voice,
model and settings `008b12e1c85864c4`): kit 3f's en/ar/ru lines (en 659, ar 667, ru 657) and 43 Turkish help/why
lines, each with its master and its mouth envelope. Not in it: 171 en/ar/ru lines (57 a language) and 2 Turkish
help lines that no pack holds yet (a second delta, after the voice render), and the 134 told confirmations,
which are Vida's, live (decision 202). Checked on a copy of the 082b media (less 3 clips not held here) with a delta
of the same files: kit-3f's `onvizitctl` (7b6d7f8e) and the train's (9c26b2f5, which also adds the 2,026
envelopes) give +2,026, then unchanged; `media.check` passes. `verify_manifest.py --check-objects --profile
onprem` on da5b gives the same as on 082b (only those 3 objects absent here).

    cat onvizit-media-delta-082bddd31a7c-da5b22386a15.tar.part-* > onvizit-media-delta-082bddd31a7c-da5b22386a15.tar
    grep -E '  onvizit-media-delta-082bddd31a7c-da5b22386a15.tar$' onvizit-media-delta-082bddd31a7c-da5b22386a15.tar.parts | sha256sum -c -
    onvizitctl media apply-delta onvizit-media-delta-082bddd31a7c-da5b22386a15.tar

**Release train (#407), full pack: `onvizit-media-fe690cc51a68.tar`** (359,864,320 bytes, sha256 86927388…2709,
four parts; join and check with its `.parts` as below): the whole pack for clip manifest `fe690cc51a68`
(claude/release-train@dae99ce, after the #314 merge: 3,128 entries). 3,128 voice clips, 76 line videos, 2,425
masters and a mouth envelope for every clip. Assembled from this branch's base pack 586721cdac27 and its deltas
(Vida 752d, revision 31 09bd, child forms 9a1f, hearing 8803, revision 33 1dd5, Vela 9d2a, the T.C. lines of
a8cc, the revision 38/40 clips of cd89 and 2b63). Checked with the train's own code at dae99ce: `media.check`,
`verify_manifest.py --check-objects` and an import into the installer tests' pod (the same pack again changes
nothing). It replaces the earlier train packs 9d2af5355311 and a8ccd1c9c4fc, whose manifests the train no
longer has.

    cat onvizit-media-fe690cc51a68.tar.part-* > onvizit-media-fe690cc51a68.tar
    grep -E '  onvizit-media-fe690cc51a68.tar$' onvizit-media-fe690cc51a68.tar.parts | sha256sum -c -

**Release train (#407), full pack: `onvizit-media-9d2af5355311.tar`** (118,845,440 bytes, sha256 872d5261…1a68,
two parts; join and check with its `.parts` as below): the whole pack for clip manifest `9d2af5355311`, the
train's manifest as of 2026-12-23 14:00 UTC (`3a90606ebee5` re-saved in sorted key order). 1,096 voice clips:
Viva's 884 (the ad80 pack, revision 31's 15, the 16 hearing lines), Vida's 184 (decision 182) and Vela's 28
cloud clips (decision 181), 76 line videos, 393 masters, and a mouth envelope for every clip. Assembled from
this branch's base pack 586721cdac27 and the deltas 586721→752d, 586721→09bd, f23a→8803 and bc76→9d2a (the 16
hearing envelopes and Vela's 28 made with `onvizit_inference.voice.mouth`); checked with `onvizit_ctl.media.check`,
an import into the installer tests' pod (`media.import_pack`: 1,096 clips, 76 videos, 393 masters; the same pack
again changes nothing) and `verify_manifest.py --check-objects` against its clips. **The train's manifest does
not hold #314 (en/ar/ru), #350/#420 (revisions 33 and 38) or the decision-191 child forms yet**: once they are
merged in, the manifest changes and a new full pack is made from the same sources (all their clips are on this
branch already).

    cat onvizit-media-9d2af5355311.tar.part-* > onvizit-media-9d2af5355311.tar
    grep -E '  onvizit-media-9d2af5355311.tar$' onvizit-media-9d2af5355311.tar.parts | sha256sum -c -

**Next: `onvizit-media-586721cdac27.tar`** (193,525,760 bytes, sha256 d65bfe32…bf80): the pack for clip
manifest `586721cdac27` (#314: en/ar/ru, decisions 144, 147 and 171). 2,859 voice clips: Turkish plus the en/ar/ru
pack and booth lines, the 15 settings host lines, and Viva's 5 re-rendered lines that name Vida in the masculine
(decisions 164, 171); the 5 entries of the old feminine wording are kept, unused. 76 line videos, 2,156 masters. A
master that is the same file as its clip is stored as a hard link, so it travels once. It is over GitHub's 100 MB
file limit, so it is kept as parts (`.part-00` … `.part-02`). `.parts` lists each part's sha256 and the whole file's.

    cat onvizit-media-586721cdac27.tar.part-* > onvizit-media-586721cdac27.tar
    grep -E '  onvizit-media-586721cdac27.tar$' onvizit-media-586721cdac27.tar.parts | sha256sum -c -

`scripts/ops/move-kit.sh` (#321) downloads and joins the parts itself, each one resumed and checked. Use this pack
with a release built after #314 is merged.

**Next for revision 33 (claude/pack-rev33, PR #350): `onvizit-media-1dd5e3a98ade.tar`** (164,454,400 bytes, sha256
ddcf1cca…b5f, two parts; join and check as above with its `.parts`): the pack for clip manifest `1dd5e3a98ade`,
ad80 plus revision 33's 728 clips (decision 160: 182 lines in each of tr/en/ar/ru, the questions and relative's
wordings, the told confirmations and the psikiyatri path's two booth lines). 1,581 voice clips, 76 line videos,
878 masters. Use it with a release built from that branch. The delta `onvizit-media-delta-ad80e025c000-1dd5e3a98ade.tar`
(78,510,080 bytes, sha256 ba021424…c778) adds the same 728 clips to the ad80 pack (checked by applying it with
apply-delta; the result equals the full pack).

**Current (main): `onvizit-media-ad80e025c000.tar`** (83,947,520 bytes): the voices and videos for clip manifest
`ad80e025c000` (main 716bb53e, #316): 853 voice clips, 76 lip-synced line videos and 150 original masters. It is
the r27 pack below plus the 43 clips of #316, checked by the installer's own check (`onvizit_ctl.media.check`).
Kept beside it (the current pack and the next): `onvizit-media-586721cdac27.tar` above, and the deltas
5f82→ad80, ad80→f98f, f98f→f23a and f23a→5867. The 5f82d1007a8f, f98fe4c387d7 and f23a0300be37 full packs have been
removed (they stay in this branch's history; f98f and f23a were never a release's manifest). A kit made by `scripts/ops/move-kit.sh` takes the
pack named after its install file's clip manifest (#321).

    sha256sum -c onvizit-media-ad80e025c000.tar.sha256
    sudo sh onvizit-<v>-linux-x86_64.run --local-db --media onvizit-media-ad80e025c000.tar

## Media deltas

`onvizit-media-delta-5f82d1007a8f-ad80e025c000.tar` (3,481,600 bytes) adds 43 Viva clips (Turkish help, why and
simple wordings; PR #316) to the pack above: clip manifest 5f82d1007a8f → ad80e025c000. It holds only the new
clips, their manifest entries, `DELTA.json` and `SHA256SUMS`. Apply it on a pod that runs pack 5f82d1007a8f
(needs `onvizitctl media apply-delta`, PR #317):

    sha256sum -c onvizit-media-delta-5f82d1007a8f-ad80e025c000.tar.sha256
    sudo /opt/onvizit/bin/onvizitctl media apply-delta onvizit-media-delta-5f82d1007a8f-ad80e025c000.tar
    sudo /opt/onvizit/bin/onvizitctl restart

A kit made by `scripts/ops/move-kit.sh --bundle` carries the deltas, and its `install.sh` applies them after the
install. A delta is refused, with nothing changed, by a pod whose pack is not its `from`.

`onvizit-media-delta-ad80e025c000-f98fe4c387d7.tar` (115,568,640 bytes, in two parts, sha256 bc474b04…9d4a; join
the parts as above) adds the 1,986 en/ar/ru clips of #314 to the ad80 pack: clip manifest ad80e025c000 →
f98fe4c387d7. Apply it with `onvizitctl media apply-delta` (PR #317).

`onvizit-media-delta-f98fe4c387d7-f23a0300be37.tar` (1,392,640 bytes, sha256 96946c37…2b9a) adds the 15
settings-driven host lines in en/ar/ru to the f98f media: clip manifest f98fe4c387d7 → f23a0300be37. A pod on
ad80 applies the chain ad80→f98f, then f98f→f23a.

`onvizit-media-delta-f23a0300be37-880354e0bb59.tar` (1,239,040 bytes, sha256 f3c7ebc0…ba26) adds Viva's 16
hearing clips (decision 162: `hearing_far`, `hearing_close`, `hearing_noisy`, `hearing_unclear` in tr/en/ar/ru;
PR #353) to the f23a media: clip manifest f23a0300be37 → 880354e0bb59. 880354e0bb59 is f23a (claude/all-languages)
plus those 16 entries, the manifest the two branches make together once #353 meets #314; no branch carries it on
its own yet (claude/booth-hearing's own manifest is 5f82 + the same 16, b1f54828df2f). Checked by applying it to
the f23a pack with apply-delta.

`onvizit-media-delta-f23a0300be37-586721cdac27.tar` (522,240 bytes, sha256 ddcb0456…85ca6) adds Viva's 5 re-rendered
lines that name Vida in the masculine (decision 171: intro line 3 en/ar/ru, hand-over line ar/ru) to the f23a
media: clip manifest f23a0300be37 → 586721cdac27 (claude/all-languages). Checked by applying it to the f23a pack.

## Mouth envelopes (deltas of envelopes only)

`onvizit-media-delta-586721cdac27-586721cdac27-mouth.tar` (6,348,800 bytes, sha256 4d27b3ae…325e, 2,859 envelopes)
and `onvizit-media-delta-1dd5e3a98ade-1dd5e3a98ade-mouth.tar` (3,604,480 bytes, sha256 953a2d58…b816, 1,581
envelopes) add every clip's mouth envelope (`mascot/mouth/<clip sha>.json`, services/inference voice/mouth.py) to
those two packs, which were built before the envelopes existed. Each envelope names its clip's audio and is checked
against it. They need the `onvizitctl` of PR #411 (on #317), which applies a delta of envelopes only; an older one
refuses them ("no entries") and changes nothing. A kit's `install.sh` applies them after the install like any delta;
for another pack they are refused, with nothing changed. Checked by applying each to its pack (and again: unchanged).

## Vida's clips

`onvizit-media-delta-586721cdac27-752d9e24e213.tar` (12,021,760 bytes, sha256 2d60a500…ae7a) adds Vida's 184 clips
(decision 182: his 52 prepared follow-up questions, 46 texts, in tr/en/ar/ru, in his voice, under his own
`vida:` keys, `speaker: vida`) and their 184 mouth envelopes to the 586721cdac27 media: clip manifest 586721cdac27 →
752d9e24e213, the all-languages manifest plus these entries (claude/av-sync carries the same 184 entries on its own
manifest, 56cd25fdf1d2). Needs the `onvizitctl` of PR #411 for the envelopes (an older one adds the clips only).
Checked by applying it to the 586721cdac27 pack with and without its envelope delta (again: unchanged).

## Revision 31 and the decision-191 child forms (claude/all-languages)

`onvizit-media-delta-586721cdac27-09bdbd2562aa.tar` (952,320 bytes, sha256 cfbe1290…d7) adds revision 31's 15 Viva
clips (main, #307) with their mouth envelopes: 586721cdac27 → 09bdbd2562aa, all-languages after its merge of main.
`onvizit-media-delta-09bdbd2562aa-9a1f8dc0eb3f.tar` (1,597,440 bytes, sha256 e298f87b…80) adds the 26 new Viva clips
of decision 191 (the en/ar/ru child forms of the seven revision-31 child questions) with their envelopes:
09bdbd2562aa → 9a1f8dc0eb3f. Apply in that order (a kit's install.sh does). Checked by applying both to the 586721
pack (the last again: unchanged).

## Vela's cloud clips (decision 181, release train)

`onvizit-media-delta-bc76af73d4f3-9d2af5355311.tar` (2,580,480 bytes, sha256 98c82776…7cdc) adds Vela's 28 cloud
clips (her fixed lines and her introduction, tr/en/ar/ru, under her `vela:` keys, `speaker: vela`; no mouth envelopes,
she is not drawn) to clip manifest bc76af73d4f3, which is the release train's manifest (3a90606ebee5, 1d6ecd6a) without
those 28 entries. The result, 9d2af5355311, is the same entries as 3a90606ebee5 in the clip build's serialisation
(sorted keys): the train's file has the same content but its keys are out of order after a merge, so its sha differs.
Re-save the train's manifest with the clip build's order (no content change) so its sha becomes 9d2af5355311,
or a delta can never reach it (apply-delta checks the result byte for byte). Checked by applying it to a copy of the
bc76af73d4f3 media (again: unchanged).

## The T.C. screen's 8 lines (kit 3f, release train; #425 booth_phrase_clips.py, decision 162)

The 8 signed T.C.-screen lines (ask, pick, found, exists, notFound, invalid, expired, gone) in tr/en/ar/ru: 32 Viva
clips (1,769 characters), keyed as `booth_phrase_clips.clip_of` looks them up, with mouth envelopes. MP3 44.1 kHz mono
128 kb/s, -20.8 to -17.5 LUFS (inside the range of Viva's other clips). Each entry's `master` is its playback MP3, the
same form as the other 1,096 entries, so `verify_manifest --check-objects` and the pack check both pass (the studio WAV
masters the new account returned are kept outside the repository).
- **Kit 3f:** `onvizit-media-delta-df07fc0a0a17-7cb455621c0f.tar` (2,263,040 bytes, sha256 ef62a2bf…dadd): clip
  manifest df07fc0a0a17 → 7cb455621c0f. Applies with kit 3b/3f's `onvizitctl` (the envelopes need PR #411's).
  Checked with both on a copy of the df07 media (less 3 clips not held here) with a delta of the same files.
- **Release train:** `onvizit-media-a8ccd1c9c4fc.tar` (92,231,680 bytes, sha256 f6def355…81fe, one file): the
  train's manifest 9d2af5355311 plus the 32 = a8ccd1c9c4fc; 1,128 clips, 76 line videos, 425 masters, 1,100 mouth
  envelopes (none for Vela). Checked with the train's own `media.check` and `verify_manifest --check-objects`.
  It replaces 6d1f88c263c9 and the delta df07 → baa2de24907c (their master entries were refused by
  --check-objects), removed from this branch.

## Kit 3f revision-38 port and revision 40 (decision 212)

- `onvizit-media-delta-df07fc0a0a17-cd89d5dee519.tar` (5,898,240 bytes, sha256 44e9cd9b…34ab): the 64 Viva clips of
  revisions 31 and 33 the port adds (claude/rev38-port-3b's manifest cd89d5dee519), with mouth envelopes.
- `onvizit-media-delta-cd89d5dee519-980c58c2111d.tar` (368,640 bytes, sha256 4f5ba6c6…84d3): revision 40's
  `child_green_vomit` in Viva's voice, tr (and the child's form), en, ar, ru: 5 clips with envelopes.
- `onvizit-media-delta-7cb455621c0f-2b633cbd0d03.tar` (6,256,640 bytes, sha256 b1b8cb12…092c): the same 69 clips on top
  of kit 3f's T.C.-lines media (7cb455621c0f), for a kit that carries both: 2b633cbd0d03 = df07 + the 32 T.C. clips +
  the 64 + the 5.
Each checked by applying an equivalent delta with kit 3b's and the train's `onvizitctl` (again: unchanged); the 5
masters are their playback MP3s (the form `verify_manifest --check-objects` accepts).

## Kit 3f: clip manifest 767cccd2edb9 (the hearing lines added)

767cccd2edb9 = 2b633cbd0d03 + Viva's 16 hearing clips (decision 162).
- `onvizit-media-delta-df07fc0a0a17-767cccd2edb9.tar` (9,768,960 bytes, sha256 ac0aa821…f79f), **one step** from the df07
  pack: all 117 clips (the 32 T.C. lines, the 64 of revisions 31/33, the 5 of revision 40, the 16 hearing lines) with
  their mouth envelopes. Recommended on site.
- `onvizit-media-delta-2b633cbd0d03-767cccd2edb9.tar` (1,269,760 bytes, sha256 a273e5ec…484b): the 16 hearing clips on
  top of 2b633cbd0d03 (after df07 → 7cb4 → 2b63).
Tested with kit-hotfix-3b's `onvizitctl` (bdffe9d1) on a copy of the df07 media with a delta of identical payload: the
first apply added 117 clips, the second changed nothing.

## Kit 3f: clip manifest 082bddd31a7c (revision 41, decision 214)

082bddd31a7c = 767cccd2edb9 + Viva's 4 clips of the page `p_children` ("Kaç kız, kaç erkek?" and en/ar/ru).
- `onvizit-media-delta-df07fc0a0a17-082bddd31a7c.tar` (9,953,280 bytes, sha256 1a80b7c3…6239): one step from df07,
  121 clips with mouth envelopes. Recommended on site.
- `onvizit-media-delta-767cccd2edb9-082bddd31a7c.tar` (194,560 bytes, sha256 e596020c…fc69): the 4 on top of 767c.
Tested with kit-hotfix-3b's `onvizitctl` (bdffe9d1) on a df07 copy (equivalent payload): +121, then unchanged.
