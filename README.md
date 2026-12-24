# Turkish line videos: media delta bound to clip manifest cbcbb977bb39

`onvizit-media-delta-cbcbb977bb39-cbcbb977bb39-video.tar` (3,379,200 bytes, sha256 in its `.sha256`):
20 lip-synced line videos of Viva for Turkish lines that have a cbcb voice clip but no video, from
`docs/media/render-list-tr.md` / `render-list-tr-videos.tsv` (claude/media-render-list-tr @ 9ed8492c), in list order:
priority 1 (the 4 T.C. lines: onboarding.ask, .pick, .found, .exists) and the first 16 Tier A lines
(answers_saved … hearing_close). Not included: Tier A from hearing_far on, Tier B and Tier C (the credit cap was reached).

    sha256sum -c onvizit-media-delta-cbcbb977bb39-cbcbb977bb39-video.tar.sha256

## Layout

    onvizit-media-delta-cbcbb977bb39-cbcbb977bb39-video/
      DELTA.json                 schema 1, kind "line_videos", from = to = cbcbb977bb39…, clips 0, mouth 0,
                                 videos 20, from_line_videos_sha256 (the cbcb pack's index, 1d4e9719…),
                                 to_line_videos_sha256 (the merged index), videos_total 96
      line_videos-entries.json   the 20 new entries: id, bytes, video_sha256, duration_ms, audio_sha256,
                                 voice_fingerprint (008b12e1c85864c4), tier, priority
      line_videos.json           the cbcb pack's 76 entries plus the 20 (the index the pack's MEDIA.json should name)
      mascot/lines/index.json    the booth's index, same 96 keys (duration_ms, audio_sha256)
      mascot/lines/<key>.mp4     the videos
      SHA256SUMS                 every other file

## The videos

- Same plate, model and settings as the 76: the speaking plate e8c8d815 lip-synced with sync mode bounce; the
  pale-teal backdrop keyed to pure white (the figure kept whole), 720x720, 25 fps, H.264 High yuv420p, CRF 20,
  faststart, no audio track.
- The audio is the cbcb clip for the key, unchanged: each entry's `audio_sha256` equals the clip's in the cbcb
  clip manifest and in the render list. Each video has round(clip seconds × 25) frames, so it ends within half a
  frame (≤ 14 ms here) of its clip.
- Expression: the 76 use the one speaking plate, so the list's expression column (neutral/warm/…) maps to that
  plate as before.

## Applying

The pod's `onvizitctl media apply-delta` (release train / v1.0.0 code) adds clips and mouth envelopes only; it
refuses a delta within one clip manifest that carries no envelopes, so it does **not** apply this one as is.
Two ways in: (a) fold it into the cbcb pack (copy `line_videos.json`, `mascot/lines/index.json` and the 20 mp4s
over the pack, set `MEDIA.json` `line_videos_sha256` to `to_line_videos_sha256` and `videos` to 96, rewrite
`SHA256SUMS`) and import that pack; or (b) extend apply-delta for `kind: "line_videos"`. Checked offline: (a) done
on a copy of the cbcb pack passes the release's `media.check` (3,394 clips, 96 videos, 2,691 masters; every video's
audio is its clip's).
