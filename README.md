# claude-shorts

![claude-shorts header](claude-shorts-header.jpeg)

Interactive longform-to-shortform video creator powered by [Claude Code](https://code.claude.com/docs). Extracts viral-ready vertical clips from long videos using Claude as the intelligent orchestrator with Remotion-rendered premium animated captions.

> This is an updated fork of [AgriciDaniel/claude-shorts](https://github.com/AgriciDaniel/claude-shorts). See [CHANGELOG.md](CHANGELOG.md) for what changed.

## How It Works

Claude Code guides you through an interactive pipeline:

1. **Preflight** - Validates the input (file or URL), tools and disk space; allocates a per-video work directory
2. **Transcribe** - Whisper with word-level timestamps: MLX on Apple Silicon, faster-whisper on an NVIDIA GPU or the CPU (cached per video)
3. **Look** - Claude views a contact sheet of the video and picks the layout: talking-head, podcast, or screen recording
4. **Analyze** - Claude reads a compact timestamped transcript and scores candidate segments (optionally with YouTube "most replayed" peaks as leads)
5. **Present** - Candidates in a table with scores, hooks, rationale and the exact opening and closing lines; duplicates removed
6. **Approve** - You pick segments, adjust timecodes, choose caption style and platform (Claude asks in question dialogs, so the run continues without permission prompts)
7. **Snap Boundaries** - Cut points move to sentence boundaries and real silences
8. **Prepare** - Clips are cut, Claude reviews the caption text, long pauses and fillers are jump-cut out (optional), hooks are re-checked against the final words, and the result is reframed
9. **Render** - Remotion renders 1080x1920 video with animated captions; Claude checks frames of the result
10. **Export** - Platform-optimized encoding, validation (including loudness), upload copy (title, description, hashtags, optional source credit) and a review page

**Compose mode** makes reels with no source video: give Claude a brief, and it writes a storyboard of animated titles, numbers, lists, website screenshots and pictures in your brand's colours and fonts, renders it with Remotion, and exports it through the same export, validation and review steps. See [references/compose.md](references/compose.md) and the example in [examples/compose/](examples/compose/).

## Features

- **Claude-powered segment scoring** - 5-dimension rubric (hook strength, coherence, emotion, value density, payoff). No keyword heuristics: Claude reads the whole transcript. Every candidate shows its exact first and last spoken line, overlapping picks are removed, and the full list is kept in `candidates.json`.
- **Clip length presets** - 20-60 s by default, 15-35 s for one-idea clips, up to 180 s; measured on the final cut.
- **Replay leads** - Optional: YouTube's "most replayed" peaks, mapped to transcript lines, point Claude at moments worth a look (never part of the score).
- **Review page** - `review.html` next to the exports: a player per short, source range, score, hook, validation, QA notes and upload copy with copy buttons.
- **Visual checks** - Claude looks at contact sheets of the source, the computed crops, and the rendered shorts, so a crop that misses the speaker is caught before you see it.
- **Smart reframing** - Face tracking that follows a moving speaker and starts again at each camera cut, stacked split-screen for two-person podcasts, and cursor-following zoom with a blurred backdrop for screen recordings (tall screen recordings are shown whole).
- **Caption review** - Claude fixes mis-heard names and jargon, drops fillers, and marks key words for emphasis, without ever shifting caption timing. English and Polish hesitation sounds (um/uh, yyy/eee) are removed automatically.
- **3 caption styles** - Bold (ALL CAPS, yellow highlights), Bounce (bouncy spring, rotating colors), Clean (minimal fade-in). Pages break at pauses, and long words shrink to stay inside the platforms' UI-safe zones.
- **Jump cuts** - Optionally removes long pauses, "um"s and the fillers Claude flags, from the video itself. Pauses are measured in the real audio, cuts are click-free, and captions are re-timed to match.
- **Active-speaker switching** - In two-person shots the crop cuts to whoever is talking (detected from mouth movement while there is sound), falling back to split-screen when it cannot tell.
- **Punch-in zoom** - A slight zoom alternates at each jump cut so cuts read as camera changes.
- **B-roll** - Point it at a folder of your own clips and images; Claude looks at them and places cutaways on the words they illustrate.
- **Music bed** - Optional background track, looped to length and ducked under speech.
- **Style profile** - Your usual choices (style, platform, pacing, music, spellings, things to avoid) are saved and reused, so later runs ask fewer questions.
- **Audio-aware boundary snapping** - Never cuts mid-word or mid-sentence.
- **Proper loudness** - Two-pass normalisation to -14 LUFS with a peak limiter, then measured again on every export (loudness, true peak, audio/video length).
- **Safe by default** - URL downloads get a fixed file name (`yt-<id>.mp4`), never the video title, and only the first video of a playlist. The skill pre-approves only its own scripts: any other command still asks.
- **Linux and macOS** - MLX transcription on the Apple Silicon GPU; CUDA for transcription and NVENC for export when an NVIDIA GPU is present; everything also runs on the CPU.

## Prerequisites

- **FFmpeg**, **jq**
- **Node.js 20+** (runs Remotion) and **[bun](https://bun.sh)** (installs its packages)
- **[uv](https://docs.astral.sh/uv/)** recommended: setup then builds the venv on Python 3.13 and downloads that Python if needed. Without uv, Python 3.10+ is required.
- **Claude Code**
- **NVIDIA GPU** optional (CUDA transcription + NVENC encoding)
- **yt-dlp** optional (start from a video URL)

Arch / Omarchy:

```bash
sudo pacman -S --needed ffmpeg jq nodejs uv yt-dlp
curl -fsSL https://bun.sh/install | bash
# Omarchy users who manage Node with mise can skip nodejs:  mise use -g node@lts
```

Debian / Ubuntu: `sudo apt install ffmpeg jq nodejs`, then bun (`curl -fsSL https://bun.sh/install | bash`) and uv (`curl -LsSf https://astral.sh/uv/install.sh | sh`).

macOS (with [Homebrew](https://brew.sh)):

```bash
brew install ffmpeg jq node uv yt-dlp oven-sh/bun/bun
```

On Apple Silicon, transcription runs on the GPU with [MLX Whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper), several times faster than the CPU. Intel Macs transcribe on the CPU; use `--model small` there for long videos. The scripts are written for the bash 3.2 and BSD tools that ship with macOS, and the CI workflow includes a macOS job.

## Installation

```bash
git clone https://github.com/AlanRockefeller/claude-shorts-updated.git
cd claude-shorts-updated
bash install.sh
```

`install.sh` copies the skill to `~/.claude/skills/shorts/` and runs `setup.sh` there, which:

- Creates the skill's own Python venv at `~/.shorts-skill/` (Python 3.13 with uv; `SHORTS_VENV` picks another path) and rebuilds it if its Python has gone, for example after a Homebrew upgrade
- Installs `faster-whisper`, `numpy` and `opencv-python-headless`. No PyTorch is needed.
- On Apple Silicon, installs `mlx-whisper` for GPU transcription (without its PyTorch dependency)
- On NVIDIA systems, installs the CUDA runtime wheels that CTranslate2 needs (unless system CUDA libraries are already loadable)
- Runs `bun install --frozen-lockfile` for the Remotion project and pre-downloads Remotion's headless browser

The scripts use `SHORTS_VENV`, then `~/.shorts-skill/`, then an older shared `~/.video-skill/` (preflight warns about that one). If you build the venv at a custom `SHORTS_VENV`, also add `"SHORTS_VENV": "/path"` under `env` in `~/.claude/settings.json`, so the skill finds it.

For development, `bash install.sh --link` symlinks your checkout instead of copying, so edits take effect immediately.

To remove: `bash uninstall.sh`. It removes the installed copy or link; a source checkout that lives at the skill path is kept. Add `--all` to also delete the venv and the work files (including downloads). Under a custom `SHORTS_TMP`, `--all` deletes only the work directories the skill created there, never the folder itself. Whisper models in the Hugging Face cache, your profile and your exported shorts are kept.

The repository also works as a Claude Code plugin (`.claude-plugin/plugin.json`; the skill is then `shorts:shorts`). Run `bash setup.sh` in the plugin's directory after each plugin update: the Remotion packages live next to the skill.

### Windows

Use [WSL 2](https://learn.microsoft.com/en-us/windows/wsl/install) and follow the Linux steps inside it.

## Usage

In Claude Code:

```
/shorts ~/Videos/my-talk.mp4
/shorts https://www.youtube.com/watch?v=...     (needs yt-dlp; only for content you may reuse)
/shorts three 30-second reels for our new pricing page, copy in ./site/pricing.md
```

The skill pre-approves its own commands only until your next chat message. It asks its questions in dialogs so a run normally needs no prompts, but a change you ask for later in chat prompts again. For prompt-free runs, add the allow rules in [references/options-and-troubleshooting.md](references/options-and-troubleshooting.md#permission-prompts) to your settings.

See the **[User Guide](docs/GUIDE.md)** for jump cuts, two-person layouts, b-roll, music, the style profile and tuning tips.

### Example Interaction

```
You: /shorts ~/Videos/my-talk.mp4

Claude: [Transcribes, looks at the video, scores segments]

| # | Time          | Dur  | Score | Hook                           |
|---|---------------|------|-------|--------------------------------|
| 1 | 04:22 - 05:01 | 39s  | 87    | "Nobody talks about this..."  |
| 2 | 12:45 - 13:28 | 43s  | 82    | "Here's the exact framework." |
| 3 | 08:11 - 08:52 | 41s  | 79    | "I tested this for 6 months." |

Claude: [Asks in a dialog: which clips, caption style, platform, jump cuts]

You: 1 and 3, bounce, youtube, pauses and fillers

Claude: [Snaps boundaries, reframes, reviews captions, renders, checks frames, exports]

Output: shorts/my-talk/short_01_yt.mp4, short_03_yt.mp4 (+ short_01.md, short_03.md with titles and hashtags, and review.html)
```

### Where files go

| What | Where | Override |
|------|-------|----------|
| Finished shorts, upload copy, `review.html` | `./shorts/<video-name>/` | pass an output dir to the skill |
| Videos downloaded from a URL | `~/.cache/claude-shorts/downloads/` | `SHORTS_TMP` |
| Work files (transcript cache, clips, renders) | `~/.cache/claude-shorts/<video>-<hash>/` | `SHORTS_TMP` |
| Compose-mode work files | `~/.cache/claude-shorts/compose/<project>/` | — |
| Python venv | `~/.shorts-skill/` | `SHORTS_VENV` |
| Style profile | `~/.config/claude-shorts/profile.md` | `SHORTS_PROFILE` |

Work files default to `~/.cache` rather than `/tmp` because `/tmp` is a RAM-backed tmpfs on Arch-based systems.

## Project Structure

```
claude-shorts/
├── SKILL.md                    # The interactive pipeline (Claude Code skill)
├── install.sh / setup.sh       # Install skill + dependencies
├── uninstall.sh                # Remove the skill (--all: venv and work files too)
├── scripts/
│   ├── fetch_source.sh         # URL download to a safe name, source metadata
│   ├── preflight.sh            # Input/tool validation, work directory allocation
│   ├── py.sh                   # Runs a pipeline Python script with the skill's venv
│   ├── detect_gpu.sh           # MLX / CUDA / NVENC capability report
│   ├── transcribe.py           # MLX Whisper or faster-whisper → transcript.json + transcript.txt
│   ├── detect_content.py       # Heuristic content type (face stats)
│   ├── contact_sheet.py        # Frame grids for Claude's visual checks
│   ├── youtube_leads.py        # Optional YouTube replay-peak leads
│   ├── candidates.py           # Candidate evidence, scores, duplicates; final opener/payoff check
│   ├── snap_boundaries.py      # Sentence- and silence-aware cut points
│   ├── extract_clips.sh        # Stream-copy clip extraction
│   ├── jumpcut.py              # Cut long pauses and fillers out of the clips
│   ├── compute_reframe.py      # Face tracking, speaker switching, split-screen, cursor tracking
│   ├── active_speaker.py       # Who is talking, from mouth movement
│   ├── broll.py                # B-roll catalogue and word-anchored timing
│   ├── add_music.sh            # Music bed with ducking
│   ├── music_check.py          # Loudness of a music bed over time; quiet-intro check
│   ├── captions.py             # Per-segment caption tracks + Claude's edits
│   ├── export.sh               # Platform encodes, two-pass loudnorm, peak limiter
│   ├── validate.sh             # Output checks, loudness and true peak
│   ├── review_page.py          # review.html for the finished shorts
│   ├── compose_storyboard.py   # Compose mode: storyboard checks, render props, scene contact sheets
│   ├── facedet.py              # YuNet face detector wrapper
│   ├── cuda_libs.py            # Finds/loads the CUDA libraries CTranslate2 needs
│   └── shorts_common.py, lib.sh
├── models/                     # YuNet face detection model (232 KB, MIT)
├── remotion/
│   ├── render.mjs              # Bundle-once-render-many orchestrator
│   ├── compose.mjs             # Compose mode: render storyboards, take website screenshots
│   ├── serve.mjs               # Loopback file server shared by both renderers
│   └── src/                    # Compositions, layouts, caption styles, compose scenes
├── docs/GUIDE.md               # User guide for the optional features
├── references/                 # Scoring rubric, upload copy, b-roll and music, compose mode, options, caption/platform specs, Remotion notes
├── examples/compose/           # A compose-mode storyboard, theme and site
└── tests/                      # pytest unit tests + synthetic end-to-end smoke test
```

## Caption Styles

| Style | Font | Animation | Best For |
|-------|------|-----------|----------|
| **Bold** | Montserrat Bold | Pop-in spring, yellow active word | Business, education |
| **Bounce** | Bangers | Bouncy scale 70-120-100%, rotating colors | Entertainment, energy |
| **Clean** | Inter Bold | Fade-in opacity, white + shadow | Professional, interviews |

## Layouts

| Content Type | Layout | Notes |
|--------------|--------|-------|
| **Talking-head** | Full-frame 9:16 crop on the speaker | Static when they sit still, smooth pan when they move |
| **Podcast** | Both speakers in one crop, cuts to the active speaker, or stacked split-screen | When they are too far apart for one crop: switch if the speaker can be detected, else split (`--podcast-layout`) |
| **Screen recording** | Zoomed inset over a blurred backdrop | Pans to follow the cursor (the full width without one); `--zoom` sets how much of the screen is shown; a tall recording is shown whole |

## Platform Export Specs

| Platform | Codec | Bitrate | Audio |
|----------|-------|---------|-------|
| **YouTube Shorts** | H.264 High 4.2 | 12 Mbps | AAC 192k |
| **TikTok** | H.264 | CRF 18, max 10 Mbps | AAC 128k |
| **Instagram Reels** | H.264 High 4.2 | 4.5 Mbps (max 5 Mbps) | AAC 128k |

All three accept clips up to 3 minutes; the default candidate length is 20-60 seconds (15-35 s preset for one-idea clips).

## Testing

```bash
uv venv .venv --python 3.13 && uv pip install -p .venv -r requirements.txt pytest
.venv/bin/pytest tests/                               # unit tests (no GPU or Whisper model needed)
PYTHON=.venv/bin/python bash tests/smoke.sh           # synthetic end-to-end run, everything but the render
PYTHON=.venv/bin/python bash tests/smoke.sh --render  # ...including Remotion render, music, export and validation
(cd remotion && bun install --frozen-lockfile && bun run typecheck)
```

The smoke test generates its own video and transcript, so it does not need a Whisper model.

## Dependencies

### Python (installed via `setup.sh`)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) - Whisper on CTranslate2 (CUDA or CPU)
- [mlx-whisper](https://pypi.org/project/mlx-whisper/) - Whisper on the Apple Silicon GPU (Apple Silicon only)
- [opencv-python-headless](https://opencv.org/) - YuNet face detection, cursor tracking, contact sheets
- [numpy](https://numpy.org/)

### Node.js (installed with bun via `setup.sh`)
- [Remotion v4](https://remotion.dev/) - React-based video rendering. Free for individuals and small teams; larger companies need a [company licence](https://www.remotion.dev/license).
- [React 19](https://react.dev/), [Zod](https://zod.dev/)

### Bundled assets
- Caption fonts from Google Fonts under the [SIL Open Font License](remotion/public/fonts/OFL.txt): Montserrat Bold, Bangers, Inter Bold
- [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) face detection model, [MIT](models/LICENSE-yunet.txt)

## How Segment Scoring Works

Claude scores each candidate on 5 weighted dimensions:

| Dimension | Weight | What Claude Looks For |
|-----------|--------|----------------------|
| Hook Strength | 0.30 | Bold claims, curiosity gaps, value promises, pattern interrupts |
| Standalone Coherence | 0.25 | Makes complete sense without any context from the rest of the video |
| Emotional Intensity | 0.20 | Strong opinions, surprise reveals, humor, passion |
| Value Density | 0.15 | Actionable insights, data points, frameworks per second |
| Payoff Quality | 0.10 | Satisfying conclusion - punchline, reveal, call-to-action |

Final score = weighted sum, scale 0-100. Minimum threshold: 60.

## License

[MIT](LICENSE)

---

## Original Author

Built by [Agrici Daniel](https://agricidaniel.com/about) - AI Workflow Architect.

- [Blog](https://agricidaniel.com/blog) - Deep dives on AI marketing automation
- [AI Marketing Hub](https://www.skool.com/ai-marketing-hub) - Free community, 2,800+ members
- [YouTube](https://www.youtube.com/@AgriciDaniel) - Tutorials and demos
- [All open-source tools](https://github.com/AgriciDaniel)
