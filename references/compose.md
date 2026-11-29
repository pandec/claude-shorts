# Compose mode: reels from a brief

Compose mode makes vertical reels (1080x1920) with no source video: animated text,
numbers, lists, website screenshots and pictures in a brand's look, rendered with
Remotion. You write one storyboard (JSON) per reel; the scripts check it, render it
and hand it to the same export, validation and review steps as the clip pipeline.

Version 1 has no voice. A reel is silent or has a music bed.

`ROOT` is the skill directory. The SKILL.md rules for commands and questions apply
here too: single-quote user-supplied paths, one script per Bash call, and every
question through AskUserQuestion, so the run keeps its pre-approval.

## Rules

1. **Never invent facts.** Take every claim, number, name, price, licence, partner,
   address and phone number from the brand's own source copy (its website copy deck,
   documents the user names). If the copy does not say it, the reel does not say it.
   You may shorten and reorder the source wording; you may not add to it. When a
   brief asks for something the sources do not support, tell the user and leave it out.
2. **Quotes are real or absent.** A `quote` scene needs a real, attributed statement
   the person agreed to publish. Never write a testimonial.
3. **Write in the brand's language** with full diacritics (Polish: ą ć ę ł ń ó ś ź ż).
   Keep the brand's terms as its copy writes them.
4. **Rights.** Use only the brand's own logo, fonts, photos and screenshots, and music
   the user owns or licensed.
5. **Look before you ship** (Step 6). The validator checks structure, not taste.

## Paths

- **WORK**: `~/.cache/claude-shorts/compose/<project>/` (write `~` out in full).
  Storyboards go in `WORK/storyboards/`, screenshots in `WORK/shots/`.
- **OUT**: `./shorts/<project>/` unless the user names a folder.
- **Theme**: a JSON file kept with the brand (for example `<brand repo>/reels/theme.json`),
  not in the skill. If the brand has none, write one from its site's stylesheet and
  assets (colours, font files, logo) and tell the user where it is.

## Steps

### 1. Brief and sources

Read the brief. Find the brand's source copy and list the facts the reels may use.
Then propose the number of reels, their length (15–45 s is typical) and each reel's
single message, and confirm them with AskUserQuestion in one call, together with
the music question (a track the user owns or licensed, or none).

### 2. Screenshots (only for screenshot scenes)

```bash
node ROOT/remotion/compose.mjs shoot --url 'file:///abs/path/site/index.html' \
    --out WORK/shots/home-full.png --full-page
```

Phone width by default (`--width 390 --height 844 --scale 3`). `--full-page` captures
the whole page for a scroll; without it, one screen, scrolled to the URL's `#anchor`
if it has one (the output gives the anchor's position as `anchor_top_css`, also for a
full page). For a desktop view in the browser frame use `--width 1280 --height 800 --scale 1.5`. Pages run with reduced
motion so intro animations do not block the content (`--motion` turns that off);
`--wait 2000` gives slow pages more time. A local site can also be served first
(`python3 -m http.server`, which asks for permission) and shot over
`http://127.0.0.1:PORT/`. Read the PNG to check it before using it. On Linux the
browser for `shoot` runs without Chrome's sandbox, as Remotion's renderer does (an
unprivileged Chrome cannot start one there), so shoot only pages you trust.

To show a page in another state, such as a calculator with its result, add steps.
They run in the order given, after the page has loaded and before the capture:

```bash
node ROOT/remotion/compose.mjs shoot --url 'file:///abs/path/site/kalkulator.html#wynik' \
    --out WORK/shots/kalkulator-wynik.png --fill '#oprocentowanie=7,5' --wait-for '#wynik-h'
```

`--click SELECTOR` clicks an element, `--fill 'SELECTOR=VALUE'` types a value into a
form field (the value follows the last `=`), and `--wait-for` takes a selector (waits
up to 10 s for it to appear) or a number of milliseconds. A step whose selector
matches nothing stops the capture with an error. A result the page computes is a
claim too (Rule 1): use inputs from the brand's own example, or none.

The first `shoot` or `render` without `SHORTS_CHROME` downloads Chrome Headless Shell
(about 150 MB) once and prints a `"downloading"` notice first; `setup.sh` normally
does this ahead of time.

### 3. Storyboards

Write `WORK/storyboards/short_NN.json` per reel (format below). Give each reel its own
`id`: the render is `short_NN.mp4`, and the upload copy `short_NN.md`.

