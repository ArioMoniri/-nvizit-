# Media pack (not code)

**Next: `onvizit-media-f23a0300be37.tar`** (192,993,280 bytes, sha256 16b13687…ee98): the pack for clip manifest
`f23a0300be37` (#314: en/ar/ru, decisions 144 and 147). 2,854 voice clips (Turkish plus 2,001 en/ar/ru: the
1,986 pack and booth lines, and the 15 lines the booth says from the settings, Viva's three intro lines and the
colleague's hand-over and return lines in en/ar/ru, with the default colleague name), 76 line videos,
2,151 masters. A master that is the same file as its clip is stored as a hard link, so it travels
once. It is over GitHub's 100 MB file limit, so it is kept as parts (`.part-00` … `.part-02`). `.parts` lists each
part's sha256 and the whole file's.

    cat onvizit-media-f23a0300be37.tar.part-* > onvizit-media-f23a0300be37.tar
    grep -E '  onvizit-media-f23a0300be37.tar$' onvizit-media-f23a0300be37.tar.parts | sha256sum -c -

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
Kept beside it (the current pack and the next): `onvizit-media-f23a0300be37.tar` above, and the deltas
5f82→ad80, ad80→f98f and f98f→f23a. The 5f82d1007a8f and f98fe4c387d7 full packs have been removed (they stay in
this branch's history; f98f was never a release's manifest). A kit made by `scripts/ops/move-kit.sh` takes the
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
