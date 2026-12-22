# Media pack (not code)

**Current: `onvizit-media-ad80e025c000.tar`** (83,947,520 bytes): the voices and videos for clip manifest
`ad80e025c000` (main 716bb53e, #316): 853 voice clips, 76 lip-synced line videos and 150 original masters. It is
the r27 pack below plus the 43 clips of #316, checked by the installer's own check (`onvizit_ctl.media.check`).
Kept beside it, per the owner's rule (the current pack and the one before):
`onvizit-media-5f82d1007a8f.tar` and the delta from it to ad80. A kit made by `scripts/ops/move-kit.sh` takes the
pack named after its install file's clip manifest (#321).

    sha256sum -c onvizit-media-ad80e025c000.tar.sha256
    sudo sh onvizit-<v>-linux-x86_64.run --local-db --media onvizit-media-ad80e025c000.tar

## Previous: onvizit-media-5f82d1007a8f.tar

`onvizit-media-5f82d1007a8f.tar`: the voices and videos for clip manifest `5f82d1007a8f` (PR #262, clips r26):
810 voice clips, 76 lip-synced line videos and the 107 original masters (owner decision 110), 77,025,280 bytes (73.5 MiB).
Built on the cloud pod on 2026-12-21 with `scripts/bundle/media_pack.sh` and checked by the installer's
own check (`onvizit_ctl.media.check`). Orphan branch: it shares no history with main. It replaces
`onvizit-media-df07fc0a0a17.tar` (772 clips, 38 videos), which fits no release built after #262.

Check and install on the hospital server (docs/ops/install.md):

    sha256sum -c onvizit-media-5f82d1007a8f.tar.sha256
    sudo sh onvizit-<v>-linux-x86_64.run --local-db --media onvizit-media-5f82d1007a8f.tar

A release with another clip manifest needs its own pack.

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
