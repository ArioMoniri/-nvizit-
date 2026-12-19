# On-prem runbook

Operator steps for the offline pod. Each section is added by the change that introduces the step.

## Voice clips: keep a verified copy

The pre-rendered voice clips are not in git. `content/clips/manifest.json` lists each clip with its size and
`audio_sha256`; the audio itself exists only in the clip store of the running stack
(`ONVIZIT_CLIP_FS_ROOT`, files under `clips/`). If that store is lost, every clip has to be rendered again,
which is a paid call. Copy the store out before anything else is moved.

`scripts/bundle/collect_clips.py` needs only Python 3.12 and its standard library. It opens no network
connection, only reads the source store, and prints counts and 12-character hash prefixes.

### 1. Check the store

```sh
python3 scripts/bundle/collect_clips.py verify \
  --clips "$ONVIZIT_CLIP_FS_ROOT" --manifest content/clips/manifest.json
```

Exit code 0 and `N/N manifest clips present with matching hash: OK` mean every clip is there. A missing clip
or one whose bytes differ is listed on stderr and the exit code is 1. `--index FILE` also writes the hash
list.

### 2. Export to a plain folder

```sh
python3 scripts/bundle/collect_clips.py export \
  --clips "$ONVIZIT_CLIP_FS_ROOT" --manifest content/clips/manifest.json --out /path/to/clip-export
```

The folder holds:

| Path | Content |
|---|---|
| `clips/<sha>.mp3` | the audio, byte-identical |
| `clips/<sha>.voice` | voice settings fingerprint of the clip, when the store has one |
| `manifest.json` | the manifest the copy was checked against |
| `SHA256SUMS` | hash index of every file above |

Only clips named in the manifest are copied. Clips rendered on demand during a patient session stay in the
store and are never exported. Nothing is written when a clip is missing or wrong, and `--out` may not be
inside the store. Running the export again into the same folder copies only what is missing.

**Where the copy lives:** keep the export folder on durable storage outside the running stack, on a disk
that is not the pod's own, and keep a second copy with the release media that goes to the hospital. Record
the location in the hand-over notes, not in this repository.

The folder can be checked anywhere with coreutils alone:

```sh
cd /path/to/clip-export && sha256sum --check --strict --quiet SHA256SUMS
```

### 3. Import on the pod

```sh
python3 scripts/bundle/collect_clips.py import \
  --from /path/to/clip-export --clips "$ONVIZIT_CLIP_FS_ROOT" --manifest content/clips/manifest.json
```

The import checks the index, the bundled manifest and every clip before it writes, then copies the clips to
`<store>/clips/` and checks the result. `--manifest` makes it refuse an export that was made from another
manifest than the one of the installed release. Files already in the store that are not manifest clips are
left alone; a damaged manifest clip is replaced. Running it twice changes nothing.
