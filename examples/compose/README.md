# Compose-mode example

A neutral, made-up brand ("Northlight") that uses every scene type, every transition
and long Polish words with diacritics. The format is documented in
`references/compose.md`. Fonts come from `remotion/public/fonts/`; the screenshot is
generated from `site/index.html` into `shots/` (not committed).

From the repository root, with `WORK` a scratch folder:

```bash
node remotion/compose.mjs shoot --url "file://$PWD/examples/compose/site/index.html" \
    --out examples/compose/shots/site-full.png --full-page
bash scripts/py.sh compose_storyboard.py prepare examples/compose/storyboard.json --work WORK
node remotion/compose.mjs render --work WORK
bash scripts/py.sh compose_storyboard.py sheet --work WORK        # WORK/qa/compose_short_01.jpg
bash scripts/export.sh --input-dir WORK/render --output-dir WORK/out
bash scripts/validate.sh --output-dir WORK/out --allow-silent
```
