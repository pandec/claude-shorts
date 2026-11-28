#!/usr/bin/env python3
"""Candidate list: evidence, scores and duplicates for Claude's picks.

Two subcommands:

  resolve  Step 5. Reads WORK/candidates.json as Claude wrote it (id, start,
           end, five dimension scores, hook lines, reason) and adds what a
           script can compute exactly: the weighted score, the spoken opener
           and payoff with sentence and word IDs from transcript.json, and
           duplicate / threshold / length flags. Rewrites the file in place
           (unknown fields are kept) and prints a compact summary for the
           candidate table. This file is also what a future review UI reads.

  final    Step 8, after captions. Prints each segment's final spoken opener
           and payoff (from captions.json, so caption edits and jump cuts are
           applied) and its final length, to re-check hooks and upload copy.

Sentence IDs are indexes into transcript.json `sentences[]`; word IDs are the
words' `i`. Both are stable for one transcript.

Usage:
    python3 candidates.py resolve --candidates WORK/candidates.json \
        --transcript WORK/transcript.json [--clip-length 20-60] [--overlap 0.25]
    python3 candidates.py final --segments WORK/snapped_segments.json \
        --captions WORK/captions.json [--clip-length 20-60]
"""
import argparse
import json
import os
import re
import sys
import tempfile

WEIGHTS = {"hook": 0.30, "coherence": 0.25, "emotion": 0.20, "value": 0.15, "payoff": 0.10}
MIN_SCORE = 60
DEFAULT_LENGTH = "20-60"
# A boundary this far inside a sentence counts as cutting into it.
EDGE_SLACK = 0.3
# Cap for opener/payoff text in the summary, in words.
MAX_EVIDENCE_WORDS = 20
# Same sentence ends as transcribe.py.
SENTENCE_END = re.compile(r"[.?!…。？！][\"'”’)\]]*$")


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json_atomic(path, data):
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".candidates-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def parse_length(text):
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*s?\s*", str(text))
    if not match or float(match.group(1)) >= float(match.group(2)):
        raise ValueError(f"clip length must look like 20-60, got {text!r}")
    return float(match.group(1)), float(match.group(2))


def mmss(seconds):
    seconds = max(0, int(round(seconds)))
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60:02d}:{rest % 60:02d}"


def join_words(words):
    """Join tokens as the captions show them: each token keeps its own leading
    space (Whisper style), so unspaced scripts stay unspaced."""
    return "".join(w["text"] for w in words).strip()


def trim(text, limit=MAX_EVIDENCE_WORDS, from_end=False):
    tokens = text.split()
    if len(tokens) <= limit:
        return text
    return " ".join(["…"] + tokens[-limit:] if from_end else tokens[:limit] + ["…"])


def weighted_score(scores):
    missing = [k for k in WEIGHTS if not isinstance(scores.get(k), (int, float))]
    if missing:
        return None, missing
    return round(sum(scores[k] * w for k, w in WEIGHTS.items())), []


def sentence_index(sentences, word_i):
    for idx, s in enumerate(sentences):
        if s["first_word"] <= word_i <= s["last_word"]:
            return idx
    return None


def evidence(cand, words, sentences):
    """Exact opener and payoff for a time range, plus edge flags."""
    start, end = float(cand["start"]), float(cand["end"])
    # Every fully contained word counts; a partial word needs 50 ms inside.
    inside = [w for w in words if start <= w["start"] and w["end"] <= end
              or w["end"] > start + 0.05 and w["start"] < end - 0.05]
    if not inside:
        return None, ["no transcript words in range"]
    first, last = inside[0], inside[-1]
    s_open, s_pay = sentence_index(sentences, first["i"]), sentence_index(sentences, last["i"])
    flags = []

    def span(lo, hi):
        return [w for w in inside if lo <= w["i"] <= hi]

    if s_open is not None:
        sent = sentences[s_open]
        if first["i"] > sent["first_word"] and first["start"] - sent["start"] > EDGE_SLACK:
            flags.append("starts mid-sentence")
        opener_words = span(first["i"], sent["last_word"])
    else:
        opener_words = inside[:MAX_EVIDENCE_WORDS]
    if s_pay is not None:
        sent = sentences[s_pay]
        if last["i"] < sent["last_word"] and sent["end"] - last["end"] > EDGE_SLACK:
            flags.append("ends mid-sentence")
        payoff_words = span(sent["first_word"], last["i"])
    else:
        payoff_words = inside[-MAX_EVIDENCE_WORDS:]

    return {
        "word_range": [first["i"], last["i"]],
        "opener": {"sentence": s_open, "words": [opener_words[0]["i"], opener_words[-1]["i"]],
                   "start": first["start"], "text": join_words(opener_words)},
        "payoff": {"sentence": s_pay, "words": [payoff_words[0]["i"], payoff_words[-1]["i"]],
                   "end": last["end"], "text": join_words(payoff_words)},
    }, flags


