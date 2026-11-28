# User Guide

How to use the optional features and tune the results. You normally just talk to Claude (`/shorts my-video.mp4`) and answer its questions, which it asks in dialogs; the commands shown here are what it runs for you, and what you can ask it to change.

Paths: `ROOT` is the skill directory (`~/.claude/skills/shorts`), `WORK` is the per-video work directory that preflight prints.

## A typical run

1. `/shorts ~/Videos/talk.mp4` (or a URL, if `yt-dlp` is installed)
2. Claude transcribes, looks at the video, and shows a table of candidate clips. Each shows its exact first and last spoken line, so you know where it starts and ends without watching.
3. You pick clips and answer a few questions: caption style, platform, jump cuts, and (if you use them) music, b-roll and source credit.
4. Claude cuts, captions, reframes, renders, checks frames of the result, and exports to `./shorts/<video-name>/`, with upload copy and a review page.

Long steps (a download, the transcription of a long video, a batch of renders) run in the background or with a long timeout; Claude says what is running and reports when each part is done.

Things you can say at any point: "start c02 three seconds earlier", "re-analyze, I want more technical moments", "shorter clips, 15 to 35 seconds", "use the clean style instead", "make clip 3 a split-screen", "undo the jump cuts on clip 1".

## Clip length

The length applies to the finished short, after jump cuts.

| Setting | Use it for |
|---------|------------|
| `20-60` (default) | Most talks, interviews and tutorials |
| `15-35` | One idea per clip: a claim and its payoff, no setup |
| `60-180` | Stories or explanations that need the room (all three platforms accept 3 minutes) |

Ask for it in the conversation, or set `clip_length` in your profile. After captions and jump cuts Claude checks every clip's final length against it.

## Candidates

Claude scores every moment it finds and keeps the list in `WORK/candidates.json`: stable IDs (`c01`, `c02`…), the five scores, the exact opening and closing lines with transcript sentence and word IDs, and the reason. Clips that cover the same stretch of video or land the same point are dropped as duplicates before you see the table. Say "show me the duplicates too" to see them.

## Replay leads (YouTube)

For a YouTube URL you can ask for "replay leads". Claude then reads YouTube's "most replayed" graph (metadata only, no extra download) and notes which transcript lines were replayed most. These are hints about where to look; every clip is still scored on what is said. Videos without the graph (new, few views, or not on YouTube) work exactly as before. Set `replay_leads: yes` in your profile to always use them.

## Jump cuts

Removes long pauses and filler words from the video itself.

- **What gets cut:** pauses longer than 0.5 s (shortened to 0.2 s), hesitation sounds (English "um/uh", Polish "yyy/eee"), and any filler or false start Claude marks during caption review.
- **What never gets cut:** audio belonging to a word that stays, including a word Claude corrected.
- **When to say no:** screen recordings and demos (silent stretches usually show something happening) and videos with background music already in them (each cut is audible in the music).

| You want | Ask for / flag |
|----------|----------------|
| Only tighten pauses, keep every word | "pauses only" → `--no-fillers` |
| A more relaxed feel | `--max-pause 0.8 --keep-pause 0.35` |
| Punchier | `--max-pause 0.35 --keep-pause 0.12` |
| See what would be removed first | `--dry-run` |
| Undo | `--restore` |

```bash
bash ROOT/scripts/py.sh jumpcut.py --segments WORK/snapped_segments.json \
    --transcript WORK/transcript.json --clips-dir WORK/clips --edits WORK/caption_edits.json
```

At each jump cut the picture alternates a slight zoom ("punch-in"), so the cut looks like a camera change. Turn it off with `render.mjs --no-punch-in`, or change the amount with `--punch-zoom 1.12`.

## Two-person videos

When both people fit in one vertical crop, they are framed together. When they are too far apart, there are three layouts:

| Layout | What you get | Flag |
|--------|--------------|------|
| **switch** | One full-height crop that cuts to whoever is talking | `--podcast-layout switch` |
| **split** | Both people stacked, one per half, captions across the middle | `--podcast-layout split` |
| **single** | Stays on the main speaker | `--podcast-layout single` |

The default (`auto`) uses **switch** when it can tell who is speaking and **split** otherwise. Speaker detection watches mouth movement while there is sound, so it struggles when a face is small, turned away, covered by a microphone, or when both people talk over each other. If the cutting looks wrong or restless, ask for split-screen.

When the video itself cuts between cameras, these layouts stay only if both people keep their seats in every shot. Otherwise each shot follows the face it shows, and Claude tells you the layout you asked for was not possible.

## B-roll

Cutaway clips or images shown full-frame while the speaker keeps talking.

1. Put your footage and images in a folder (mp4, mov, webm, mkv, jpg, png, webp). Descriptive file names help.
2. Tell Claude the folder when it asks about b-roll.
3. Claude looks at thumbnails of every file, then places cutaways on the words they illustrate.

Good b-roll shows exactly what is being said: the product when it is named, the chart when the number is quoted. Claude is told to skip b-roll rather than use a loose match, to keep you on screen for the hook and the payoff, and to cover at most about a third of a short. Cutaways run 1.2–8 s each.

