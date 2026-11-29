# Options and Troubleshooting

`ROOT` is the skill directory, `WORK` the per-video work directory from preflight.

## Options at a Glance

| Setting | Default | How to change |
|---------|---------|---------------|
| Whisper model | `large-v3-turbo` | `transcribe.py --model large-v3` / `small` |
| Transcription device | `auto`: MLX on Apple Silicon, else CUDA, else CPU | `transcribe.py --device mlx\|cuda\|mps\|cpu` |
| CPU threads | number of cores, at most 12 | `transcribe.py --cpu-threads N` |
| Clip length (final, after jump cuts) | 20–60 s | `clip_length: 15-35` (one-idea clips) or `60-180` in the profile or on request; `snap_boundaries.py --max-duration` (a hard limit) |
| Replay leads | off | `replay_leads: yes` in the profile, or ask; YouTube URLs only (`youtube_leads.py`) |
| Upload copy language | the clip's language | ask for another |
| Source credit | ask once per URL source | `credit: yes` / `no` in the profile |
| Screen zoom | 0.55 of source width | `compute_reframe.py --zoom 0.7` |
| Podcast layout (far apart) | cut to the active speaker, else split | `compute_reframe.py --podcast-layout switch\|split\|single` |
| Punch-in at jump cuts | on for people on camera, 8% | `render.mjs --no-punch-in` / `--punch-zoom 1.12` |
| Music | none | `add_music.sh --music FILE --volume -20` |
| B-roll | none | `broll.py` + `render.mjs --broll` |
| Style profile | `~/.config/claude-shorts/profile.md` | `SHORTS_PROFILE` env var |
| Jump cuts | ask the user; pauses > 0.5 s cut to 0.2 s | `jumpcut.py --max-pause/--keep-pause/--no-fillers` |
| Automatic hesitation removal | English "um/uh/erm", Polish "yyy/eee"; none in other languages | `captions.py apply --keep-fillers` |
| Output frame rate | follows source (max 60) | `render.mjs --fps 30` |
| Work directory | `~/.cache/claude-shorts/` | `SHORTS_TMP` env var |
| Python venv | `~/.shorts-skill/` | `SHORTS_VENV` (also under `env` in Claude Code settings, see below) |
| Browser for rendering | Remotion's Chrome Headless Shell | `SHORTS_CHROME=/usr/bin/chromium` |

## Transcription devices

| Device | Backend | When |
|--------|---------|------|
| `mlx` | MLX Whisper on the Apple Silicon GPU | Default on Apple Silicon when setup installed `mlx-whisper`; the fastest Mac path. No VAD and no beam search; `--compute-type` and `--batch-size` do not apply |
| `cuda` | faster-whisper on an NVIDIA GPU | Default when CUDA works; `--batch-size 8` speeds it up, `--compute-type int8_float16` saves memory |
| `mps` | faster-whisper on CTranslate2's experimental Apple GPU backend | Opt-in only |
| `cpu` | faster-whisper, int8 | Fallback everywhere; `--cpu-threads` sets the threads |

With `--device auto`, a failed GPU run is retried on the CPU and the output `note`
says why. The output also reports `language` and `language_probability`; if the
probability is low or the language is wrong, re-run with `--language`. A change of
model, device, language or prompt makes a new transcript; the same settings reuse
the cached one.

## Caption and cut behaviour

- **Edits.** For one word, `replace` wins over `delete`, and both win over automatic
  hesitation removal. A replaced word is never cut out by jump cuts. An empty
  replacement removes the word.
- **Jump cuts** never cut into a word that stays. The originals stay in
  `WORK/clips/uncut/`; `--restore` puts them back. If a run stops part-way, run the
  same command again: it completes the interrupted change first.
- **Captions** need `captions.py apply` after jump cuts: the renderer refuses to
  render cut clips with captions that are not per segment. A caption page ends at a
  pause of 400 ms or more and stays on screen 120 ms after its last word (never into
  the next page). Each word is measured, so long words shrink to fit the safe area
  instead of running past it.
- **B-roll** anchors must lie inside the segment and on words that survive the jump
  cuts; `broll.py apply` reports any anchor that does not.
- **Boundaries.** `snap_boundaries.py --max-duration` is a hard limit. An approval
  with no speech keeps its approved times and has no word IDs. An approval that
  starts well before the first word or ends well after the last keeps that visual
  lead or tail. `notes` says when a limit could not be met, and `warnings` lists
  segments that share footage.

