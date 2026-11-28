# B-roll and Music

Optional steps of the pipeline. `ROOT` is the skill directory, `WORK` the per-video
work directory from preflight. Put user-supplied paths in single quotes.

## B-roll (Step 8f, only if the user gave a folder)

Catalogue the folder:

```bash
bash ROOT/scripts/py.sh broll.py catalog --dir 'BROLL_DIR' --output-dir WORK/qa
```

Read the `broll_catalog_NN.jpg` sheets and the file list it prints, so you know what
each file actually shows. Then, using `WORK/caption_words.txt`, write
`WORK/broll_plan.json`: cutaways anchored to the words they illustrate.

```json
{
  "1": [
    {"file": "dashboard.mp4", "from_word": 421, "to_word": 428, "source_start": 3},
    {"file": "office.jpg", "from_word": 440, "to_word": 446}
  ]
}
```

- Use a cutaway only where the picture genuinely shows what is being said (the
  product when it is named, the chart when the number is quoted). No match, no b-roll:
  a loosely related clip is worse than staying on the speaker.
- Keep the speaker on screen for the hook (the first ~3 s) and the payoff line.
- 2–5 s each, and at most about a third of a short in total.
- `source_start` picks the moment inside a video file; choose one you saw on the sheet
  or leave it at 0.

```bash
bash ROOT/scripts/py.sh broll.py apply --plan WORK/broll_plan.json --dir 'BROLL_DIR' \
    --segments WORK/snapped_segments.json --transcript WORK/transcript.json \
    --output WORK/broll.json
```

It reports the exact timings, coverage per short and any problems (missing file,
overlap). Pass `--broll WORK/broll.json` to the renderer in Step 9.

## Music (Step 9, only if the user gave a track)

Run it after the renders pass your visual check:

```bash
bash ROOT/scripts/add_music.sh --input-dir WORK/render --music 'TRACK' [--volume -20]
```

The music is looped to length, faded out at the end and ducked under speech.
`--volume` is in dB (−20 is a quiet bed, −14 is prominent), `--start 30` begins 30 s
into the track, `--only 2,5` limits it to some shorts, `--remove` takes it off again.
`bash ROOT/scripts/py.sh music_check.py 'TRACK'` shows the track's loudness once a
second and suggests a `--start` that skips a quiet intro.
It can be re-run with other settings; after a re-render, run it again for those
shorts (`--only`). Only use music the user has the rights to; the platforms mute or
block videos with unlicensed tracks.
