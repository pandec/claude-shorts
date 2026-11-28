#!/usr/bin/env python3
"""Opt-in moment leads from YouTube's "most replayed" heatmap.

Reads the video's metadata with yt-dlp (no media download), picks the replay
peaks, and maps each one to the transcript sentence spoken there. The result,
WORK/moment_leads.txt, is a list of places worth a closer look in Step 4. It is
never part of the score: a replay peak can be a joke, a chart, a sponsor
skip or a chapter jump.

The file is always written, so a stale list from an earlier run never
survives. Without a URL, without yt-dlp, without heatmap data, or when the
upload's length does not match the local file, it holds only a note.

Usage:
    python3 youtube_leads.py --work WORK              (URL from WORK/source.json)
    python3 youtube_leads.py --work WORK --url URL
    python3 youtube_leads.py --work WORK --info-json info.json   (offline / tests)
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys

# Everybody watches the opening, so peaks there say nothing about the content.
INTRO_SKIP = 10.0
# Peaks closer together than this are one moment.
MIN_SPACING = 20.0
# A peak this far from any speech is mapped to the next sentence, if it starts
# within this window; otherwise it has no line.
SILENCE_WINDOW = 8.0
# Upload and local file may differ by this much (container rounding, trims).
DURATION_TOLERANCE = 3.0
FETCH_TIMEOUT = 180


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def fetch_info(url):
    exe = shutil.which("yt-dlp")
    if not exe:
        return None, "yt-dlp not found"
    try:
        proc = subprocess.run(
            [exe, "--skip-download", "--no-playlist", "--dump-single-json", "--no-warnings", "--", url],
            capture_output=True, text=True, timeout=FETCH_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, f"yt-dlp timed out after {FETCH_TIMEOUT} s"
    if proc.returncode != 0:
        tail = (proc.stderr.strip().splitlines() or ["unknown error"])[-1]
        return None, f"yt-dlp failed: {tail}"
    try:
        return json.loads(proc.stdout), None
    except json.JSONDecodeError:
        return None, "yt-dlp returned invalid JSON"


def clean_heatmap(raw):
    """Valid bins only: numeric start < end, finite value."""
    bins = []
    for b in raw if isinstance(raw, list) else []:
        try:
            start, end, value = float(b["start_time"]), float(b["end_time"]), float(b["value"])
        except (KeyError, TypeError, ValueError):
            continue
        if end > start >= 0 and math.isfinite(value):
            bins.append({"start": start, "end": end, "value": value})
    return sorted(bins, key=lambda b: b["start"])


def pick_peaks(bins, duration):
    """Strongest bins after the intro, spaced apart: max(3, one per minute)."""
    limit = max(3, int(duration // 60))
    peaks = []
    for b in sorted((b for b in bins if b["start"] >= INTRO_SKIP), key=lambda b: -b["value"]):
        if b["value"] <= 0:
            break
        if all(abs(b["start"] - p["start"]) >= MIN_SPACING for p in peaks):
            peaks.append(b)
        if len(peaks) == limit:
            break
    return sorted(peaks, key=lambda b: b["start"])


def sentence_at(sentences, t):
    """Index of the sentence spoken at time t, or the next one shortly after a
    pause. Never the sentence before a long silence."""
    for idx, s in enumerate(sentences):
        if s["start"] <= t <= s["end"]:
            return idx
        if s["start"] > t:
            return idx if s["start"] - t <= SILENCE_WINDOW else None
    return None


def mmss(seconds):
    seconds = int(round(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def build_leads(info, transcript):
    sentences = transcript.get("sentences") or []
    local = float(transcript.get("duration") or 0)
    remote = info.get("duration")
    if isinstance(remote, (int, float)) and local and abs(remote - local) > DURATION_TOLERANCE:
        return [], (f"upload is {remote:.0f} s but the local file is {local:.0f} s: "
                    "not the same cut, leads skipped")
    bins = clean_heatmap(info.get("heatmap"))
    if not bins:
        return [], "no replay heatmap for this video (too new, too few views, or not YouTube)"
    leads = []
    for peak in pick_peaks(bins, local or bins[-1]["end"]):
        idx = sentence_at(sentences, peak["start"])
        lead = {"start": peak["start"], "end": peak["end"], "value": round(peak["value"], 2),
                "sentence": idx}
        if idx is not None:
            s = sentences[idx]
            lead.update({"line_start": s["start"], "line_end": s["end"], "text": s["text"]})
        leads.append(lead)
    return leads, None


def render(leads, note, video_id):
    lines = [
        f"# Moment leads: YouTube \"most replayed\" peaks{f' for {video_id}' if video_id else ''}",
        "# Leads only. Read the transcript around each one and score it with the rubric as usual;",
        "# replay is not a score dimension. Value = relative replay intensity (1.00 = the top bin).",
        "# Format: [peak start-end] replay VALUE  s<sentence id> [line start-end] text",
        "",
    ]
    if note:
        lines.append(f"# No leads: {note}")
    for lead in leads:
        head = f"[{lead['start']:.1f}-{lead['end']:.1f}] ({mmss(lead['start'])}) replay {lead['value']:.2f}"
        if lead["sentence"] is None:
            lines.append(f"{head}  (no speech nearby)")
        else:
            lines.append(f"{head}  s{lead['sentence']} [{lead['line_start']:.1f}-{lead['line_end']:.1f}] "
                         f"{lead['text']}")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="YouTube replay-peak leads for Step 4")
    parser.add_argument("--work", required=True, help="Work directory (reads transcript.json, source.json)")
    parser.add_argument("--url", help="Video URL (default: url in WORK/source.json)")
    parser.add_argument("--info-json", help="Use a saved yt-dlp info JSON instead of fetching")
    parser.add_argument("--output", help="Default: WORK/moment_leads.txt")
    args = parser.parse_args()

    out_path = args.output or os.path.join(args.work, "moment_leads.txt")
    try:
        transcript = read_json(os.path.join(args.work, "transcript.json"))
    except (OSError, ValueError) as exc:
        sys.exit(json.dumps({"action": "youtube_leads", "error": f"transcript: {exc}"}))

    info, note = None, None
    if args.info_json:
        try:
            info = read_json(args.info_json)
        except (OSError, ValueError) as exc:
            note = f"cannot read {args.info_json}: {exc}"
    else:
        url = args.url
        if not url:
            try:
                url = read_json(os.path.join(args.work, "source.json")).get("url")
            except (OSError, ValueError):
                url = None
        if not url or not str(url).startswith(("http://", "https://")):
            note = "no source URL (local file without WORK/source.json)"
        else:
            info, note = fetch_info(url)

    leads = []
    if isinstance(info, dict):
        leads, note = build_leads(info, transcript)
    elif note is None:
        note = "metadata is not a JSON object"

    video_id = info.get("id") if isinstance(info, dict) else None
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(render(leads, note, video_id))
    print(json.dumps({"action": "youtube_leads", "output": out_path, "leads": len(leads),
                      **({"note": note} if note else {})}))


if __name__ == "__main__":
    main()
