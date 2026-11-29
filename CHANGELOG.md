# Changelog

## Unreleased (v3.0.0)

Re-run `bash install.sh`: setup now needs bun, builds the skill's own venv, and adds MLX on Apple Silicon.

### Fixed
- **A hostile video title could run shell commands.** URL downloads were named after the video title, and SKILL.md put paths in double quotes, where the shell expands `$(...)`. Downloads now go through `fetch_source.sh` to `yt-<id>.mp4` (`--restrict-filenames`, H.264 preferred) under the work root, SKILL.md single-quotes user paths, and `allowed-tools` pre-approves only the skill's own scripts and its work/output/profile directories instead of all of Bash.
- **A playlist or channel URL downloaded every video.** `fetch_source.sh` now takes only the first one and says so in `note`.
- **Permission prompts after the first reply.** Claude Code clears the `allowed-tools` grant at the user's next message. SKILL.md and compose mode now ask every question with AskUserQuestion, which keeps the turn; `references/options-and-troubleshooting.md` gives persistent allow rules.
- **Transcription broke with PyAV 19** (pinned `av<19`; preflight checks it). Word times now stay on the source clock when the audio starts late, and the last word never ends past the media.
- **Jump cuts** rejected clips whose audio starts late. Cuts now keep the clip clock, an interrupted run is completed on the next run, and a word that stays, or one Claude replaced, is never cut into. Clips whose audio ends a few frames before the picture (common in real downloads) no longer fail verification: up to 0.2 s of silence pads the tail.
- **Boundary snapping** treats `--max-duration` as a hard limit (the last whole word inside it when no sentence end fits), keeps the approved times of a segment without speech, and reports segments that share footage.
- **Captions** could stay up through pauses and run past the safe area. Pages now break at pauses of 400 ms or more, hold 120 ms after the last word, and long words shrink to fit. A removed hesitation or deleted word that opened a sentence passes its capital letter to the next word ("YYY, taka…" → "Taka…").
- **A face-tracked crop moved in half-second steps** in clips with a camera cut: every keyframe was played as a jump. The crop now glides while the person moves and jumps only at a camera cut or where the person is suddenly somewhere else (a layout change), on the exact frame of the change (`"cut": true` on that keyframe).
- **Reframing** lost the speaker at camera cuts and cropped tall screen recordings. Tracking starts again in each shot, podcast layouts survive cuts when both speakers keep their seats, speaker switches need sound, a screen recording without a detectable cursor shows its full width, and a tall one is shown whole.
- **Candidates** kept stale evidence after a move, dropped short words at the edges, and merged unspaced Japanese sentences.
- `uninstall.sh` deleted an unpacked checkout at the skill path and, with `--all`, could delete a whole custom `SHORTS_TMP`; it now keeps any source checkout and deletes only the work directories the skill marked (downloads included). `uninstall.ps1` parses again.
- Decimal commas in some locales broke shell arithmetic and FFmpeg filters (`LC_ALL=C`); `fetch_source.sh --dir` without a value looped forever.
- SKILL.md asked six questions in a call limited to four; it now asks at most four, then music, b-roll and credit only when they apply.
- Python commands in SKILL.md relied on Claude substituting the venv interpreter; they now run through `scripts/py.sh`, which always uses it.
- **Compose mode, from the first real reels:** `slide` and `wipe` showed both scenes' text at once (the scene background lost its colour after the first frame); non-breaking spaces broke lines, and Polish one-letter words ("z", "w", "i") could end a line (now bound automatically for `lang: "pl"`); `*accent*?` rendered a space before the punctuation; a counting `stat` showed its suffix with the wrong number ("1 lat"; the suffix now appears when the count lands); the phone frame's dynamic island covered the top of a screenshot; kinetic text left lone words on the last line (now balanced per paragraph); the reading-time check counted contact lines and each digit group of a phone number.
- **`compose.mjs shoot` could not start its browser on Linux** (Ubuntu 23.10 and later, CI runners): Chrome exited before it listened. It now starts without the sandbox on Linux, as Remotion's renderer does, and a browser that exits reports its last output.
- **Exports with a music bed peaked at -0.3 dBTP.** `export.sh` now limits peaks at -1.5 dBFS at the delivery sample rate after the two-pass loudnorm, so AAC overshoot stays below -0.5 dBTP.

