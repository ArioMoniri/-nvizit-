# Media pack (not code)

`onvizit-media-df07fc0a0a17.tar`: the voices and videos for clip manifest `df07fc0a0a17` (main 9df2320):
772 voice clips, 38 lip-synced line videos and the 69 original masters (owner decision 110), 58 MB.
Built on the cloud pod on 2026-12-21 with `scripts/bundle/media_pack.sh` and checked by the installer's
own check (`onvizit_ctl.media.check`). Orphan branch: it shares no history with main.

Check and install on the hospital server (docs/ops/install.md):

    sha256sum -c onvizit-media-df07fc0a0a17.tar.sha256
    sudo sh onvizit-<v>-linux-x86_64.run --local-db --media onvizit-media-df07fc0a0a17.tar

A release with another clip manifest needs its own pack.
