# Media pack (not code)

**Next: `onvizit-media-f98fe4c387d7.tar`** (191,569,920 bytes, sha256 7164a96d…2d5b): the pack for clip manifest
`f98fe4c387d7` (#314: en/ar/ru, decisions 144 and 147). 2,839 voice clips (Turkish plus 1,986 en/ar/ru),
76 line videos, 2,136 masters. A master that is the same file as its clip is stored as a hard link, so it travels
once. It is over GitHub's 100 MB file limit, so it is kept as parts (`.part-00` … `.part-02`). `.parts` lists each
part's sha256 and the whole file's.

    cat onvizit-media-f98fe4c387d7.tar.part-* > onvizit-media-f98fe4c387d7.tar
    grep -E '  onvizit-media-f98fe4c387d7.tar$' onvizit-media-f98fe4c387d7.tar.parts | sha256sum -c -

`scripts/ops/move-kit.sh` (#321) downloads and joins the parts itself, each one resumed and checked. Use this pack
with a release built after #314 is merged.

**Current (main): `onvizit-media-ad80e025c000.tar`** (83,947,520 bytes): the voices and videos for clip manifest
`ad80e025c000` (main 716bb53e, #316): 853 voice clips, 76 lip-synced line videos and 150 original masters. It is
the r27 pack below plus the 43 clips of #316, checked by the installer's own check (`onvizit_ctl.media.check`).
Kept beside it (the current pack and the next): `onvizit-media-f98fe4c387d7.tar` above, and the deltas
5f82→ad80 and ad80→f98f. The 5f82d1007a8f full pack has been removed (it stays in this branch's history). A kit made by `scripts/ops/move-kit.sh` takes the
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