### Added
- **Compose mode** (`references/compose.md`, `compose_storyboard.py`, `remotion/compose.mjs`): motion-graphics reels from a JSON storyboard and a brand theme (titles, kinetic text, counting numbers, lists, website screenshots, pictures, quotes, outro), with website screenshots, scene contact sheets, and the same export, validation and review steps. `validate.sh --allow-silent` accepts reels without music. Example in `examples/compose/`.
- Compose mode: `valign` (`top` / `center` / `bottom`, per scene or storyboard; `center` now centres on the frame within the safe zone instead of sitting high), `shoot` steps (`--click`, `--fill`, `--wait-for`) and `#anchor` scrolling with a notice before the first browser download, `sheet --transitions` (frames from the middle of each transition), and reel name, storyboard, hook, scene list and music track on the review page (`add_music.sh` records them in `render/nomusic/music.json`).
- Compose mode: theme `logo_reveal` writes the outro logo on stroke by stroke from a strokes file (pen centrelines with radii, plus optional wipes for text); the outro's line and button follow it. Without it the logo fades in as before.
- `music_check.py`: short-term loudness of a music bed once a second and a suggested `add_music.sh --start` past a quiet intro.
- **MLX transcription** on Apple Silicon (default there; several times faster than the CPU), `--device mps` for CTranslate2's Apple GPU backend, and `--cpu-threads` (default: cores, at most 12). The transcript reports `language_probability`.
- **Language-aware hesitations**: English "um/uh/erm" and Polish "yyy/eee" are removed automatically.
- **Candidate evidence** (`candidates.py resolve`): `WORK/candidates.json` keeps every candidate with a stable ID, scores, the exact spoken opener and payoff with sentence and word IDs, and a duplicate status; overlapping picks are removed before the table.
- **Final-cut check** (`candidates.py final`): after captions and jump cuts, the hook overlay, upload copy and clip length are checked against the final spoken opener and payoff.
- **Clip length preset** `15-35` for one-idea clips, applied to the final length.
- **Upload copy** in the clip's language, an optional source credit from `WORK/source.json`, and optional per-platform variants in the same `short_NN.md` (`references/upload-copy.md`).
- **Review page** (`review_page.py`): `OUT/review.html` with a player per export, source range, score, hook, validation, QA notes and copy buttons; `--csv` also writes `OUT/posting.csv` for handing a batch to someone else.
- **Loudness validation**: `validate.sh` measures integrated loudness and true peak of each export, warns on deviations from -14 LUFS / -1 dBTP, fails on audio/video length mismatch, and can write its report to a file (`--report`).
- **Replay leads** (`youtube_leads.py`, opt-in): YouTube "most replayed" peaks mapped to transcript lines in `WORK/moment_leads.txt`, read as leads in Step 4 and never scored.
- SKILL.md runs long downloads, transcriptions and renders in the background or with a long timeout, and reports progress.
- "Changing a finished run" table: which step to restart from for copy, hook, style, caption, layout, timing and music edits.
- Tests for transcription, the shell entry points and compose mode; CI runs a real tiny-model transcription and a PowerShell parse check.

### Changed
- **Setup** uses uv with Python 3.13 when available, rebuilds a venv whose Python has gone, builds the skill's own `~/.shorts-skill` instead of reusing `~/.video-skill`, and tells you to set `SHORTS_VENV` in Claude Code's `env` for a custom path. Remotion packages install with bun (`bun.lock`; `package-lock.json` removed).
- The repository validates as a Claude Code plugin (skill `shorts:shorts`).
- B-roll and music instructions moved from SKILL.md to `references/broll-and-music.md`; the profile template, reframing details and the change table moved to `references/options-and-troubleshooting.md`.

## v2.0.0

Modernisation pass. Work files and command lines changed; re-run `bash install.sh`.

### Fixed
- **Fresh installs crashed in content detection and reframing.** MediaPipe 1.x removed the `mp.solutions` API. Face detection now uses OpenCV's YuNet model (bundled, 232 KB); MediaPipe is no longer a dependency.
- **Installed skill had no Remotion dependencies.** `install.sh` copied the project without `node_modules` and nothing installed them there, so preflight failed. `install.sh` now runs setup in the installed location.
- **Transcripts were too large for Claude to read**, and the caption clean-up step asked Claude to rewrite the entire word-level JSON. There is now a compact `transcript.txt` reading view, and captions are edited through a small per-segment edit list (`captions.py`).
- **Stale files leaked between runs.** Every video gets its own work directory; clips and renders are cleared before being rebuilt; exports are skipped only when newer than their render.
- **Boundary snapping:** silence detection decoded the whole video (with a 120 s timeout that long videos hit) and could start a clip in the middle of a long pause; over-long clips were truncated mid-word. Now only a few seconds around each cut are analysed, cuts sit just before the first sound, and length limits are applied at sentence ends.
- **Podcast crops landed between the two speakers** (average of both face positions). Speakers are now clustered; far-apart speakers get a stacked split-screen.
- **Hook text sat under the platform header** (40 px from the top). Hook and captions now respect a shared safe-zone layout.
- `export.sh` hid FFmpeg errors and died if NVENC was listed but unusable; it now logs errors and falls back to libx264. `detect_gpu.sh` no longer aborts when FFmpeg has no NVENC encoders.
- Shell scripts no longer need `bc` (not installed by default on Arch) or `rsync`, and build JSON with `jq` so paths with quotes or spaces are safe.
- Clean caption style highlighted the active word by making it *dimmer*; it is now the brightest word.