A good reel: the hook in the first scene (a title or a number), one idea per scene,
the fewest words that carry it, and an outro with one call to action. Mark the 1–2
words per scene that carry the point with `*...*`; they render in the accent colour.

### 4. Check and stage

```bash
bash ROOT/scripts/py.sh compose_storyboard.py prepare WORK/storyboards/short_01.json [...] --work WORK
```

It validates each storyboard and its theme (every problem, one per line), copies the
fonts, logo and images into `WORK/compose/assets/`, and writes the render props to
`WORK/compose/short_NN.json`. Fix every error. Take `warnings` seriously: a reading-
time warning means a scene has more words than viewers can read in its duration
(about 3 words a second); lengthen the scene or cut words. A number in digit groups
("600 100 200") counts as one word, and the outro's `cta` and `detail` (contact lines)
and a screenshot's `url` are not counted. `--dry-run` checks only.

### 5. Render

```bash
node ROOT/remotion/compose.mjs render --work WORK [--only 1,3]
```

Writes `WORK/render/short_NN.mp4` with a silent AAC track. It is fast: a 30 s reel
renders in well under a minute on a laptop.

### 6. Look

```bash
bash ROOT/scripts/py.sh compose_storyboard.py sheet --work WORK --transitions
```

Read each `WORK/qa/compose_short_NN.jpg`: one frame per scene, late in the scene, and
with `--transitions` the middle of each transition before it, where both scenes share
the frame.
Check that no text is cut off or overlaps, accents fall on the right words, long
words did not shrink a headline to a small size (shorten it or add `\n`), the
screenshot shows the part of the page you meant, and pictures are not cropped
badly (`focus`). For motion, take frames with ffmpeg (it asks for permission) at the scene
boundaries the `prepare` output lists. Fix the storyboard and repeat Steps 4–6 (`--only N`). Write
one line per reel to `WORK/qa/notes.json`.

### 7. Music (optional)

```bash
bash ROOT/scripts/add_music.sh --input-dir WORK/render --music 'TRACK' --volume 0
```

There is no speech to duck under, so keep the track at its own level; export
normalises the loudness.

Check a bed before you use it, especially a generated one: ACE-Step and similar
models often start near-silent for 10–20 s and then jump in loudness.

```bash
bash ROOT/scripts/py.sh music_check.py 'TRACK'
```

It prints the short-term loudness once a second (`short_term_lufs`, EBU R128, 3 s
window), the loudness range (`lra_lu`) and `quiet_intro_sec`. Pass `--start` with the
suggested value to skip a quiet intro. A loudness range above about 8 LU, or a step
of 10 LU or more between seconds, will not sound even under a 20–30 s reel; pick
another bed or another start. Without the helper, the same values come from
`ffmpeg -i TRACK -af ebur128 -f null -` (the `S:` column, ten lines a second).
`add_music.sh` records the track and settings per short in
`WORK/render/nomusic/music.json`; the review page shows them.

### 8. Export, validate, review

```bash
bash ROOT/scripts/export.sh --input-dir WORK/render --platform PLATFORM --output-dir OUT
bash ROOT/scripts/validate.sh --output-dir OUT --report WORK/validation.json [--allow-silent]
```

Pass `--allow-silent` only for reels without music: their silent track is then a
warning, not a failure. Platforms handle a silent AAC track; a file with no audio
stream at all is what they reject or misreport.

Write `OUT/short_NN.md` per `ROOT/references/upload-copy.md` (same no-invention rule),
then `bash ROOT/scripts/py.sh review_page.py --work WORK --out OUT`. For composed
reels it shows each reel's name, storyboard path, hook, scene list and music track.

## Theme format (version 1)

Relative paths resolve against the theme file's folder.

```json
{
  "version": 1,
  "name": "Brand",
  "colors": {
    "background": "#110f1b", "surface": "#262242", "text": "#f3f0fb",
    "muted": "#b9b2d3", "accent": "#efb400", "accent_text": "#110f1b"
  },
  "fonts": {
    "heading": {
      "files": [
        {"path": "fonts/brand-latin-ext.woff2", "weight": "100 900", "stretch": "62% 125%",
         "unicode_range": "U+0100-02BA, U+1E00-1EFF"},
        {"path": "fonts/brand-latin.woff2", "weight": "100 900", "stretch": "62% 125%",
         "unicode_range": "U+0000-00FF, U+2000-206F"}
      ],
      "weight": 800, "stretch": "62%", "letter_spacing": -0.005, "line_height": 1.0,
      "uppercase": false
    },
    "body": {"files": ["fonts/brand-latin.woff2"], "weight": 500}
  },
  "logo": "assets/logo.png",
  "background": "glow",
  "radius": 8
}
```