def overlap_ratio(a, b):
    """Shared time as a fraction of the shorter clip."""
    shared = min(a["end"], b["end"]) - max(a["start"], b["start"])
    shorter = min(a["end"] - a["start"], b["end"] - b["start"])
    return max(0.0, shared) / shorter if shorter > 0 else 0.0


def next_free_id(used):
    n = 1
    while f"c{n:02d}" in used:
        n += 1
    return f"c{n:02d}"


def cmd_resolve(args):
    data = read_json(args.candidates)
    transcript = read_json(args.transcript)
    words, sentences = transcript["words"], transcript["sentences"]
    clip_length = args.clip_length or data.get("clip_length") or DEFAULT_LENGTH
    lo, hi = parse_length(clip_length)
    cands = data.get("candidates")
    if not isinstance(cands, list):
        sys.exit(json.dumps({"action": "candidates_resolve", "error": "candidates.json needs a 'candidates' list"}))

    errors, used = [], set()
    for c in cands:
        cid = c.get("id")
        if cid is not None:
            cid = str(cid)
            if cid in used:
                errors.append(f"duplicate id {cid}")
            used.add(cid)
            c["id"] = cid
    for c in cands:
        if c.get("id") is None:
            c["id"] = next_free_id(used)
            used.add(c["id"])
        try:
            c["start"], c["end"] = float(c["start"]), float(c["end"])
            if c["end"] <= c["start"]:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            errors.append(f"{c['id']}: needs numeric start < end")
    if errors:
        sys.exit(json.dumps({"action": "candidates_resolve", "error": "; ".join(errors)}))

    for c in cands:
        flags = []
        c["duration"] = round(c["end"] - c["start"], 1)
        score, missing = weighted_score(c.get("scores") or {})
        if score is not None:
            c["score"] = score
        elif not isinstance(c.get("score"), (int, float)):
            flags.append(f"missing scores: {', '.join(missing)}")
        ev, edge_flags = evidence(c, words, sentences)
        flags += edge_flags
        for key in ("word_range", "opener", "payoff"):
            c.pop(key, None)  # evidence from an earlier run with other times
        if ev:
            c.update(ev)
        if c["duration"] < lo:
            flags.append(f"shorter than {clip_length} s")
        elif c["duration"] > hi:
            flags.append(f"longer than {clip_length} s (final length after jump cuts must fit)")
        c["flags"] = flags

    # Highest score keeps its place; a lower-scored clip that shares too much
    # of its time with a kept one is a duplicate.
    kept = []
    for c in sorted(cands, key=lambda c: -(c.get("score") or 0)):
        c.pop("duplicate_of", None)
        c["overlaps"] = [{"with": k["id"], "share": round(overlap_ratio(c, k), 2)}
                         for k in cands if k is not c and overlap_ratio(c, k) > 0]
        if (c.get("score") or 0) < MIN_SCORE:
            c["status"] = "below_threshold"
            continue
        dup = next((k for k in kept if overlap_ratio(c, k) >= args.overlap), None)
        if dup:
            c["status"] = "duplicate"
            c["duplicate_of"] = dup["id"]
        else:
            c["status"] = "candidate"
            kept.append(c)
    for rank, c in enumerate(kept, 1):
        c["rank"] = rank
    for c in cands:
        if c["status"] != "candidate":
            c.pop("rank", None)

    data.update({
        "version": 1,
        "clip_length": clip_length,
        "weights": WEIGHTS,
        "min_score": MIN_SCORE,
        "transcript": {
            "path": os.path.abspath(args.transcript),
            "language": transcript.get("language"),
            "model": transcript.get("model"),
            "duration": transcript.get("duration"),
            "sentence_count": len(sentences),
        },
        "candidates": sorted(cands, key=lambda c: (c.get("rank") or 10**6, -(c.get("score") or 0))),
    })
    write_json_atomic(args.candidates, data)

    def brief(c):
        out = {"id": c["id"], "status": c["status"], "time": f"{mmss(c['start'])} → {mmss(c['end'])}",
               "dur": c["duration"], "score": c.get("score")}
        if c.get("opener"):
            op, pay = c["opener"], c["payoff"]
            out["opener"] = f"s{op['sentence']} w{op['words'][0]}: {trim(op['text'])}"
            out["payoff"] = f"s{pay['sentence']} w{pay['words'][1]}: {trim(pay['text'], from_end=True)}"
        for key in ("duplicate_of", "flags"):
            if c.get(key):
                out[key] = c[key]
        return out

    print(json.dumps({
        "action": "candidates_resolve",
        "output": args.candidates,
        "presented": sum(c["status"] == "candidate" for c in cands),
        "duplicates": sum(c["status"] == "duplicate" for c in cands),
        "below_threshold": sum(c["status"] == "below_threshold" for c in cands),
        "candidates": [brief(c) for c in data["candidates"]],
    }, indent=2, ensure_ascii=False))


