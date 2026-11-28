# claude-shorts

Standalone interactive shortform video creator. Extracts viral-ready short clips from longform videos using an interactive Claude Code workflow with Remotion-rendered premium captions.

## Architecture

- **Claude Code** is the orchestrator — reads the transcript, scores segments, looks at contact sheets, reviews captions, talks to the user. The workflow lives in `SKILL.md`; detail that only some runs need lives in `references/`.
- **faster-whisper** (CTranslate2) transcribes with word-level timestamps. CUDA if available, CPU otherwise. No PyTorch.
- **OpenCV YuNet** detects faces for content classification and reframing (`models/face_detection_yunet_2023mar.onnx`).
- **Remotion** renders 1080x1920 vertical video with animated captions (single pass).
- **FFmpeg** cuts segments (stream copy) and does platform-specific export encoding.

## Key Commands

```bash
bash install.sh          # Copy skill to ~/.claude/skills/shorts/ and install its dependencies
bash install.sh --link   # Symlink this checkout instead (development)
bash setup.sh            # Dependencies only, for this checkout

pytest tests/                                  # Unit tests (needs requirements.txt + pytest; test_workflow.py needs only the stdlib)
PYTHON=python3 bash tests/smoke.sh --render    # Synthetic end-to-end run (no Whisper model needed)
(cd remotion && npm run typecheck)
```

Run the tests after changing anything under `scripts/` or `remotion/`.

## Data flow

All intermediate files live in a per-video work directory printed by `preflight.sh` (`WORK`):

```
source.json                        written by Claude from fetch_source.sh (URL, title, channel, video_id)
transcript.json / transcript.txt   transcribe.py     (txt is the reading view for Claude)
moment_leads.txt                   youtube_leads.py  (optional; replay peaks -> transcript lines, leads only)
candidates.json                    written by Claude -> candidates.py resolve (stable ids, scores, opener/payoff
                                                       with sentence/word ids, duplicate status; read by a future UI)
approved_segments.json             written by Claude  (segments[].candidate_id links back to candidates.json)
snapped_segments.json              snap_boundaries.py (adds word_start / word_end)
clips/clip_NN.mp4                  extract_clips.sh
caption_edits.json                 written by Claude  (delete / replace / emphasis by word index)
clips/uncut/, segments[].keep      jumpcut.py         (optional: recuts clips, records kept ranges
                                                       and render_duration in snapped_segments.json)
captions.json                      captions.py apply  (clip-local ms, re-timed through `keep`)
reframe.json                       compute_reframe.py (layout: fill | framed | split; crop_mode pan | cut;
                                                       run on the cut clips)
broll_plan.json -> broll.json      written by Claude -> broll.py apply (optional; word-anchored cutaways)
render/short_NN.mp4                remotion/render.mjs (punch-ins from segments[].keep, --broll)
render/nomusic/                    add_music.sh        (optional; originals before the music bed)
qa/*.jpg                           contact_sheet.py
qa/notes.json                      written by Claude  (one QA line per short)
validation.json                    validate.sh --report
OUT/short_NN*.mp4, short_NN.md     export.sh; upload copy written by Claude (references/upload-copy.md)
OUT/review.html                    review_page.py
```

URL downloads go to `<work root>/downloads/yt-<id>.mp4` (`fetch_source.sh`).

Conventions:
- Scripts print JSON on stdout and exit non-zero on failure.
- `transcript.json` is large; nothing should require Claude to read or rewrite it. Add a compact view or an edit-list instead.
- Layout constants and platform safe zones are in `remotion/src/styles/layout.ts`.
- SKILL.md runs Python scripts as `bash ROOT/scripts/py.sh NAME.py` and pre-approves only the commands listed in its `allowed-tools` frontmatter (`Bash(bash ${CLAUDE_SKILL_DIR}/scripts/<name>.sh *)`). A new shell entry point needs a rule there; a new Python script needs none. Never widen it to bare `Bash`: file names and transcripts are untrusted text.
- All `remotion` / `@remotion/*` packages must be the same exact version (no `^`).
- Shell scripts must run on macOS's bash 3.2 with BSD userland as well as Linux: no `sha1sum`/`realpath`/`stat -c` without the fallbacks in `scripts/lib.sh`, no GNU-only flags, and expand possibly-empty arrays as `${arr[@]+"${arr[@]}"}` (bash 3.2 errors on `"${arr[@]}"` under `set -u`). CI runs the smoke test on macOS.

## Python Virtual Environment

Scripts use `~/.video-skill/` if it exists (shared with claude-video), otherwise `~/.shorts-skill/`. Override with `SHORTS_VENV`.

`preflight.sh` prints the environment it found as `venv`; `scripts/py.sh` runs a script with that interpreter. For tests, any environment with `requirements.txt` and `pytest` installed works: pass it to the smoke test as `PYTHON=...`.

## Remotion

```bash
cd remotion && npm run preview       # Remotion Studio
node remotion/render.mjs --help      # Headless render (used by the pipeline)
```

`SHORTS_CHROME=/path/to/chromium` makes the renderer use an installed browser instead of Remotion's downloaded Chrome Headless Shell.

## Work Files

Intermediate files go to `$SHORTS_TMP` (default `~/.cache/claude-shorts/`, not `/tmp`, which is a RAM-backed tmpfs on Arch-based systems). Each source video gets its own subdirectory, which doubles as the transcript cache.

## Dependencies

- FFmpeg, jq (system)
- Python 3.10+ with faster-whisper, numpy, opencv-python-headless
- Node.js 20+ with remotion, @remotion/captions, zod
- NVIDIA GPU optional (CUDA runtime libs for transcription, see `scripts/cuda_libs.py`; NVENC for encoding)