- `colors`: `background`, `text` and `accent` are required; `surface` (frames, glow)
  defaults to the background, `muted` (secondary text) to the text, `accent_text`
  (text on accent, the CTA button) to the background. Hex only.
- `fonts.heading` is required; `body` defaults to the heading files at weight 400.
  `files` lists `.ttf/.otf/.woff/.woff2` files, as paths or objects carrying the
  `@font-face` descriptors (`weight`, `stretch`, `style`, `unicode_range`). Copy
  these from the brand's CSS: a site that splits a font by `unicode-range` needs both
  files, or Polish letters fall back to another font. `weight`, `stretch`,
  `letter_spacing` (em), `line_height` and `uppercase` say how the role is used.
- `logo`: `.png/.jpg/.webp/.svg`, shown on the outro. Use a version made for a dark
  or light background to match `background`.
- `logo_reveal` (optional): `{"type": "write", "strokes": "logo-strokes.json",
  "duration": 1.6}` writes the logo on as if with a pen, stroke by stroke, instead
  of fading it in. `duration` is the whole write-on in seconds (0.5–4, default 1.6);
  it starts when the outro's transition ends, and the outro's line, button and
  contact line enter near its end. Without `logo_reveal` the logo fades in.
- `background`: `glow` (two slow, soft light spots), `grid` (glow plus a faint grid)
  or `plain`. `radius`: corner radius of frames and cards, px.

### Logo strokes file (version 1)

The pen path for `logo_reveal`, in the logo's own pixels. Each stroke uncovers the
logo along its centreline: a disc of the point's radius slides from point to point.
Strokes run in order, in the direction of their points, with an eased speed;
pen time is proportional to stroke length, and each stroke starts when the one
before is 90 % done. `wipes` (optional) are boxes uncovered left to right after the
strokes, in the last 20 % of the duration, for text that is not handwriting. The
last frame shows the whole logo.

```json
{
  "version": 1,
  "size": [1200, 763],
  "strokes": [
    {"name": "R stem", "points": [[606, 133, 6.6], [604, 120, 6.6], [598, 108, 7.0]]}
  ],
  "wipes": [[0, 695, 1200, 68]],
  "notes": "free text"
}
```

- `size`: the logo's width and height in px; checked against a PNG logo.
- `points`: 2 or more `[x, y, radius]`. Make the radius cover the letter's width
  at that point plus 2–3 px, no more, or the disc uncovers a neighbouring stroke
  early.
- To author: skeletonise the logo's alpha (scikit-image `skeletonize`, radius from
  `scipy.ndimage.distance_transform_edt`), split the skeleton at its junctions,
  then join and orient the branches in writing order by hand; smooth them and
  resample to about one point per 7 px. Check every pixel of the logo lies inside
  a disc, and look at frames across the write-on.

## Storyboard format (version 1)

Relative paths resolve against the storyboard file's folder.

```json
{
  "version": 1,
  "id": 1,
  "name": "What this reel is for",
  "theme": "/abs/path/brand/reels/theme.json",
  "fps": 30,
  "lang": "pl",
  "progress_bar": true,
  "transition": {"type": "slide", "duration": 0.45},
  "valign": "center",
  "scenes": [
    {"type": "title", "duration": 4.5, "kicker": "Marka", "title": "Kredyt *bez zabezpieczenia*"},
    {"type": "outro", "duration": 4, "title": "Porozmawiajmy", "cta": "Zadzwoń", "detail": "example.pl"}
  ]
}
```

Top level: `version` (1), `id` (1–99), `theme` (path) and `scenes` are required.
`fps` 24/25/30/50/60 (default 30), `lang` (default `pl`; number format and upper
case), `progress_bar` (default true, accent colour), `transition` (default for every
scene after the first: `slide` 0.5 s), `valign` (default for every text scene:
`center`, see Layout), `name` and `notes` (free text). The total must be 3–180 s.