To adjust: "no b-roll on clip 2", "use the dashboard clip when I mention the report", "start that cutaway later". The plan lives in `WORK/broll_plan.json` if you want to edit it by hand.

Only use footage you have the right to publish. There is no built-in stock-footage search.

## Music

A background track under the speech.

```bash
bash ROOT/scripts/add_music.sh --input-dir WORK/render --music '/home/me/Music/bed.mp3' --volume -20
```

- The track loops if it is too short and fades out over the last 1.5 s.
- It is turned down automatically whenever someone speaks ("ducking").
- `--volume` is in dB: `-20` is a quiet bed, `-14` is prominent.
- `--start 30` begins 30 s into the track; `--only 2,5` applies it to some shorts; `--remove` takes it off.

Only use music you have the rights to. Platforms mute or block videos with unlicensed tracks; their own in-app music libraries are the safe alternative, added at upload time.

## Captions

Three styles: **bold** (all caps, yellow highlight on the spoken word), **bounce** (big, colourful, one or two words at a time), **clean** (sentence case, subtle). In every style a pause clears the caption, and a long word is set smaller rather than running off the screen.

During caption review Claude fixes mis-heard names and jargon, removes fillers, and marks a few key words per sentence for an accent colour. You can steer this: "spell it OmniRoute", "less emphasis", "don't remove 'like', it's how I talk". Give names and jargon up front ("the guest is Priya Raman, the product is OmniRoute") and they will be transcribed correctly in the first place.

## Upload copy and review page

Each short gets `short_NN.md` next to its exports: a title, a short description and 3–5 hashtags, written in the clip's language (Polish clips get Polish copy) from what is actually said in the final cut. If you want credit for the original video, Claude adds a `Source: "<title>" by <channel>, <url>` line. When you export for several platforms and they need different wording, the same file gets extra sections such as `## TikTok caption`. The format is in [references/upload-copy.md](../references/upload-copy.md).

`review.html` in the same folder shows every short in one page: players for each platform version, where the clip came from in the source, its score and hook, the validation results (including loudness), Claude's notes from its visual check, and the upload copy with a copy button per field. It uses relative paths, so you can move or share the folder. Open it in any browser. If someone else posts the shorts, ask for "a posting CSV" as well: `posting.csv` has one row per video with its title, description and hashtags.

## Changing a finished run

Keep the work directory and ask for the change; Claude restarts at the first step the change affects, and the transcript is always reused. For example:

| You say | What runs again |
|---------|-----------------|
| "Shorter title on clip 2" | Only `short_02.md` and the review page |
| "Different hook on clip 2" | Render and export of clip 2 |
| "Clean style instead" | Render and export |
| "Start clip 2 three seconds earlier" | Boundary snapping, clips, captions, jump cuts, framing, render and export |

The full table is in [references/options-and-troubleshooting.md](../references/options-and-troubleshooting.md#changing-a-finished-run).

A change you ask for in chat after the run can show permission prompts: the skill's pre-approval ends at your next chat message. To avoid them, add the allow rules under "Permission prompts" in the same file to `~/.claude/settings.json`.

## Style profile

Your usual choices are saved in `~/.config/claude-shorts/profile.md` and read at the start of every run, so Claude asks fewer questions. It is a plain text file you can edit:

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

Claude offers to create or update it at the end of a run. Say "ignore my profile this time" to start fresh.

## Speed and quality

| Situation | What to do |
|-----------|------------|
| Apple Silicon Mac | Nothing to do: transcription runs on the GPU with MLX |
| Intel Mac or no NVIDIA GPU, long video | `--model small` for transcription (faster, less accurate) |
| Wrong language detected | Name it: `--language pl` |
| Best possible transcript | `--model large-v3` |
| 60 fps source, slow renders | `render.mjs --fps 30` halves render time |
| Re-render one clip | `render.mjs --only 3` |
| Second pass on the same video | Instant: the transcript is cached in the work directory |

## Where things are

| What | Where |
|------|-------|
| Finished shorts, upload copy (`short_NN.md`), `review.html` | `./shorts/<video-name>/` |
| Videos downloaded from a URL | `~/.cache/claude-shorts/downloads/yt-<id>.mp4` |
| Work files, transcript cache | `~/.cache/claude-shorts/<video>-<hash>/` (`SHORTS_TMP`) |
| Style profile | `~/.config/claude-shorts/profile.md` (`SHORTS_PROFILE`) |
| Python environment | `~/.shorts-skill/` (`SHORTS_VENV`) |

## Reels from a brief (compose mode)

With no source video, give Claude a brief instead: "three 30-second reels for our pricing page, copy in ./site/pricing.md". It finds the facts in your copy (it never invents claims, numbers or quotes), agrees the reels with you, writes a storyboard per reel, and renders animated titles, numbers, lists, website screenshots and pictures in your brand's colours and fonts. The result goes through the same export, validation and review page. The format and the brand theme file are described in [references/compose.md](../references/compose.md); [examples/compose/](../examples/compose/) has a complete example.

More flags and fixes for common failures: [references/options-and-troubleshooting.md](../references/options-and-troubleshooting.md).
