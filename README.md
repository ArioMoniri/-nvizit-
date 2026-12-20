# Media store (not code)

The 38 lip-synced line videos (`lipsync/<sha256>.mp4`, silent, 720 px; `manifest.json` has each Higgsfield source job id so the originals can be fetched again) and the mascot motion clips (`mascot/`). Orphan branch: it shares no history with main. Restore: copy `lipsync/` as the render folder for `scripts/bundle/build_bundle.sh --videos`. Checksums: `lipsync/SHA256SUMS`, `mascot.SHA256SUMS`.
