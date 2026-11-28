# Options and Troubleshooting

`ROOT` is the skill directory, `WORK` the per-video work directory from preflight.

## Options at a Glance

| Setting | Default | How to change |
|---------|---------|---------------|
| Whisper model | `large-v3-turbo` | `transcribe.py --model large-v3` / `small` |
| Clip length (final, after jump cuts) | 20–60 s | `clip_length: 15-35` (one-idea clips) or `60-180` in the profile or on request; `snap_boundaries.py --max-duration` |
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
| Output frame rate | follows source (max 60) | `render.mjs --fps 30` |
| Work directory | `~/.cache/claude-shorts/` | `SHORTS_TMP` env var |
| Browser for rendering | Remotion's Chrome Headless Shell | `SHORTS_CHROME=/usr/bin/chromium` |

## Troubleshooting

- **Transcription fell back to CPU** — the JSON `note` says why and names the exact
  packages to install. Usually the CUDA runtime libraries are missing from the venv:
  re-run `bash ROOT/setup.sh`, or `bash ROOT/scripts/py.sh cuda_libs.py` to see what
  is needed.
- **Permission prompts during a run** — the skill pre-approves only its own scripts
  (written as `bash ROOT/scripts/...` with ROOT unquoted) and edits under
  `~/.cache/claude-shorts/`, `./shorts/` and `~/.config/claude-shorts/`. A different
  `SHORTS_TMP`, `XDG_CACHE_HOME` or output folder, or any other command, asks first.
  That is intended.
- **URL download fails** — `fetch_source.sh` prints the last lines of yt-dlp's log
  (`downloads/.fetch.log` in the work root). Update yt-dlp first; YouTube changes
  often break older versions.
- **Out of GPU memory** — `--model small`, or `--compute-type int8_float16`.
- **Render cannot start a browser** — set `SHORTS_CHROME` to an installed
  Chrome/Chromium, or run `npx remotion browser ensure` in `ROOT/remotion`.
- **Render fails after an update** — `(cd ROOT/remotion && npm ci)`.
- **Jump cuts removed too much or sound choppy** — `jumpcut.py --restore`, then
  re-run with `--no-fillers` or a larger `--max-pause`, and repeat 8d–8e.
- **Export fails** — read the `.export.log` path it prints; try `--cpu`.
- **Disk full** — WORK holds clips and renders; delete old run directories under
  the work directory or point `SHORTS_TMP` at a bigger disk.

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