Every scene has `type` and `duration` (seconds, 0.5–30) and may override
`transition` with a name or `{"type", "duration"}`: `none`, `fade` (dips through the
background), `slide` (pushes the previous scene left), `wipe` (accent bar sweeps up).
A transition plays at the start of its scene, over the end of the previous one. The
incoming scene is opaque, so `slide` and `wipe` never show two scenes' text on top
of each other.

The text scenes (`title`, `kinetic`, `stat`, `bullets`, `quote`, `outro`) also take
`valign`: `top`, `center` or `bottom` (default: the storyboard's `valign`).

Text fields marked † accept `*accent*` markup and `\n` for a forced line break.
Punctuation right after markup stays attached (`*Twoja rata*?` renders "Twoja rata?"
with a white "?"). A non-breaking space (U+00A0, written `\u00a0` in JSON) keeps two
words on one line. With `lang` `pl`, a one-letter word ("a", "i", "o", "u", "w", "z")
is bound to the next word automatically, so it never ends a line; no `\n` is needed
for that.

| type | fields (required in bold) | what it shows |
|------|---------------------------|---------------|
| `title` | **`title`**†, `kicker`† (small, uppercase, accent), `subtitle`† | Hook or chapter title; words rise in one by one |
| `kinetic` | **`text`**† | Large text revealed word by word over the first two thirds |
| `stat` | **`value`** (number), `count_from` (0), `decimals` (auto), `prefix`, `suffix` (kept as written: `" zł"`), `label`†, `caption`† | Number counting up, in the locale's format. The `suffix` appears when the count lands, so a noun in the form for the final number ("15 lat") never stands next to another number ("1 lat"); with `count_from` equal to `value` it shows from the start |
| `bullets` | **`items`**† (1–6), `title`† | List revealed item by item |
| `screenshot` | **`image`**, `frame` (`phone`\|`browser`), `url` (browser bar), `caption`†, `scroll` ([0, 0]: fractions of the scrollable height, start to end), `zoom` ([1, 1]) | A capture in a device frame, scrolling and zooming. In the phone frame the page starts below the status band with the dynamic island; the visible window is 588 × 1155 px, about 766 CSS px of a 390 px wide capture |
| `image` | **`image`**, `caption`†, `fit` (`cover`\|`contain`), `focus` ([0.5, 0.5]), `zoom` ([1, 1.12]) | Full-bleed picture with a slow push-in, or a card |
| `quote` | **`text`**†, **`author`**, `source` | A real, attributed statement (Rule 2) |
| `outro` | **`cta`**, `title`†, `detail`, `logo` (true) | Logo (written on with the theme's `logo_reveal`), line, call-to-action button, contact line |

Unknown fields are errors, so a typo cannot pass silently.

**Voice-over (planned, version 2).** A top-level `voiceover` (an audio file plus
word timestamps for captions, as in `captions.json`) is reserved; version 1 rejects
it. Scene timing will then follow the words.

## Layout

All text stays inside the platform safe zone the captions use
(`remotion/src/styles/layout.ts`): below the top 220 px, above the bottom 440 px,
clear of the button column on the right. Backgrounds, pictures and the phone frame
may run past it.

`valign` places a text scene's block in that zone. `center` (the default) centres it
on the frame, not on the safe zone, whose bottom margin is twice its top one, and
moves a tall block up only as far as the bottom margin needs. `top` starts it at the
top margin; `bottom` ends it at the bottom margin.

Each text block gets the largest size, up to a per-scene maximum, at which every
word fits the width whole and the block fits its line limit: long words such as
"Najkorzystniejszego" shrink the size, never break. Words bound by a non-breaking
space count as one long word. Headings and kinetic text balance their line lengths,
each paragraph between forced breaks on its own. Words are measured with the theme's real fonts after they load.

## Troubleshooting

- *Text much smaller than expected*: one long word sets the size. Shorten the text,
  or move the word to its own line with `\n`.
- *Wrong glyphs for Polish letters*: the theme lists only the basic-Latin font file;
  add the latin-ext file with its `unicode_range`.
- *`delayRender` timeout naming theme fonts*: a font file is corrupt or not a font.
- *Screenshot shows an intro animation or blank page*: raise `--wait`, or try
  `--motion` if the page only reveals content through animation.
- *`shoot` says it needs Node.js 22*: it uses Node's built-in WebSocket.
