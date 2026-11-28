#!/usr/bin/env python3
"""Snap segment boundaries to natural audio cut points.

Takes proposed segment times plus the word-level transcript and adjusts each
start/end so a clip never begins or ends mid-word:

1. Start snaps to a word start, preferring a sentence start within 1.5 s.
2. End extends to the next sentence end (. ? !) within 3 s.
3. A short lead-in / tail is added, without bleeding into neighbouring words.
4. Optionally (default) FFmpeg silencedetect refines both cuts using the real
   audio around each boundary. Only a few seconds around each cut are decoded,
   so cost does not depend on the length of the source video.
5. Duration limits are enforced at sentence boundaries, never mid-word.

Usage:
    python3 snap_boundaries.py \
        --segments WORK/approved_segments.json \
        --transcript WORK/transcript.json \
        --input-video /path/to/source.mp4 \
        --output WORK/snapped_segments.json

Output: same structure as the input, with adjusted start/end plus
`word_start` / `word_end` (transcript word indexes covered by the clip).
"""
import argparse
import bisect
import json
import math
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shorts_common import fail, media_duration, read_json, write_json  # noqa: E402

SENTENCE_END = re.compile(r"[.?!…。？！][\"'”’)\]]*$")

LEAD_IN = 0.12        # seconds kept before the first word
TAIL = 0.35           # seconds kept after the last word
NEIGHBOUR_GAP = 0.02  # stay this far away from the adjacent (excluded) word


def load_words(transcript_path):
    data = read_json(transcript_path)
    words = data.get("words")
    if words is None and "segments" not in data:
        fail("Transcript has neither words nor legacy segments")
    if words is None:
        # v1 transcripts nested words inside whisper segments.
        words = []
        for seg in data.get("segments", []):
            for w in seg.get("words", []):
                words.append({"text": w["word"], "start": w["start"], "end": w["end"]})
    for i, w in enumerate(words):
        w.setdefault("i", i)
        if not (math.isfinite(w["start"]) and math.isfinite(w["end"])
                and 0 <= w["start"] < w["end"]):
            fail(f"Invalid timing for word {w['i']}; regenerate the transcript")
        if i and (words[i - 1]["end"] > w["start"] or words[i - 1]["i"] >= w["i"]):
            fail(f"Overlapping or unordered word {w['i']}; regenerate the transcript")
    return words


def ends_sentence(word):
    return bool(SENTENCE_END.search(word["text"].strip()))


def starts_sentence(words, idx):
    return idx == 0 or ends_sentence(words[idx - 1])


def pick_start_word(words, proposed, window=1.5):
    """Index of the word the clip should start on."""
    starts = [w["start"] for w in words]
    lo = bisect.bisect_left(starts, proposed - window)
    hi = bisect.bisect_right(starts, proposed + window)
    candidates = list(range(lo, hi))
    if not candidates:
        # Nothing nearby (e.g. a long silence): take the next word, else the last.
        idx = bisect.bisect_left(starts, proposed)
        return min(idx, len(words) - 1)

    sentence_starts = [i for i in candidates if starts_sentence(words, i)]
    pool = sentence_starts or candidates
    return min(pool, key=lambda i: abs(words[i]["start"] - proposed))


def pick_end_word(words, proposed, first_idx, window=3.0, tolerance=0.2):
    """Index of the last word of the clip."""
    ends = [w["end"] for w in words]
    last = bisect.bisect_right(ends, proposed + tolerance) - 1
    last = max(last, first_idx)

    if ends_sentence(words[last]):
        return last
    for i in range(last + 1, len(words)):
        if words[i]["start"] > proposed + window:
            break
        if ends_sentence(words[i]):
            return i
    return last