### Changed
- Default Whisper model is `large-v3-turbo` (much faster than `large-v3` for a small accuracy cost; `--model large-v3` is still available). New options: `--language`, `--initial-prompt`, `--batch-size`. Transcripts are cached per video.
- PyTorch is no longer installed (it was only used to detect CUDA). GPU transcription loads the CUDA runtime libraries CTranslate2 needs (pip wheels or system libraries; `scripts/cuda_libs.py` reports what is required), with automatic CPU fallback.
- Work files default to `~/.cache/claude-shorts/` instead of `/tmp` (tmpfs on Arch/Omarchy). Finished shorts go to `./shorts/<video-name>/`.
- Remotion 4.0.422 → 4.0.542, pinned to exact versions. Renders are tagged BT.709, follow the source frame rate (up to 60 fps), and use a higher-quality intermediate.
- Export uses two-pass loudness normalisation (measured, then linear) instead of single-pass dynamic mode.
- Clips up to 180 s are allowed (all three platforms now accept 3-minute shorts); the default candidate length is 20-60 s.
- SKILL.md uses `${CLAUDE_SKILL_DIR}` and `$ARGUMENTS`; `/shorts <file or URL>` works directly.
- Node.js 20+ (18 is end-of-life). Package-manager hints are distro-aware (pacman/apt/dnf/brew).

### Added
- **Jump cuts** (`jumpcut.py`): optionally remove long pauses and filler words from the clips themselves. Pauses come from the real audio (threshold relative to the clip's loudness), fillers from the transcript ("um/uh" plus the words Claude deletes during caption review). Audio is cut sample-accurately with short fades, video on frame boundaries without accumulating drift, and captions are re-timed. Re-runnable and reversible (`--restore`).
- **Active-speaker switching** (`active_speaker.py`, `compute_reframe.py --podcast-layout`): for two speakers who do not fit one crop, cut to whoever is talking, found from mouth-region motion. Cuts need a clear lead held for a moment and are never closer than 1.5 s; falls back to split-screen when detection is not confident.
- **Punch-in zoom at jump cuts**: the renderer alternates an 8% zoom at each jump-cut join (people on camera only; `--no-punch-in`, `--punch-zoom`).
- **B-roll** (`broll.py`, `render.mjs --broll`): catalogue a folder of clips/images as thumbnail sheets for Claude, then place full-frame cutaways anchored to transcript words, correctly re-timed through jump cuts. Stills get a slow push-in.
- **Music bed** (`add_music.sh`): loop a track to length, fade it out, and duck it under speech with a sidechain compressor; re-runnable and removable.
- **Style profile**: saved preferences and standing notes in `~/.config/claude-shorts/profile.md`, read at the start of each run.
- **macOS support**: shell scripts work with bash 3.2 and BSD tools, setup finds a Homebrew Python when the system one is too old, and the CI workflow includes a macOS job.
- Visual QA: contact sheets of the source, the computed crops, and the rendered shorts for Claude to inspect (`contact_sheet.py`).
- Face tracking that pans to follow a moving speaker; split-screen podcast layout; blurred backdrop for screen recordings.
- Caption review by Claude: fix mis-heard words, delete fillers, mark emphasis words (rendered in an accent colour).
- Video URL input via `yt-dlp` (optional).
- Upload copy (title, description, hashtags) written next to each short.
- `extract_clips.sh`, `render.mjs --only/--fps/--background/--concurrency`, `SHORTS_CHROME` to use an installed browser.
- Tests: pytest unit tests, a synthetic end-to-end smoke test, and a CI workflow.

## v1.1.0

- Renamed caption styles from creator names to generic: Bold, Bounce, Clean
- Renamed skill command from `/claude-shorts` to `/shorts`
- Audio loudnorm normalization in export pipeline
- Skip existing exports instead of overwriting
- Use segment ID for clip/output filenames instead of array index
- Render retry logic (1 automatic retry before skipping)
- Snap boundaries tolerance fix for edge-case word alignment
- Batch frame extraction for content detection
- Configurable temp directory via `$SHORTS_TMP`

## v1.0.0 — Initial Release

- 10-step interactive pipeline for longform-to-shortform video creation
- 3 caption styles: Bold, Bounce, Clean
- Remotion v4 rendering with spring animations and word-level karaoke highlighting
- GPU-accelerated transcription via faster-whisper
- Audio-aware boundary snapping (never cuts mid-word or mid-sentence)
- Cursor tracking for screen recordings
- Face tracking for talking-head content
- Platform-optimized export for YouTube Shorts, TikTok, and Instagram Reels
- NVENC GPU encoding with automatic CPU fallback