## Reframing

- **Talking-head.** The crop follows the visible face. It glides while the person
  moves. At a camera cut, or where the person is suddenly somewhere else (the
  picture switches layout, for example to a split screen), the crop jumps on the
  frame of the change: that keyframe in `reframe.json` carries `"cut": true`.
- **Podcast.** If both speakers fit one 9:16 crop, they are framed together. If not,
  `--podcast-layout auto` cuts to whoever is talking (`strategy: speaker-switch`,
  with `speaker_confidence` and `speaker_cuts`), else falls back to the stacked
  split-screen and says so in `note`. A switch needs visible mouth movement while
  the clip's audio is not silent; speakers must be on screen together for at least
  half the clip to count as a pair. With camera cuts, the two-shot, switch and split
  layouts stay only when both speakers keep their seats in every shot; otherwise each
  shot follows its visible face, and an explicit layout gets a `note`. Speaker
  detection is a visual heuristic: prefer `split` if the box is on the wrong person
  or the cutting feels restless.
- **Screen.** The crop follows the cursor. Without a detectable cursor the whole
  screen width is shown. For slides or a static screen use `--no-cursor-track
  --zoom 1`: a slide change can read as cursor movement, and `--no-cursor-track`
  alone gives a centred crop at 0.55 of the width. A tall (portrait) screen
  recording is shown whole, fitted to the frame, not cropped.
- **Mixed content.** `--content-type` applies to every clip in the run. Run the main
  type first, then `--content-type OTHER --only 3,5` to recompute those clips and
  merge them into `reframe.json`.

## Changing a finished run

Keep WORK and restart at the first step the change affects. Re-rendered shorts are
re-exported automatically (an export is replaced when its render is newer). After any
change, repeat validation, upload copy (if the words changed) and the review page.

| Change | Restart at | Then |
|--------|------------|------|
| Upload copy (title, description, hashtags, credit, variants) | Edit `OUT/short_NN.md` | Review page |
| Hook overlay text | Edit `hook_line1/2` in approved + snapped segments | 9 `--only N`, music `--only N`, 10 |
| Caption style | 9 with the new `--style` | music, 10 |
| Caption words or emphasis | 8b–8d (re-run jump cuts in 8c if deleted words changed) | 8e–8f if 8c ran, 9 `--only N`, music, 10 |
| Crop or layout | 8e (`--only N` for one clip) | 9 `--only N`, music, 10 |
| Start/end times, clip length | 6, then 7 | All of 8 (extraction rebuilds every clip), 9, music, 10 |
| Jump-cut settings | 8c | 8d–8f, 9, music, 10 |
| Music | Music step (`--only N`, `--remove`) | 10 |
| Platform | 10 | — |
| Different moments | 4 (re-analyze; keep candidate IDs) | 5 onward |

## Permission prompts

The skill's `allowed-tools` pre-approve its own scripts (written as
`bash ROOT/scripts/...` with ROOT unquoted) and edits under `~/.cache/claude-shorts/`,
`./shorts/` and `~/.config/claude-shorts/`, **only for the turn that starts the
skill**. Claude Code clears that grant at your next chat message. The skill asks its
questions with AskUserQuestion, which keeps the turn, so a run normally needs no
prompts. Prompts do appear after a chat reply (for example when you ask for a change
to a finished run), possibly after a long background step, and for anything outside
these rules: a different `SHORTS_TMP`, `XDG_CACHE_HOME` or output folder, `setup.sh`,
`rm`, or a command that is not the skill's own.

For a prompt-free run in every turn, add persistent allow rules to
`~/.claude/settings.json`. Bash rules match the command text, so write ROOT out as
the absolute path that the skill's commands show (the path in a permission prompt
for one of them; `${CLAUDE_SKILL_DIR}` works only in the skill's frontmatter). With
the skill at `/home/me/.claude/skills/shorts`:

```json
{
  "permissions": {
    "allow": [
      "Bash(bash /home/me/.claude/skills/shorts/scripts/fetch_source.sh *)",
      "Bash(bash /home/me/.claude/skills/shorts/scripts/preflight.sh *)",
      "Bash(bash /home/me/.claude/skills/shorts/scripts/detect_gpu.sh)",
      "Bash(bash /home/me/.claude/skills/shorts/scripts/py.sh *)",
      "Bash(bash /home/me/.claude/skills/shorts/scripts/extract_clips.sh *)",
      "Bash(bash /home/me/.claude/skills/shorts/scripts/add_music.sh *)",
      "Bash(bash /home/me/.claude/skills/shorts/scripts/export.sh *)",
      "Bash(bash /home/me/.claude/skills/shorts/scripts/validate.sh *)",
      "Bash(node /home/me/.claude/skills/shorts/remotion/render.mjs *)",
      "Bash(node /home/me/.claude/skills/shorts/remotion/compose.mjs *)",
      "Read(~/.cache/claude-shorts/**)",
      "Edit(~/.cache/claude-shorts/**)",
      "Read(~/.config/claude-shorts/**)",
      "Edit(~/.config/claude-shorts/**)",
      "Edit(./shorts/**)"
    ]
  }
}
```

Keep the rules this narrow. Never allow bare `Bash`: file names, titles and
transcripts are untrusted text. A compound command (`&&`, `;`, `|`) still asks,
because every part must match a rule. If you set a custom `SHORTS_TMP`, add its
`Read`/`Edit` rules too.

## Known limits of clip mode

Found in the first runs on real footage (2026-11-29). None stops a run.

- **Noisy audio: jump cuts find no pauses.** The silence threshold follows the mean
  level. With room tone or a fan it lands below the noise floor, so only filler
  words are removed. No option sets the threshold. When `pauses_cut` is 0 for every
  clip, tell the user.
- **Hook lines are not balanced.** A hook that wraps can leave one word on its last
  line and reach into the content. Keep each hook line to about four words and check
  the render sheet. A one-letter Polish word can end a hook or caption line.
- **The first caption can lead the speech by about 0.5 s** when a clip starts with
  silence.

## Troubleshooting

- **Transcription fell back to CPU** — the JSON `note` says why. On Apple Silicon,
  re-run `bash ROOT/setup.sh` to install `mlx-whisper`. On NVIDIA, the CUDA runtime
  libraries are usually missing from the venv: re-run setup, or
  `bash ROOT/scripts/py.sh cuda_libs.py` to see what is needed.
- **Wrong venv or missing packages** — preflight reports missing packages and PyAV
  19 or newer (incompatible; `requirements.txt` pins `av<19`) and tells you to re-run
  setup. The scripts use `SHORTS_VENV`, then `~/.shorts-skill`, then an older shared
  `~/.video-skill` (preflight warns about the last one). If setup built the venv
  at a custom `SHORTS_VENV`, also set `"SHORTS_VENV": "/path"` under `env` in
  `~/.claude/settings.json`: Claude Code's shell does not see your shell profile's
  variables otherwise.
- **URL download fails** — `fetch_source.sh` prints the last lines of yt-dlp's log
  (`downloads/.fetch.log` in the work root). Update yt-dlp first; YouTube changes
  often break older versions.
- **Out of GPU memory** — `--model small`, or `--compute-type int8_float16` (CUDA).
- **Render cannot start a browser** — set `SHORTS_CHROME` to an installed
  Chrome/Chromium, or run `./node_modules/.bin/remotion browser ensure` in
  `ROOT/remotion`.
- **Render fails after an update** — re-run `bash ROOT/setup.sh` (it runs
  `bun install --frozen-lockfile` in `ROOT/remotion`).
- **Jump cuts removed too much or sound choppy** — `jumpcut.py --restore`, then
  re-run with `--no-fillers` or a larger `--max-pause`, and repeat 8d–8e.
- **Export fails** — read the `.export.log` path it prints; try `--cpu`.
- **Disk full** — WORK holds clips and renders; delete old run directories under
  the work directory or point `SHORTS_TMP` at a bigger disk. Use a dedicated folder
  for `SHORTS_TMP`: `uninstall.sh --all` deletes only the work directories it marked
  there, never the folder itself.

## Style profile template

Saved at the `profile` path preflight prints (default
`~/.config/claude-shorts/profile.md`, or `SHORTS_PROFILE`). Keep it short and
human-editable:

```markdown
# claude-shorts profile
caption_style: bold
platform: all
jump_cuts: pauses and fillers
clip_length: 20-60
podcast_layout: auto
music: /home/me/Music/bed.mp3 (volume -20)
broll_dir: /home/me/Videos/broll
credit: yes
replay_leads: no

## Notes
- Hooks: plain statements, no questions, no emoji.
- Never clip the sponsor read.
- Spell the product "OmniRoute", one word.
```