def detect_silences(video_path, start, end, min_duration=0.15, noise_threshold=-35):
    """Silence intervals (absolute seconds) inside [start, end] of the source."""
    start = max(0.0, start)
    if end <= start:
        return []
    cmd = [
        "ffmpeg", "-hide_banner", "-nostats", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
        "-i", video_path, "-map", "0:a:0", "-vn", "-sn", "-dn",
        "-af", f"silencedetect=noise={noise_threshold}dB:d={min_duration}",
        "-f", "null", "-",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode:
        return None

    silences = []
    current = None
    for line in result.stderr.splitlines():
        if "silence_start:" in line:
            try:
                current = float(line.split("silence_start:")[1].split()[0])
            except (IndexError, ValueError):
                current = None
        elif "silence_end:" in line and current is not None:
            try:
                finish = float(line.split("silence_end:")[1].split()[0])
            except (IndexError, ValueError):
                continue
            silences.append((start + max(0.0, current), start + finish))
            current = None
    if current is not None:  # silence ran to the end of the analysed window
        silences.append((start + max(0.0, current), end))
    return silences


def snap_segment(words, seg, video_duration, min_dur, max_dur, video_path=None):
    """Return (start, end, first_word_index, last_word_index, notes)."""
    approved_start, approved_end = max(0, seg["start"]), min(video_duration, seg["end"])
    if not 0 < max_dur or not 0 <= min_dur <= max_dur or approved_end <= approved_start:
        raise ValueError("unsatisfiable duration limits or approval outside the media")
    ends = [w["end"] for w in words]
    first_overlap = bisect.bisect_right(ends, approved_start)
    if first_overlap == len(words) or words[first_overlap]["start"] >= approved_end:
        end = min(approved_end, approved_start + max_dur)
        notes = ["no speech in the approval; retained the visual interval"]
        if end < approved_end:
            notes.append("shortened to fit maximum duration")
        if end - approved_start < min_dur:
            notes.append("minimum duration unsatisfiable inside the approved visual interval")
        return approved_start, end, None, None, notes

    first = pick_start_word(words, approved_start)
    if (words[first]["start"] >= approved_end
            or words[first_overlap]["start"] < approved_start - 1.5):
        first = first_overlap
    requested_last = pick_end_word(words, approved_end, first)
    last = requested_last
    notes = []
    onset = words[first]["start"]
    prev_end = words[first - 1]["end"] if first else 0.0
    lower = prev_end
    start = min(onset, max(0, onset - LEAD_IN, prev_end + NEIGHBOUR_GAP if first else 0))
    visual_lead = onset - approved_start > 1.5
    if visual_lead:
        start = max(approved_start, prev_end)
    # Make room for a whole first word, even if that consumes the lead-in.
    start = max(start, words[first]["end"] - max_dur)
    if start > onset + 1e-9 or words[first]["end"] > video_duration:
        raise ValueError(f"unsatisfiable: word {words[first]['i']} cannot fit whole inside the media and maximum duration")

    if ends[last] - onset <= max_dur:
        start = max(start, ends[last] - max_dur)
    limit = min(start + max_dur, video_duration)
    latest = bisect.bisect_right(ends, limit + 1e-9) - 1
    if last > latest:
        last = next((i for i in range(latest, first - 1, -1)
                     if ends_sentence(words[i]) and ends[i] - start >= min_dur), latest)
        notes.append(f"shortened to fit {max_dur:g}s max")
    elif ends[last] - start < min_dur and last < latest:
        target = bisect.bisect_left(ends, start + min_dur, last + 1, latest + 1)
        last = next((i for i in range(target, latest + 1) if ends_sentence(words[i])),
                    min(target, latest))
        notes.append(f"extended towards {min_dur:g}s min")

    offset = ends[last]
    upper = words[last + 1]["start"] if last + 1 < len(words) else video_duration
    upper = min(upper, video_duration)
    end = max(offset, min(offset + TAIL, upper - NEIGHBOUR_GAP))
    visual_tail = approved_end - offset > 3 and last == requested_last
    if visual_tail:
        end = min(approved_end, upper)
    if video_path:
        before = [] if visual_lead else detect_silences(video_path, onset - 1, onset + 0.3)
        after = [] if visual_tail else detect_silences(video_path, offset - 0.4, offset + 1.5)
        if before is None or after is None:
            notes.append("silence detection failed; used word timing where unavailable")
        for a, b in before or []:
            if onset - 0.6 <= b <= onset + 0.2 and b - a >= 0.15:
                start = max(a, b - 0.08)
        for a, b in after or []:
            if offset - 0.3 <= a <= offset + 0.6:
                end = max(min(a + TAIL, b - NEIGHBOUR_GAP), a + 0.05)
                break
        if not lower <= start <= onset or not offset <= end <= upper:
            notes.append("acoustic boundary disagrees with transcript; kept the whole selected words")

    start = min(onset, max(lower, start, offset - max_dur))
    end = min(upper, start + max_dur, max(offset, end))
    if end - start < min_dur - 1e-9:
        notes.append(f"minimum duration {min_dur:g}s unsatisfiable at the available word boundaries")
    return start, end, first, last, notes


def overlap_warnings(segments):
    warnings = []
    ordered = sorted(segments, key=lambda s: s["start"])
    for i, a in enumerate(ordered):
        for b in ordered[i+1:]:
            overlap = min(a["end"], b["end"]) - b["start"]
            if overlap <= 0:
                break
            shared = ("word_start" in a and "word_start" in b and
                      max(a["word_start"], b["word_start"]) <= min(a["word_end"], b["word_end"]))
            detail = ", including shared words" if shared else ""
            warnings.append(f"Segments {a.get('id')} and {b.get('id')} overlap by {overlap:.3f}s{detail}")
    return warnings


def main():
    parser = argparse.ArgumentParser(description="Snap segment boundaries to audio")
    parser.add_argument("--segments", required=True, help="Approved segments JSON")
    parser.add_argument("--transcript", required=True, help="Transcript JSON")
    parser.add_argument("--input-video", required=True, help="Source video")
    parser.add_argument("--output", required=True, help="Output snapped segments JSON")
    parser.add_argument("--no-silence", action="store_true",
                        help="Skip silence detection (word-boundary snapping only)")
    parser.add_argument("--min-duration", type=float, default=5.0)
    parser.add_argument("--max-duration", type=float, default=180.0,
                        help="Longest allowed clip in seconds (default 180: the common "
                             "limit across Shorts, Reels and TikTok)")
    args = parser.parse_args()

    words = load_words(args.transcript)

    segments_data = read_json(args.segments)
    video_duration = media_duration(args.input_video)
    if not video_duration:
        fail(f"Could not read duration of {args.input_video}")

    adjustments, warnings = [], []
    for seg in segments_data["segments"]:
        old_start, old_end = float(seg["start"]), float(seg["end"])
        if not all(map(math.isfinite, (old_start, old_end))) or old_end <= old_start:
            fail(f"Segment {seg.get('id', '?')} has end <= start")

        try:
            new_start, new_end, first, last, notes = snap_segment(
                words, {"start": old_start, "end": old_end}, video_duration,
                args.min_duration, args.max_duration,
                video_path=None if args.no_silence else args.input_video)
        except ValueError as exc:
            fail(f"Segment {seg.get('id')}: {exc}")
        selected = [] if first is None else words[first:last + 1]
        if selected:
            seg.update(word_start=selected[0]["i"], word_end=selected[-1]["i"])
        else:
            seg.pop("word_start", None)
            seg.pop("word_end", None)

        seg.update({
            "start": new_start,
            "end": new_end,
            "duration": round(new_end - new_start, 3),
        })
        adjustments.append({
            "id": seg.get("id", "?"),
            "old": f"{old_start:.1f}-{old_end:.1f}",
            "new": f"{new_start:.3f}-{new_end:.3f}",
            "duration": seg["duration"],
            "delta_start": f"{(new_start - old_start) * 1000:+.0f}ms",
            "delta_end": f"{(new_end - old_end) * 1000:+.0f}ms",
            "first_words": "".join(w["text"] for w in selected[:6]).strip(),
            "last_words": "".join(w["text"] for w in selected[-6:]).strip(),
            "notes": notes,
        })
        if selected and not ends_sentence(selected[-1]):
            warnings.append(f"Segment {seg.get('id', '?')} does not end on a sentence boundary")

    warnings.extend(overlap_warnings(segments_data["segments"]))

    write_json(args.output, segments_data, indent=2)

    print(json.dumps({
        "action": "snap_boundaries",
        "segments_processed": len(adjustments),
        "silence_refinement": not args.no_silence,
        "adjustments": adjustments,
        "warnings": warnings,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
