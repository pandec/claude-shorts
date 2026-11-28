#!/usr/bin/env python3
"""Write OUT/review.html: one page to watch and check every finished short.

Per short: a player for each platform export, the source range, score, hook,
the opener/payoff evidence, validation results, Claude's QA notes, and the
upload copy from OUT/short_NN.md with a copy button per section.

The page is self-contained (no network), refers to the videos by relative
name so OUT can be moved or shared as a folder, and escapes all metadata.
Only files named short_NN[_platform].mp4 directly inside OUT are linked.

Inputs (all optional except the exports):
  WORK/snapped_segments.json  ranges, hooks, scores  (else approved_segments.json)
  WORK/candidates.json        reason, opener, payoff (joined on candidate_id)
  WORK/source.json            source title / channel / URL for the header
  WORK/validation.json        validate.sh --report output
  WORK/qa/notes.json          {"<segment id>": "what Claude checked or saw"}
  WORK/compose/short_NN.json  compose mode: reel name, storyboard, hook and scene list
  WORK/render/nomusic/music.json   add_music.sh: the music track of each short

With --csv it also writes OUT/posting.csv for handing a batch to someone else:
one row per export with the file, platform and every upload-copy section as a
column. Cells that a spreadsheet would read as a formula are prefixed with '.

Usage:
    python3 review_page.py --work WORK --out OUT [--csv]
"""
import argparse
import csv
import html
import json
import os
import re
import sys
from urllib.parse import quote, urlparse

EXPORT = re.compile(r"^short_(\d+)(?:_([a-z]+))?\.mp4$")
SIDECAR = re.compile(r"^short_(\d+)\.md$")
PLATFORMS = {"yt": "YouTube", "tt": "TikTok", "ig": "Instagram", None: "Render"}
ORDER = list(PLATFORMS)

CSS = """
body{font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;margin:0;background:#f4f4f2;color:#1b1b1b}
header{padding:20px 28px;background:#1b1b1b;color:#fff}header h1{margin:0 0 4px;font-size:20px}
header a{color:#9cd3ff}main{padding:20px 28px;display:grid;gap:20px}
article{background:#fff;border-radius:10px;padding:18px 20px;box-shadow:0 1px 3px #0002}
article h2{margin:0 0 10px;font-size:18px}.row{display:flex;gap:20px;flex-wrap:wrap}
.players{display:flex;gap:12px;flex-wrap:wrap}.players figure{margin:0}
video{width:220px;aspect-ratio:9/16;background:#000;border-radius:6px}
figcaption{font-size:12px;color:#555;text-align:center}.meta{flex:1;min-width:280px}
dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 12px;margin:0 0 12px}dt{color:#666}dd{margin:0;white-space:pre-line}
.bad{color:#b00020}.warn{color:#9a5b00}.ok{color:#0a7a2f}
section.copy{border-top:1px solid #eee;padding-top:8px;margin-top:8px}
section.copy h3{display:flex;justify-content:space-between;align-items:center;font-size:13px;margin:0 0 4px;color:#444}
pre{white-space:pre-wrap;margin:0;font-family:inherit;font-size:14px;background:#f7f7f7;padding:8px;border-radius:6px}
button{font:12px inherit;padding:3px 10px;border:1px solid #bbb;border-radius:5px;background:#fff;cursor:pointer}
label.done{font-size:13px;color:#444}
"""

SCRIPT = """
document.addEventListener('click', function (e) {
  var b = e.target.closest('button[data-copy]'); if (!b) return;
  var text = document.getElementById(b.dataset.copy).textContent;
  function done(ok) { b.textContent = ok ? 'Copied' : 'Select and copy'; setTimeout(function () { b.textContent = 'Copy'; }, 1500); }
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(fallback(text)); });
  } else { done(fallback(text)); }
  function fallback(t) {
    var a = document.createElement('textarea'); a.value = t; document.body.appendChild(a); a.select();
    var ok = false; try { ok = document.execCommand('copy'); } catch (x) {} a.remove(); return ok;
  }
});
// Advisory review checklist: keyed to the export's modification time, so a
// re-render clears the tick. Works without storage too, just not persisted.
document.querySelectorAll('input[data-key]').forEach(function (box) {
  try { box.checked = localStorage.getItem(box.dataset.key) === '1'; } catch (x) {}
  box.addEventListener('change', function () {
    try { localStorage.setItem(box.dataset.key, box.checked ? '1' : '0'); } catch (x) {}
  });
});
"""


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def mmss(seconds):
    if not isinstance(seconds, (int, float)):
        return "?"
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60:02d}:{rest % 60:02d}"


