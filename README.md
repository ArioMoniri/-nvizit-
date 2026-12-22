# Media pack (not code)

`onvizit-media-5f82d1007a8f.tar`: the voices and videos for clip manifest `5f82d1007a8f` (PR #262, clips r26):
810 voice clips, 76 lip-synced line videos and the 107 original masters (owner decision 110), 77,025,280 bytes (73.5 MiB).
Built on the cloud pod on 2026-12-21 with `scripts/bundle/media_pack.sh` and checked by the installer's
own check (`onvizit_ctl.media.check`). Orphan branch: it shares no history with main. It replaces
`onvizit-media-df07fc0a0a17.tar` (772 clips, 38 videos), which fits no release built after #262.

Check and install on the hospital server (docs/ops/install.md):

    sha256sum -c onvizit-media-5f82d1007a8f.tar.sha256
    sudo sh onvizit-<v>-linux-x86_64.run --local-db --media onvizit-media-5f82d1007a8f.tar

A release with another clip manifest needs its own pack.
