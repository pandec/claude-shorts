#!/usr/bin/env python3
"""Check a music bed before add_music.sh: loudness over time and a quiet intro.

Generated beds (ACE-Step and the like) often start near-silent and jump in
loudness later. A 25 s reel that uses the first 25 s then has no music for
most of its length, and export's loudness normalisation makes the jump louder.

Prints JSON: integrated loudness and loudness range of the track, the
short-term loudness (EBU R128, 3 s window) once a second as [second, LUFS],
the length of a quiet intro, and a suggested `add_music.sh --start` that
skips it. A loudness range above about 8 LU or a jump of 10 LU or more in
the short-term values means the bed will not sound even under a reel.

Usage:
    python3 music_check.py TRACK
"""
import json
import os
import re
import statistics
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shorts_common import fail  # noqa: E402

QUIET_LU = 6.0  # this far below the track's typical momentary loudness counts as quiet
FRAME = re.compile(r"t:\s*([\d.]+)\s+TARGET:.*?M:\s*(-?[\d.]+|-inf)\s+S:\s*(-?[\d.]+|-inf)")


def measure(path):
    proc = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", path, "-vn",
                           "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True)
    frames = [(float(t), float(m), float(s)) for t, m, s in FRAME.findall(proc.stderr)]
    summary = proc.stderr.rsplit("Summary:", 1)[-1]
    integrated = re.search(r"I:\s*(-?[\d.]+) LUFS", summary)
    lra = re.search(r"LRA:\s*([\d.]+) LU", summary)
    if proc.returncode or not frames or not integrated:
        fail(f"Cannot measure loudness of {path}")
    return frames, float(integrated.group(1)), float(lra.group(1)) if lra else None


def analyse(frames):
    """(quiet intro in seconds, [second, short-term loudness] pairs)."""
    momentary = [m for _, m, _ in frames]
    loud = statistics.median(momentary)
    # The intro ends where the momentary loudness (0.4 s window, one value per
    # 0.1 s) reaches the track's typical level and mostly stays there for 2 s:
    # one loud transient does not end it.
    near = [m >= loud - QUIET_LU for m in momentary]
    onset = next((t for i, (t, _, _) in enumerate(frames) if near[i] and sum(near[i:i + 20]) >= 16), 0.0)
    intro = max(0.0, int((onset - 0.4) * 2) / 2)  # the window lags the sound by up to 0.4 s
    # Short-term loudness needs a full 3 s window.
    per_second = [[round(t), round(s, 1)] for t, _, s in frames if abs(t - round(t)) < 0.05 and round(t) >= 3]
    return intro, per_second


def main():
    if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    path = sys.argv[1]
    if not os.path.isfile(path):
        fail(f"Music file not found: {path}")
    frames, integrated, lra = measure(path)
    intro, per_second = analyse(frames)
    print(json.dumps({
        "action": "music_check", "file": path, "duration_sec": round(frames[-1][0], 1),
        "integrated_lufs": integrated, "lra_lu": lra,
        "short_term_lufs": per_second,
        "quiet_intro_sec": intro, "suggested_start": intro,
    }))


if __name__ == "__main__":
    main()