def sidecar_sections(path):
    """'## Heading' sections of an upload-copy sidecar: [(heading, text)]."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    sections, heading, body = [], None, []
    for line in lines:
        if line.startswith("## "):
            if heading is not None:
                sections.append((heading, "\n".join(body).strip()))
            heading, body = line[3:].strip(), []
        elif heading is not None:
            body.append(line)
    if heading is not None:
        sections.append((heading, "\n".join(body).strip()))
    return [(h, t) for h, t in sections if t]


def safe_link(url):
    try:
        parsed = urlparse(str(url))
    except ValueError:
        return None
    return str(url) if parsed.scheme in ("http", "https") and parsed.netloc else None


def plain(text):
    """Storyboard text without accent markup and forced breaks."""
    return " ".join(str(text).replace("*", "").split())


def scene_text(scene):
    """The words a composed scene shows, for the review page."""
    kind = scene.get("type")
    if kind == "stat":
        number = f"{scene.get('prefix') or ''}{scene.get('value')}{scene.get('suffix') or ''}"
        parts = [number, scene.get("label"), scene.get("caption")]
    elif kind == "bullets":
        parts = [scene.get("title"), "; ".join(plain(i) for i in scene.get("items") or [])]
    elif kind == "quote":
        parts = [scene.get("text"), f"— {scene.get('author')}"]
    elif kind == "outro":
        parts = [scene.get("title"), scene.get("cta"), scene.get("detail")]
    else:
        parts = [scene.get(k) for k in ("kicker", "title", "subtitle", "text", "caption")]
    return " / ".join(plain(p) for p in parts if p)


def compose_rows(props, music):
    """Review rows for a composed reel: name, storyboard, hook, scenes, music."""
    rows = []
    if props.get("name"):
        rows.append(("Reel", props["name"]))
    if props.get("storyboard"):
        rows.append(("Storyboard", props["storyboard"]))
    scenes = props.get("scenes") or []
    if scenes:
        rows.append(("Hook", scene_text(scenes[0])))
        rows.append(("Scenes", "\n".join(f"{i}. {s.get('type')} {s.get('duration')} s: {scene_text(s)}"
                                         for i, s in enumerate(scenes, 1))))
    if isinstance(music, dict) and music.get("music"):
        rows.append(("Music", f"{os.path.basename(str(music['music']))} from {music.get('start_sec', 0)} s, "
                              f"{music.get('volume_db', 0)} dB"))
    return rows


def by_platform(files):
    return sorted(files, key=lambda p: ORDER.index(p[0]) if p[0] in ORDER else len(ORDER))


def write_csv(out, exports, sidecars):
    rows, headings = [], []
    for sid in sorted(exports):
        sections = sidecar_sections(os.path.join(out, sidecars[sid])) if sid in sidecars else []
        for heading, _ in sections:
            if heading not in headings:
                headings.append(heading)
        for platform, name in by_platform(exports[sid]):
            rows.append({"file": name, "platform": PLATFORMS.get(platform, platform), **dict(sections)})
    path = os.path.join(out, "posting.csv")
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["file", "platform", *headings])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v)
                             for k, v in row.items()})
    return path


def build(work, out):
    names = sorted(os.listdir(out))
    exports, sidecars = {}, {}
    for name in names:
        if not os.path.isfile(os.path.join(out, name)):
            continue
        m = EXPORT.match(name)
        if m and not name.endswith(".partial.mp4"):
            exports.setdefault(int(m.group(1)), []).append((m.group(2), name))
        m = SIDECAR.match(name)
        if m:
            sidecars[int(m.group(1))] = name

    seg_file = load(os.path.join(work, "snapped_segments.json")) or load(os.path.join(work, "approved_segments.json")) or {}
    segments = {}
    for seg in seg_file.get("segments", []):
        try:
            segments[int(seg["id"])] = seg
        except (KeyError, TypeError, ValueError):
            continue
    candidates = {str(c.get("id")): c for c in (load(os.path.join(work, "candidates.json")) or {}).get("candidates", [])}
    validation = {f.get("file"): f for f in (load(os.path.join(work, "validation.json")) or {}).get("files", [])}
    notes = load(os.path.join(work, "qa", "notes.json")) or {}
    source = load(os.path.join(work, "source.json")) or {}
    music = load(os.path.join(work, "render", "nomusic", "music.json")) or {}

    ids = sorted(set(exports) | set(sidecars))
    parts = []
    for sid in ids:
        seg = segments.get(sid, {})
        cand = candidates.get(str(seg.get("candidate_id")), {})
        players, checks = [], []
        for platform, name in by_platform(exports.get(sid, [])):
            label = PLATFORMS.get(platform, platform)
            mtime = int(os.path.getmtime(os.path.join(out, name)))
            players.append(
                f'<figure><video controls preload="metadata" src="{esc(quote(name))}"></video>'
                f'<figcaption>{esc(label)} · {esc(name)}<br>'
                f'<label class="done"><input type="checkbox" data-key="{esc(f"cs-review:{name}:{mtime}")}"> reviewed</label>'
                f'</figcaption></figure>')
            v = validation.get(name)
            if v:
                loud = ""
                if v.get("integrated_lufs") is not None:
                    peak = v.get("true_peak_dbtp")
                    loud = f" · {v['integrated_lufs']} LUFS" + (f", {peak} dBTP" if peak is not None else "")
                state = "ok" if v.get("pass") and not v.get("warnings") else ("warn" if v.get("pass") else "bad")
                msgs = (v.get("issues") or []) + (v.get("warnings") or [])
                checks.append(f'<dd class="{state}">{esc(name)}: {"pass" if v.get("pass") else "FAIL"}{esc(loud)}'
                              + "".join(f"<br>{esc(m)}" for m in msgs) + "</dd>")

        rows = []
        if seg:
            final = seg.get("render_duration") or (seg.get("end", 0) - seg.get("start", 0))
            rows.append(("Source", f"{mmss(seg.get('start'))} → {mmss(seg.get('end'))} "
                                   f"({seg.get('start')}–{seg.get('end')} s), final {final:.1f} s"))
            if seg.get("score") is not None:
                rows.append(("Score", seg.get("score")))
            hook = " / ".join(x for x in (seg.get("hook_line1"), seg.get("hook_line2")) if x)
            if hook:
                rows.append(("Hook", hook))
        props = load(os.path.join(work, "compose", f"short_{sid:02d}.json"))
        if isinstance(props, dict):
            rows += compose_rows(props, music.get(f"short_{sid:02d}.mp4") if isinstance(music, dict) else None)
        elif isinstance(music, dict) and isinstance(music.get(f"short_{sid:02d}.mp4"), dict):
            rows += compose_rows({}, music[f"short_{sid:02d}.mp4"])
        for key, label in (("reason", "Why"), ("opener", "Opener"), ("payoff", "Payoff")):
            val = cand.get(key)
            if isinstance(val, dict):
                val = val.get("text")
            if val:
                rows.append((label, val))
        note = notes.get(str(sid)) if isinstance(notes, dict) else None
        if note:
            rows.append(("QA notes", note))
        dl = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in rows)
        if checks:
            dl += "<dt>Validation</dt>" + "<dt></dt>".join(checks)

        copy = []
        for n, (heading, text) in enumerate(sidecar_sections(os.path.join(out, sidecars[sid])) if sid in sidecars else []):
            block = f"copy-{sid}-{n}"
            copy.append(f'<section class="copy"><h3>{esc(heading)} <button data-copy="{block}">Copy</button></h3>'
                        f'<pre id="{block}">{esc(text)}</pre></section>')
        if not copy:
            copy.append(f'<p class="warn">No upload copy (short_{sid:02d}.md) yet.</p>')

        parts.append(f'<article id="short-{sid:02d}"><h2>Short {sid:02d}</h2><div class="row">'
                     f'<div class="players">{"".join(players) or "<p class=bad>No export found.</p>"}</div>'
                     f'<div class="meta"><dl>{dl}</dl>{"".join(copy)}</div></div></article>')

    # Composed reels have no source video: name the page after the project (WORK).
    composed = os.path.isdir(os.path.join(work, "compose"))
    project = os.path.basename(os.path.abspath(work if composed else out))
    title = source.get("title")
    src = ""
    if title or source.get("url"):
        link = safe_link(source.get("url"))
        name = esc(title or source.get("url"))
        src = f'<a href="{esc(link)}" rel="noreferrer">{name}</a>' if link else name
        if source.get("channel"):
            src += f" · {esc(source['channel'])}"
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Review · {esc(project)}</title><style>{CSS}</style></head><body>"
        f"<header><h1>{'Reels' if composed else 'Shorts'} review · {esc(project)}</h1>"
        f"<div>{src}</div><div>{len(ids)} shorts · ticks are stored in this browser only</div></header>"
        f"<main>{''.join(parts) or '<p>No shorts found.</p>'}</main><script>{SCRIPT}</script></body></html>\n")
    return page, len(ids), exports, sidecars


def main():
    parser = argparse.ArgumentParser(description="Write OUT/review.html")
    parser.add_argument("--work", required=True)
    parser.add_argument("--out", required=True, help="Output directory with the exports")
    parser.add_argument("--csv", action="store_true", help="Also write OUT/posting.csv")
    args = parser.parse_args()
    if not os.path.isdir(args.out):
        sys.exit(json.dumps({"action": "review_page", "error": f"Output directory not found: {args.out}"}))
    page, shorts, exports, sidecars = build(args.work, args.out)
    path = os.path.join(args.out, "review.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    result = {"action": "review_page", "output": path, "shorts": shorts,
              "videos": sum(len(v) for v in exports.values())}
    if args.csv:
        result["csv"] = write_csv(args.out, exports, sidecars)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