def split_sentences(tokens):
    sentences, current = [], []
    for t in tokens:
        current.append(t)
        if SENTENCE_END.search(t["text"].strip()):
            sentences.append(current)
            current = []
    if current:
        sentences.append(current)
    return sentences


def cmd_final(args):
    segments = read_json(args.segments)["segments"]
    captions = read_json(args.captions).get("by_segment", {})
    lo, hi = parse_length(args.clip_length) if args.clip_length else (None, None)
    report = []
    for seg in segments:
        sid = str(seg.get("id"))
        tokens = [c for c in captions.get(sid, []) if c.get("text", "").strip()]
        final = seg.get("render_duration") or (seg["end"] - seg["start"])
        entry = {"id": seg.get("id"), "final_duration": round(final, 1),
                 "hook_line1": seg.get("hook_line1", ""), "hook_line2": seg.get("hook_line2", "")}
        flags = []
        if tokens:
            sents = split_sentences(tokens)
            entry["opener"] = trim(join_words(sents[0]))
            entry["payoff"] = trim(join_words(sents[-1]), from_end=True)
        else:
            flags.append("no captions for this segment")
        if lo is not None and not lo - 0.5 <= final <= hi + 0.5:
            flags.append(f"final length {final:.1f} s is outside {args.clip_length} s")
        if flags:
            entry["flags"] = flags
        report.append(entry)
    print(json.dumps({"action": "candidates_final", "segments": report}, indent=2, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="Candidate evidence, scores and duplicates")
    sub = parser.add_subparsers(dest="command", required=True)

    res = sub.add_parser("resolve", help="Add evidence and flags to WORK/candidates.json")
    res.add_argument("--candidates", required=True)
    res.add_argument("--transcript", required=True)
    res.add_argument("--clip-length", help="Target range in seconds, e.g. 20-60 or 15-35 "
                                           "(default: the file's clip_length, else 20-60)")
    res.add_argument("--overlap", type=float, default=0.25,
                     help="Share of the shorter clip two candidates may have in common "
                          "before the lower-scored one is a duplicate (default 0.25)")
    res.set_defaults(func=cmd_resolve)

    fin = sub.add_parser("final", help="Final opener, payoff and length per segment")
    fin.add_argument("--segments", required=True)
    fin.add_argument("--captions", required=True)
    fin.add_argument("--clip-length", help="Flag final lengths outside this range, e.g. 15-35")
    fin.set_defaults(func=cmd_final)

    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(json.dumps({"action": f"candidates_{args.command}", "error": str(exc)}))


if __name__ == "__main__":
    main()
