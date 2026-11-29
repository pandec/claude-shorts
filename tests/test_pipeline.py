"""Pipeline regression tests with generated transcript, audio and video fixtures."""
import json
import os
import subprocess
import sys
from pathlib import Path
import shutil

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import captions  # noqa: E402
import compute_reframe  # noqa: E402
import detect_content  # noqa: E402
import snap_boundaries as snap  # noqa: E402
import transcribe  # noqa: E402


def make_words(sentences, start=1.0, word=0.3, gap=0.1, pause_after=None):
    """Build word dicts from a list of sentence strings."""
    words, t = [], start
    for s_idx, sentence in enumerate(sentences):
        for token in sentence.split():
            words.append({"text": " " + token, "start": round(t, 3), "end": round(t + word, 3),
                          "prob": 0.95})
            t += word + gap
        if pause_after and s_idx in pause_after:
            t += pause_after[s_idx]
    return transcribe.clean_word_times(words)


SENTENCES = [
    "So today I want to talk about scaling.",
    "Nobody tells you the hidden cost.",
    "We lost forty percent of our users in a week.",
    "Here is what fixed it.",
    "Ship less and measure more.",
]


# --- transcribe ---------------------------------------------------------------

def test_sentences_and_reading_view():
    words = make_words(SENTENCES, pause_after={2: 3.0})
    sentences = transcribe.build_sentences(words)
    assert [s["text"] for s in sentences] == SENTENCES
    assert sentences[1]["first_word"] == 8 and sentences[1]["last_word"] == 13

    meta = {"source": {"path": "/x/talk.mp4"}, "duration": 60, "language": "en",
            "word_count": len(words), "model": "test"}
    view = transcribe.render_reading_view(meta, sentences)
    lines = view.splitlines()
    assert any(line.startswith("[1.0-") and line.endswith("scaling.") for line in lines)
    # the 3 s pause after sentence 3 shows up as a blank line
    idx = next(i for i, line in enumerate(lines) if "forty percent" in line)
    assert lines[idx + 1] == ""


def test_long_unpunctuated_speech_is_split():
    words = make_words([" ".join(["word"] * 120)])
    sentences = transcribe.build_sentences(words)
    assert len(sentences) >= 3
    assert all(len(s["text"].split()) <= transcribe.MAX_SENTENCE_WORDS for s in sentences)


def test_word_times_are_sanitised():
    words = transcribe.clean_word_times([
        {"text": " b", "start": 2.0, "end": 2.0, "prob": 1},   # zero length
        {"text": " a", "start": 1.0, "end": 1.4, "prob": 1},   # out of order
    ], duration=10)
    assert [w["text"] for w in words] == [" a", " b"]
    assert [w["i"] for w in words] == [0, 1]
    assert words[1]["end"] > words[1]["start"]


def test_transcript_is_cached(tmp_path, monkeypatch, capsys):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"not really a video")
    out = tmp_path / "work" / "transcript.json"
    calls = []

    class Info:
        language, language_probability = "en", 0.99

    def fake_whisper(*args, **kwargs):
        calls.append(1)
        return make_words(SENTENCES), Info()

    monkeypatch.setattr(transcribe, "run_whisper", fake_whisper)
    monkeypatch.setattr(transcribe, "extract_audio", lambda v, a: open(a, "wb").close())
    monkeypatch.setattr(transcribe, "probe", lambda p: {"streams": [{"codec_type": "audio"}]})
    monkeypatch.setattr(transcribe, "media_duration", lambda p: 30.0)
    monkeypatch.setattr(transcribe, "pick_device", lambda d: ("cpu", "test"))

    for _ in range(2):
        monkeypatch.setattr(sys, "argv", ["transcribe.py", str(video), "--output", str(out)])
        transcribe.main()
    assert len(calls) == 1, "second run should come from the cache"

    # Changing a setting that affects the transcript must not reuse the cache.
    monkeypatch.setattr(sys, "argv", ["transcribe.py", str(video), "--output", str(out),
                                      "--initial-prompt", "Names: OmniRoute"])
    transcribe.main()
    assert len(calls) == 2

    decoder, text, summaries = json.JSONDecoder(), capsys.readouterr().out.strip(), []
    while text:
        obj, end = decoder.raw_decode(text)
        summaries.append(obj)
        text = text[end:].lstrip()
    assert [s["cached"] for s in summaries] == [False, True, False]
    data = json.loads(out.read_text())
    assert data["version"] == 2 and data["word_count"] == len(data["words"])
    assert (tmp_path / "work" / "transcript.txt").exists()
    assert not (tmp_path / "work" / "transcript.audio.wav").exists()


def test_cpu_fallback_when_no_gpu():
    device, note = transcribe.pick_device("auto")
    assert device in ("cpu", "cuda") and note


# --- snap_boundaries ------------------------------------------------------------

def test_start_prefers_sentence_start_and_end_completes_sentence():
    words = make_words(SENTENCES)
    # Proposed range starts mid-sentence 2 and stops mid-sentence 3.
    s2, s3 = words[8], words[22]
    start, end, first, last, _ = snap.snap_segment(
        words, {"start": s2["start"] + 0.5, "end": s3["start"] - 0.5}, 60.0, 1.0, 180.0)
    assert words[first]["text"].strip() == "Nobody"
    assert words[last]["text"].strip() == "week."
    assert start <= words[first]["start"] and start >= words[first - 1]["end"]
    assert end >= words[last]["end"] and end <= words[last + 1]["start"]


def test_never_cuts_mid_word_when_enforcing_max_duration():
    words = make_words(SENTENCES * 12)  # ~3 minutes of speech
    start, end, first, last, notes = snap.snap_segment(
        words, {"start": 1.0, "end": 170.0}, 400.0, 5.0, 60.0)
    assert end - start <= 60.0
    assert snap.ends_sentence(words[last])
    assert all(not (w["start"] < end < w["end"]) for w in words), "cut lands inside a word"
    assert any("shortened" in n for n in notes)


def test_min_duration_extends_to_later_sentence_end():
    words = make_words(SENTENCES)
    start, end, first, last, notes = snap.snap_segment(
        words, {"start": words[8]["start"], "end": words[9]["end"]}, 60.0, 8.0, 180.0)
    assert end - start >= 8.0
    assert snap.ends_sentence(words[last])


def test_lead_in_does_not_reach_into_previous_word():
    words = make_words(SENTENCES, gap=0.01)  # nearly continuous speech
    start, _, first, _, _ = snap.snap_segment(
        words, {"start": words[8]["start"], "end": words[13]["end"]}, 60.0, 1.0, 180.0)
    assert start > words[first - 1]["end"]


# --- captions ---------------------------------------------------------------------

def run_apply(tmp_path, words, seg, edits=None, keep_fillers=False, language="en"):
    transcript = tmp_path / "t.json"
    segments = tmp_path / "s.json"
    out = tmp_path / "c.json"
    transcript.write_text(json.dumps({"words": words, "language": language}))
    segments.write_text(json.dumps({"segments": [seg]}))
    argv = ["captions.py", "apply", "--segments", str(segments), "--transcript", str(transcript),
            "--output", str(out)]
    if edits is not None:
        edits_path = tmp_path / "e.json"
        edits_path.write_text(json.dumps(edits))
        argv += ["--edits", str(edits_path)]
    if keep_fillers:
        argv.append("--keep-fillers")
    old = sys.argv
    sys.argv = argv
    try:
        captions.main()
    finally:
        sys.argv = old
    return json.loads(out.read_text())["by_segment"][str(seg["id"])]


def test_caption_edits_keep_timing(tmp_path, capsys):
    words = make_words(["Nobody um tells you the hidden cost."])
    seg = {"id": 3, "start": words[0]["start"] - 0.1, "end": words[-1]["end"] + 0.3,
           "word_start": 0, "word_end": len(words) - 1}
    # words: Nobody(0) um(1) tells(2) you(3) the(4) hidden(5) cost.(6)
    caps = run_apply(tmp_path, words, seg,
                     {"3": {"delete": [3], "replace": {"6": "price."}, "emphasis": [6]}})
    texts = [c["text"] for c in caps]
    assert texts == [" Nobody", " tells", " the", " hidden", " price."]  # um auto-removed
    assert caps[0]["startMs"] == 100
    hidden = next(c for c in caps if c["text"] == " hidden")
    assert hidden["startMs"] == round((words[5]["start"] - seg["start"]) * 1000)
    assert caps[-1].get("emphasis") is True
    assert all(c["endMs"] > c["startMs"] >= 0 for c in caps)


def test_removed_sentence_opener_passes_on_the_capital(tmp_path, capsys):
    words = make_words(["YYY, taka osoba.", "Ona yyy wie.", "Tak, eee no."])
    seg = {"id": 1, "start": 0.5, "end": words[-1]["end"] + 0.3}
    # YYY,(0) taka(1) osoba.(2) Ona(3) yyy(4) wie.(5) Tak,(6) eee(7) no.(8)
    caps = run_apply(tmp_path, words, seg, {"1": {"delete": [6]}}, language="pl")
    assert [c["text"] for c in caps] == [" Taka", " osoba.", " Ona", " wie.", " No."]


def test_keep_fillers_flag(tmp_path, capsys):
    words = make_words(["Nobody um knows."])
    seg = {"id": 1, "start": 0.5, "end": 3.0}
    assert len(run_apply(tmp_path, words, seg, keep_fillers=True)) == 3
    assert len(run_apply(tmp_path, words, seg)) == 2


# --- reframing ----------------------------------------------------------------------

def face(cx, cy=0.4, size=0.1):
    return {"cx": cx, "cy": cy, "w": size, "h": size * 1.3, "score": 0.9}


def test_two_far_apart_speakers_get_split_panels():
    frames = [(i / 2, [face(0.2), face(0.8)]) for i in range(40)]
    speakers = compute_reframe.cluster_speakers(frames)
    assert len(speakers) == 2
    left, right = sorted(speakers, key=lambda s: s["cx"])
    panels = compute_reframe.split_panels(left, right, 1920, 1080)
    a, b = panels[0]["crop"], panels[1]["crop"]
    assert a["x"] + a["w"] <= 0.8 * 1920 - 0.05 * 1920, "left panel must not show the right speaker"
    assert b["x"] >= 0.2 * 1920 + 0.05 * 1920, "right panel must not show the left speaker"
    for crop in (a, b):
        assert crop["x"] >= 0 and crop["y"] >= 0
        assert crop["x"] + crop["w"] <= 1920 and crop["y"] + crop["h"] <= 1080
        assert abs(crop["w"] / crop["h"] - 1080 / 960) < 0.01


def test_moving_speaker_gets_keyframes_and_still_speaker_does_not():
    moving = [(i / 2, [face(0.2 + 0.6 * i / 40)]) for i in range(40)]
    speaker = compute_reframe.cluster_speakers(moving)[0]
    crop, keyframes = compute_reframe.follow_speaker(speaker, 1920, 1080, 20.0)
    assert len(keyframes) >= 3
    assert keyframes[0]["x"] < keyframes[-1]["x"]
    assert all(0 <= k["x"] <= 1920 - crop["w"] for k in keyframes)

    still = [(i / 2, [face(0.5 + 0.01 * (i % 3))]) for i in range(40)]
    speaker = compute_reframe.cluster_speakers(still)[0]
    crop, keyframes = compute_reframe.follow_speaker(speaker, 1920, 1080, 20.0)
    assert keyframes == []
    assert abs(crop["x"] + crop["w"] / 2 - 0.5 * 1920) < 40


def test_brief_false_positives_are_ignored():
    frames = [(i / 2, [face(0.5)] + ([face(0.9, size=0.03)] if i == 7 else [])) for i in range(40)]
    assert len(compute_reframe.cluster_speakers(frames)) == 1


@pytest.mark.parametrize("stats,expected", [
    ({"avg_count": 0.1, "avg_size_pct": 0.5, "center_bias": 0.2, "frames_with_faces": 1, "total_frames": 16}, "screen"),
    ({"avg_count": 1.0, "avg_size_pct": 9.0, "center_bias": 0.9, "frames_with_faces": 16, "total_frames": 16}, "talking-head"),
    ({"avg_count": 1.0, "avg_size_pct": 1.8, "center_bias": 0.8, "frames_with_faces": 16, "total_frames": 16}, "talking-head"),
    ({"avg_count": 2.0, "avg_size_pct": 1.2, "center_bias": 0.4, "frames_with_faces": 16, "total_frames": 16}, "podcast"),
    ({"avg_count": 1.0, "avg_size_pct": 1.0, "center_bias": 0.2, "frames_with_faces": 16, "total_frames": 16}, "screen"),
])
def test_content_classification(stats, expected):
    stats["multi_face_fraction"] = 1 if expected == "podcast" else 0
    assert detect_content.classify(stats)[0] == expected


# --- jump cuts ------------------------------------------------------------------------

import jumpcut  # noqa: E402
from shorts_common import retime  # noqa: E402


def total(ranges):
    return sum(end - start for start, end in ranges)


def test_long_pause_is_shortened_and_short_pause_left_alone():
    # speech 0-4, silence 4-7 (long), speech 7-9, silence 9-9.4 (short), speech 9.4-12
    keep, stats = jumpcut.plan_cuts(
        12.0, silences=[(4.0, 7.0), (9.0, 9.4)], dropped_words=[],
        kept_words=[(0.2, 4.0), (7.0, 9.0), (9.4, 11.8)], max_pause=0.5, keep_pause=0.2)
    assert keep == [[0.0, 4.1], [6.9, 12.0]]
    assert stats["pauses_cut"] == 1 and stats["filler_words_cut"] == 0
    assert abs(stats["removed_sec"] - 2.8) < 1e-6


def test_filler_is_cut_with_its_surrounding_silence():
    # "word [pause] um [pause] word": the filler and both pauses go, one short pause stays
    keep, stats = jumpcut.plan_cuts(
        10.0, silences=[(2.0, 2.6), (3.0, 3.7)], dropped_words=[(2.6, 3.0)],
        kept_words=[(0.5, 2.0), (3.7, 9.5)], max_pause=0.5, keep_pause=0.2)
    assert keep == [[0.0, 2.1], [3.6, 10.0]]
    assert stats["filler_words_cut"] == 1


def test_filler_in_continuous_speech_is_cut_at_word_boundaries():
    keep, stats = jumpcut.plan_cuts(
        6.0, silences=[], dropped_words=[(2.0, 2.3)],
        kept_words=[(1.0, 2.0), (2.3, 3.0)], max_pause=0.5, keep_pause=0.2)
    assert keep == [[0.0, 2.0], [2.3, 6.0]]


def test_kept_words_are_never_cut_even_if_audio_reads_as_silent():
    # A quiet speaker: the level meter calls 1-5 s "silence", but words are there.
    keep, stats = jumpcut.plan_cuts(
        6.0, silences=[(1.0, 5.0)], dropped_words=[],
        kept_words=[(1.0, 1.6), (1.7, 2.4), (2.5, 3.2), (3.3, 4.0), (4.1, 5.0)],
        max_pause=0.5, keep_pause=0.2)
    assert keep == [[0.0, 6.0]] and stats["removed_sec"] == 0


def test_leading_filler_and_trailing_silence():
    keep, _ = jumpcut.plan_cuts(
        10.0, silences=[(0.4, 0.9), (8.0, 10.0)], dropped_words=[(0.0, 0.4)],
        kept_words=[(0.9, 8.0)], max_pause=0.5, keep_pause=0.2)
    assert keep[0][0] == pytest.approx(0.9 - jumpcut.HEAD_ROOM)   # starts just before speech
    assert keep[-1][1] == pytest.approx(8.0 + jumpcut.TAIL_ROOM)  # short tail, not 2 s of nothing


def test_video_frames_track_audio_without_drift():
    # Many awkward cut lengths: video must stay within one frame of the audio throughout.
    fps = 30.0
    keep, t = [], 0.0
    for i in range(60):
        length = 0.37 + 0.011 * (i % 7)
        keep.append([t, t + length])
        t += length + 0.5
    frames = jumpcut.video_frame_ranges(keep, fps)
    audio_total = video_total = 0.0
    for (start, end), (first, last) in zip(keep, frames):
        assert last > first
        assert abs(first / fps - start) <= 0.5 / fps + 1e-9
        audio_total += end - start
        video_total += (last - first) / fps
        assert abs(audio_total - video_total) <= 0.5 / fps + 1e-9


def test_retime_maps_times_onto_the_cut_timeline():
    keep = [[0.0, 2.0], [5.0, 8.0]]
    assert retime(1.5, keep) == (1.5, True)
    assert retime(6.0, keep) == (3.0, True)
    assert retime(3.0, keep) == (2.0, False)   # inside the removed range
    assert retime(9.0, keep) == (5.0, False)   # after the end


def test_captions_follow_jump_cuts(tmp_path, capsys):
    words = make_words(["Nobody tells you the hidden cost."], start=1.0, word=0.3, gap=0.1)
    # Pretend a 2 s pause after "you" (word index 2) was cut down: shift later words.
    for w in words[3:]:
        w["start"] += 2.0
        w["end"] += 2.0
    seg = {"id": 1, "start": 0.5, "end": words[-1]["end"] + 0.3, "word_start": 0,
           "word_end": len(words) - 1}
    uncut = run_apply(tmp_path, words, seg)
    pause_start = words[2]["end"] - seg["start"] + 0.1
    seg["keep"] = [[0.0, pause_start], [pause_start + 1.8, seg["end"] - seg["start"]]]
    cut = run_apply(tmp_path, words, seg)
    assert [c["text"] for c in cut] == [c["text"] for c in uncut]
    for before, after in zip(uncut[:3], cut[:3]):
        assert after["startMs"] == before["startMs"]
    for before, after in zip(uncut[3:], cut[3:]):
        assert after["startMs"] == pytest.approx(before["startMs"] - 1800, abs=2)
        assert after["endMs"] - after["startMs"] == pytest.approx(300, abs=2)


# --- active speaker, b-roll -------------------------------------------------------------

import active_speaker  # noqa: E402
import broll  # noqa: E402


def activity(pattern, step=0.1):
    """pattern: [(seconds, left_level, right_level)] -> (times, [left, right])"""
    times, left, right = [], [], []
    t = 0.0
    for seconds, a, b in pattern:
        for _ in range(int(round(seconds / step))):
            times.append(round(t, 2)); left.append(a); right.append(b)
            t += step
    return times, [left, right]


def test_switches_follow_the_speaker():
    times, scores = activity([(6, 5.0, 0.3), (6, 0.2, 4.0), (5, 6.0, 0.4)])
    switches, confidence = active_speaker.plan_switches(times, scores)
    assert [s for _, s in switches] == [0, 1, 0]
    assert abs(switches[1][0] - 6.0) < 0.8 and abs(switches[2][0] - 12.0) < 0.8
    assert confidence > 0.8


def test_brief_interjections_do_not_cause_a_cut():
    # The other person says "yeah" for 0.3 s: stay on the main speaker.
    times, scores = activity([(5, 5.0, 0.2), (0.3, 0.3, 5.0), (5, 5.0, 0.2)])
    switches, _ = active_speaker.plan_switches(times, scores)
    assert switches == [(0.0, 0)]


def test_cuts_are_never_closer_than_the_minimum_hold():
    times, scores = activity([(1, 5, 0.1), (1, 0.1, 5), (1, 5, 0.1), (1, 0.1, 5), (4, 5, 0.1)])
    switches, _ = active_speaker.plan_switches(times, scores, min_hold=1.5)
    gaps = [b[0] - a[0] for a, b in zip(switches, switches[1:])]
    assert all(g >= 1.5 - 1e-6 for g in gaps)


def test_no_mouth_movement_gives_no_confidence():
    times, scores = activity([(10, 0.0, 0.0)])
    switches, confidence = active_speaker.plan_switches(times, scores)
    assert confidence == 0.0 and len(switches) == 1


def test_broll_is_anchored_to_words_through_jump_cuts(tmp_path):
    image = tmp_path / "chart.png"
    image.write_bytes(b"x")
    words = make_words(["Nobody tells you the hidden cost of scaling a team."], start=10.0)
    index = {w["i"]: w for w in words}
    seg = {"id": 1, "start": 9.9, "end": words[-1]["end"] + 0.3}
    item = {"file": "chart.png", "from_word": 4, "to_word": 9}

    plain, problem = broll.resolve_item(item, seg, index, str(tmp_path))
    assert problem is None and plain["kind"] == "image"
    assert plain["start"] == pytest.approx(words[4]["start"] - 9.9 - broll.LEAD, abs=0.01)

    # Cut 1 s out of the clip before the anchor word: the cutaway moves 1 s earlier.
    seg_cut = dict(seg, keep=[[0.0, 0.5], [1.5, seg["end"] - seg["start"]]],
                   render_duration=seg["end"] - seg["start"] - 1.0)
    moved, problem = broll.resolve_item(item, seg_cut, index, str(tmp_path))
    assert problem is None
    assert moved["start"] == pytest.approx(plain["start"] - 1.0, abs=0.01)
    assert moved["start"] + moved["duration"] <= seg_cut["render_duration"] + 1e-6

    missing, problem = broll.resolve_item({"file": "nope.mp4", "from_word": 4}, seg, index, str(tmp_path))
    assert missing is None and "not found" in problem


def test_stretched_word_keeps_its_caption_after_a_pause_is_cut(tmp_path, capsys):
    from shorts_common import retime_span

    # Whisper gave the word 0.2-3.0 s, but only 0.2-0.8 is speech; the pause was cut.
    keep = [[0.0, 0.8], [3.1, 4.0]]
    assert retime_span(0.2, 3.0, keep) == pytest.approx((0.2, 0.8))
    assert retime_span(1.0, 2.9, keep) is None            # entirely inside the cut
    assert retime_span(3.2, 3.6, keep) == pytest.approx((0.9, 1.3))

    words = transcribe.clean_word_times([
        {"text": " Wait", "start": 10.2, "end": 13.0, "prob": 0.9},
        {"text": " what?", "start": 13.2, "end": 13.6, "prob": 0.9},
    ])
    seg = {"id": 1, "start": 10.0, "end": 14.0, "keep": keep, "render_duration": 1.7}
    caps = run_apply(tmp_path, words, seg)
    assert [c["text"] for c in caps] == [" Wait", " what?"]
    assert caps[0]["startMs"] == 200 and caps[0]["endMs"] == 800
    assert caps[1]["startMs"] == 900


@pytest.mark.parametrize("word", [(1.90, 1.98), (0, 0.03), (3.97, 4)])
def test_short_protected_word_survives_margins_and_slivers(word):
    keep, _ = jumpcut.plan_cuts(4, [(0, 4)], [], [word])
    assert any(a <= word[0] and word[1] <= b for a, b in keep)


def ffmpeg(out, *args):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args, str(out)], check=True)


@pytest.mark.parametrize("picture", [4, 1])
def test_cut_encodes_all_frames_on_the_audio_clock(tmp_path, picture):
    from shorts_common import probe
    src, dst = tmp_path / "odd.mp4", tmp_path / "cut.mp4"
    ffmpeg(src, "-f", "lavfi", "-i", f"testsrc=size=161x91:r=10:d={picture}",
           "-f", "lavfi", "-i", "sine=d=4:r=48000", "-c:v", "libx264",
           "-pix_fmt", "yuv444p", "-c:a", "aac")
    keep = [[i * 0.3, i * 0.3 + 0.13] for i in range(12)]
    assert jumpcut.cut_clip(str(src), str(dst), keep, 10) is None
    video, audio = probe(dst)["streams"]
    assert int(video["nb_frames"]) == 16
    assert (video["width"], video["height"]) == (162, 92)
    assert float(video["duration"]) == pytest.approx(1.6, abs=0.001)
    assert float(audio["duration"]) == pytest.approx(1.56, abs=0.002)


def test_cut_keeps_delayed_audio_on_the_clip_clock(tmp_path):
    src, dst = tmp_path / "delayed.mp4", tmp_path / "cut.mp4"
    # Audio starts 2 s into the clip; a beep plays at 5.0-5.5 s on the clip clock.
    ffmpeg(src, "-f", "lavfi", "-i", "color=s=64x64:r=10:d=8", "-itsoffset", "2",
           "-f", "lavfi", "-i", "aevalsrc='if(between(t,3,3.5),sin(2*PI*440*t),0)':d=6",
           "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-c:a", "aac")
    assert jumpcut.cut_clip(str(src), str(dst), [[0, 3], [4, 8]], 10) is None
    log = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(dst), "-af",
                          "silencedetect=noise=-40dB:d=0.2", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    first_sound = float(log.split("silence_end:")[1].split()[0])
    assert first_sound == pytest.approx(4.0, abs=0.05)


def test_cut_pads_audio_that_ends_slightly_before_the_picture(tmp_path):
    from shorts_common import probe
    src, dst = tmp_path / "short_tail.mp4", tmp_path / "cut.mp4"
    # Real clips often have audio ~40 ms shorter than the video; the last range runs to the video end.
    ffmpeg(src, "-f", "lavfi", "-i", "color=s=64x64:r=10:d=4", "-f", "lavfi", "-i",
           "sine=d=3.95", "-c:v", "libx264", "-c:a", "aac")
    assert jumpcut.cut_clip(str(src), str(dst), [[0, 1], [2, 4]], 10) is None
    audio = probe(dst)["streams"][1]
    assert float(audio["duration"]) == pytest.approx(3.0, abs=0.025)


def test_failed_audio_verification_preserves_previous_clip(tmp_path):
    src, dst = tmp_path / "source.mp4", tmp_path / "cut.mp4"
    ffmpeg(src, "-f", "lavfi", "-i", "color=s=64x64:r=10:d=4", "-f", "lavfi", "-i",
           "sine=d=1", "-c:v", "libx264", "-c:a", "aac")
    dst.write_bytes(b"previous")
    assert "audio ends" in jumpcut.cut_clip(str(src), str(dst), [[0, 3.5]], 10)
    assert dst.read_bytes() == b"previous"


def test_minimum_extension_and_padding_respect_maximum():
    words = make_words(["Start.", " ".join(["word"] * 100)], start=0.2)
    start, end, first, last, _ = snap.snap_segment(words, {"start": 0.2, "end": 0.5}, 60, 5, 10)
    assert 5 <= end - start <= 10 and start <= words[first]["start"] < words[last]["end"] <= end
    single = [{"i": 0, "start": 1, "end": 10.98, "text": "long."}]
    start, end, _, _, _ = snap.snap_segment(single, {"start": 1, "end": 11}, 20, 5, 10)
    assert end - start <= 10 and start <= 1 and end >= 10.98
    with pytest.raises(ValueError, match="unsatisfiable"):
        snap.snap_segment(single, {"start": 1, "end": 8}, 20, 5, 8)
    single[0]["end"] = 1.5
    assert "unsatisfiable" in " ".join(snap.snap_segment(
        single, {"start": 1, "end": 1.5}, 1.5, 5, 10)[-1])


@pytest.mark.parametrize("language,term,removed",
                         [("en", "um", True), ("de", "er", False), ("pt", "um", False),
                          ("pl", "yyy", True), ("pl", "mhm", False), (None, "um", False)])
def test_filler_decision_matches_language_and_explicit_correction(tmp_path, language, term, removed):
    from shorts_common import WordEdits
    words = make_words([term])
    seg = {"id": 1, "start": 0, "end": 3}
    assert bool(run_apply(tmp_path, words, seg, language=language)) != removed
    correction = {"replace": {"0": "jeden"}, "delete": [0]}
    caps = run_apply(tmp_path, words, seg, edits={"1": correction}, language=language)
    assert [c["text"] for c in caps] == [" jeden"]
    assert WordEdits(correction, language).resolve(words[0])[0] == " jeden"


def test_jumpcut_cli_protects_full_corrected_word(tmp_path, monkeypatch, capsys):
    words = [{"i": 0, "start": 0, "end": 2.8, "text": " um"}]
    (tmp_path / "t").write_text(json.dumps({"words": words, "language": "en"}))
    (tmp_path / "s").write_text(json.dumps({"segments": [{"id": 1, "start": 0, "end": 4}]}))
    (tmp_path / "e").write_text(json.dumps({"1": {"replace": {"0": "one"}}}))
    (tmp_path / "clip_01.mp4").touch()
    monkeypatch.setattr(jumpcut, "video_info", lambda _: {"duration": 4, "fps": 30})
    monkeypatch.setattr(jumpcut, "detect_silences", lambda _: ([(0, 4)], -35))
    monkeypatch.setattr(sys, "argv", ["jumpcut", "--segments", str(tmp_path / "s"), "--transcript",
                                     str(tmp_path / "t"), "--clips-dir", str(tmp_path),
                                     "--edits", str(tmp_path / "e"), "--dry-run"])
    jumpcut.main()
    report = json.loads(capsys.readouterr().out)["segments"][0]
    assert report["filler_words_cut"] == 0 and report["new_duration"] >= 2.8


def test_silence_cannot_trim_words_or_bleed_into_neighbors(monkeypatch):
    words = [{"text": " finish.", "start": 1, "end": 1.5},
             {"text": " next.", "start": 1.5, "end": 2}]
    monkeypatch.setattr(snap, "detect_silences", lambda *args: [(0.6, 1.18), (1.30, 1.38)])
    start, end, _, _, notes = snap.snap_segment(words, {"start": 1, "end": 1.4}, 4, 0, 3, "file")
    assert start <= 1 and end == 1.5
    assert any("disagrees" in note for note in notes)


def test_silence_detection_uses_first_track_and_reports_failure(tmp_path):
    src = tmp_path / "tracks.mkv"
    ffmpeg(src, "-f", "lavfi", "-i", "sine=d=3", "-f", "lavfi", "-i", "anullsrc=d=3:cl=stereo",
           "-map", "0:a", "-map", "1:a", "-disposition:a:0", "0", "-disposition:a:1", "default")
    assert snap.detect_silences(str(src), 1, 2) == []
    assert snap.detect_silences(str(tmp_path / "missing"), 1, 2) is None


def test_visual_only_approval_stays_in_the_gap():
    words = make_words(["Opening."])
    assert snap.snap_segment(words, {"start": 50, "end": 55}, 60, 5, 10)[:4] == (50, 55, None, None)


def test_invalid_word_order_is_rejected_before_bisect(tmp_path):
    transcript = tmp_path / "t.json"
    for times in [[(0.1, 1.9), (0.2, 0.3)], [(0.1, 0.2), (2, 2)]]:
        transcript.write_text(json.dumps({"words": [{"start": a, "end": b, "text": " word"}
                                                  for a, b in times]}))
        with pytest.raises(SystemExit):
            snap.load_words(transcript)


def test_overlap_includes_padding_and_all_nested_approvals():
    segments = [{"id": 1, "start": 0, "end": 10, "word_start": 0, "word_end": 5},
                {"id": 2, "start": 2, "end": 3, "word_start": 1, "word_end": 2},
                {"id": 3, "start": 9.9, "end": 12, "word_start": 6, "word_end": 7}]
    warnings = snap.overlap_warnings(segments)
    assert len(warnings) == 2 and "shared words" in warnings[0] and "0.100s" in warnings[1]


def test_missing_uncut_backup_preserves_cut_and_manifest(tmp_path, monkeypatch):
    clip = tmp_path / "clip_01.mp4"
    clip.write_bytes(b"cut")
    data = {"segments": [{"id": 1, "keep": [[0, 1]], "render_duration": 1}]}
    manifest = tmp_path / "segments"
    manifest.write_text(json.dumps(data))
    monkeypatch.setattr(sys, "argv", ["jumpcut", "--segments", str(manifest), "--transcript",
                                     "unused", "--clips-dir", str(tmp_path), "--restore"])
    with pytest.raises(SystemExit):
        jumpcut.main()
    assert json.loads(manifest.read_text()) == data and clip.read_bytes() == b"cut"


def test_rerun_recovers_interrupted_manifest_write(tmp_path, monkeypatch):
    clip, backup = str(tmp_path / "live"), str(tmp_path / "original")
    Path(clip).write_bytes(b"old")
    Path(backup).write_bytes(b"uncut")
    Path(backup + ".staged.mp4").write_bytes(b"new")
    change = {"keep": [[0, 1]], "render_duration": 1}
    Path(backup + ".pending.json").write_text(json.dumps(change))
    data = {"segments": [{"id": 1}]}
    manifest = tmp_path / "manifest"
    manifest.write_text(json.dumps(data))
    with monkeypatch.context() as m:
        def interrupted(*args, **kwargs):
            raise OSError("interrupted")
        m.setattr(jumpcut, "write_json", interrupted)
        with pytest.raises(OSError):
            jumpcut.finish_change(data["segments"][0], data, manifest, clip, backup)
    data = json.loads(manifest.read_text())
    jumpcut.finish_change(data["segments"][0], data, manifest, clip, backup)
    assert Path(clip).read_bytes() == b"new" and Path(backup).read_bytes() == b"uncut"
    assert json.loads(manifest.read_text())["segments"][0]["keep"] == [[0, 1]]


def test_short_retained_captions_keep_exact_edges(tmp_path):
    words = [{"i": i, "text": " a", "start": a, "end": b}
             for i, (a, b) in enumerate([(1, 1.03), (1.03, 1.08), (1.08, 1.11)])]
    seg = {"id": 1, "start": 0, "end": 2, "keep": [[1, 1.11]]}
    caps = run_apply(tmp_path, words, seg)
    assert [(c["startMs"], c["endMs"]) for c in caps] == [(0, 30), (30, 80), (80, 110)]
    assert retime(1.11, seg["keep"])[1] is False


def test_broll_requires_surviving_speech_in_segment_order(tmp_path):
    (tmp_path / "still.png").touch()
    seg = {"id": 1, "start": 10, "end": 20, "keep": [[0, 1], [4, 10]]}
    words = {i: {"i": i, "start": t, "end": t+0.3} for i, t in enumerate([2, 11.2, 12, 15])}
    for first, last, problem in [(0, 0, "outside"), (3, 2, "reversed"), (1, 2, "no surviving")]:
        entry, error = broll.resolve_item({"file": "still.png", "from_word": first, "to_word": last},
                                          seg, words, str(tmp_path))
        assert entry is None and problem in error


def test_missing_or_quiet_observations_cannot_confirm_a_switch():
    times, scores = activity([(2, 4, 0.2), (0.3, 0.2, 4), (3, 0.2, 4), (0.3, 0.2, 4)])
    gate = [not 2.3 <= t < 5.3 for t in times]
    assert active_speaker.plan_switches(times, scores, audible=gate)[0] == [(0, 0)]
    for a, b in [(0.001, 0), (None, 4)]:
        assert active_speaker.plan_switches(*activity([(3, a, b)]))[1] == 0


def test_audio_gate_detects_quiet_windows_and_absent_audio(tmp_path):
    src = tmp_path / "sound.wav"
    ffmpeg(src, "-f", "lavfi", "-i", "sine=d=1", "-af", "adelay=1000")
    assert active_speaker.audio_gate(str(src), [0, 0.5, 1.1, 1.5]) == [False, False, True, True]
    assert active_speaker.audio_gate(str(tmp_path / "missing"), [0]) is None


def test_face_track_resets_across_shots_and_long_gaps(monkeypatch):
    import facedet
    import numpy as np
    frames = [(i/2, np.full((32, 32, 3), color, np.uint8))
              for i, color in enumerate([0]*4 + [255]*4 + [250]*4 + [245]*4)]
    class Detector:
        def detect(self, frame):
            return {0: [face(0.2)], 255: [face(0.8)], 250: [], 245: [face(0.3)]}[int(frame[0, 0, 0])]
    monkeypatch.setattr(facedet, "FaceDetector", Detector)
    monkeypatch.setattr(compute_reframe, "stream_frames", lambda *args: iter(frames))
    result = compute_reframe.reframe_faces("fixture", 1920, 1080, 8, "podcast")
    assert result["shots"] == 3 and result["layout"] == "fill" and "crop_mode" not in result
    left, right, back = result["crop_keyframes"]
    assert left["x"] < right["x"] > back["x"] and right["t"] == 2 and back["t"] == 6
    # The crop jumps at a camera cut and glides everywhere else.
    assert "cut" not in left and right["cut"] and back["cut"]


def test_crop_holds_through_a_blip_and_jumps_when_the_subject_changes_place():
    # The speaker is missed in two samples while a small face elsewhere (an inset, a
    # photo) is detected: the crop stays on the speaker.
    frames = [(i / 2, [face(0.75, size=0.05)] if i in (6, 7) else [face(0.3), face(0.75, size=0.05)])
              for i in range(24)]
    crop, keyframes = compute_reframe.follow_visible(frames, compute_reframe.cluster_speakers(frames), 1920, 1080)
    assert keyframes == [] and abs(crop["x"] + crop["w"] / 2 - 0.3 * 1920) < 2
    # The picture switches layout and the speaker is somewhere else for good: the crop
    # jumps there (a `cut` keyframe), it does not glide across the frame.
    frames = [(i / 2, [face(0.2 if i < 8 else 0.7)]) for i in range(20)]
    crop, keyframes = compute_reframe.follow_visible(frames, compute_reframe.cluster_speakers(frames), 1920, 1080)
    assert [(k["t"], k.get("cut", False)) for k in keyframes] == [(0, False), (4, True)]
    assert keyframes[0]["x"] == crop["x"] < keyframes[1]["x"]


def test_cut_time_finds_the_frame_of_a_camera_cut(tmp_path):
    clip = tmp_path / "cut.mp4"
    ffmpeg(clip, "-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=1.3",
           "-f", "lavfi", "-i", "color=c=white:s=320x180:r=30:d=1.7",
           "-filter_complex", "[0][1]concat=n=2:v=1:a=0", "-pix_fmt", "yuv420p")
    assert abs(compute_reframe.cut_time(str(clip), 1.0, 1.5) - 1.3) <= 1 / 30 + 0.002
    assert compute_reframe.cut_time(str(clip), 0.2, 0.7) == 0.7      # no cut in the window
    assert compute_reframe.cut_time(str(tmp_path / "missing.mp4"), 1.0, 1.5) == 1.5


def test_contact_sheet_crop_holds_before_a_cut_keyframe():
    import contact_sheet
    entry = {"crop": {"x": 0}, "crop_keyframes": [{"t": 0, "x": 100}, {"t": 2, "x": 300},
                                                   {"t": 2.4, "x": 900, "cut": True}, {"t": 4, "x": 900}]}
    assert contact_sheet.crop_x_at(entry, 1) == 200          # glide inside the shot
    assert contact_sheet.crop_x_at(entry, 2.2) == 300        # hold up to the cut
    assert contact_sheet.crop_x_at(entry, 2.4) == 900        # jump on the cut


def test_cursor_tracks_arrival_and_stays_there(monkeypatch):
    import numpy as np
    frames = []
    for i, x in enumerate([100, 180, 180, 180]):
        frame = np.zeros((100, 200), dtype=np.uint8)
        frame[30:40, x:x+10] = 255
        frames.append((i/2, frame))
    monkeypatch.setattr(compute_reframe, "stream_frames", lambda *args, **kwargs: iter(frames))
    positions = compute_reframe.detect_cursor_positions("fixture")
    assert all(p["x_norm"] > 0.9 for p in positions[1:]) and len(positions) == 4


def test_portrait_screen_keeps_full_image_and_invalid_zoom_fails(tmp_path, monkeypatch):
    (tmp_path / "clip_01.mp4").touch()
    output = tmp_path / "output"
    argv = ["reframe", "--clips-dir", str(tmp_path), "--output", str(output), "--content-type", "screen"]
    monkeypatch.setattr(compute_reframe, "video_info", lambda _: {"width": 1080, "height": 2400,
                                                                  "fps": 30, "duration": 1})
    monkeypatch.setattr(sys, "argv", argv)
    compute_reframe.main()
    entry = json.loads(output.read_text())["clips"]["clip_01.mp4"]
    assert entry["layout"] == "framed" and entry["crop"] == {"x": 0, "y": 0, "w": 1080, "h": 2400}
    for zoom in ("0", "nan"):
        monkeypatch.setattr(sys, "argv", [*argv, "--zoom", zoom])
        with pytest.raises(SystemExit):
            compute_reframe.main()


def test_one_crowd_frame_is_not_a_podcast(monkeypatch):
    import facedet
    class Detector:
        def detect(self, count):
            return [face(0.5)] * count
    monkeypatch.setattr(facedet, "FaceDetector", Detector)
    stats = detect_content.face_stats(enumerate([1]*15 + [15]))
    assert stats["multi_face_fraction"] == 1/16 and detect_content.classify(stats)[0] == "talking-head"


def render_caption_fixture(tmp_path, seg, captions_data):
    remotion = Path(__file__).resolve().parents[1] / "remotion"
    if not (remotion / "node_modules" / "@remotion" / "renderer").is_dir():
        pytest.skip("install Remotion dependencies to run renderer regression tests")
    clip = tmp_path / "clip_01.mp4"
    ffmpeg(clip, "-f", "lavfi", "-i", "color=black:s=90x160:r=10:d=1.5",
           "-f", "lavfi", "-i", "anullsrc=d=1.5", "-c:v", "libx264", "-c:a", "aac")
    reframe = {"source_resolution": "90x160", "layout": "fill", "fps": 10,
               "crop": {"x": 0, "y": 0, "w": 90, "h": 160}}
    for name, value in [("segments", {"segments": [seg]}), ("captions", captions_data),
                        ("reframe", {"clips": {clip.name: reframe}})]:
        (tmp_path / name).write_text(json.dumps(value))
    return subprocess.run(["node", str(remotion / "render.mjs"), "--segments", str(tmp_path / "segments"),
                           "--reframe", str(tmp_path / "reframe"), "--captions", str(tmp_path / "captions"),
                           "--clips-dir", str(tmp_path), "--output-dir", str(tmp_path),
                           "--no-hook", "--no-progress-bar", "--fps", "10", "--concurrency", "1"],
                          cwd=remotion, capture_output=True, text=True)


def test_rendered_polish_word_fits_safe_width_and_disappears_in_pause(tmp_path):
    import numpy as np
    data = {"by_segment": {"1": [{"text": " PÓŁNOCNOATŁANTYCKIEGO", "startMs": 0, "endMs": 380},
                                 {"text": " Dwa", "startMs": 1100, "endMs": 1400}]}}
    result = render_caption_fixture(tmp_path, {"id": 1, "start": 0, "end": 1.5}, data)
    assert result.returncode == 0, result.stdout + result.stderr
    def ink(time):
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(time), "-i",
                                       str(tmp_path / "short_01.mp4"), "-frames:v", "1",
                                       "-pix_fmt", "gray", "-f", "rawvideo", "-"])
        return np.where(np.frombuffer(raw, np.uint8).reshape(1920, 1080) > 85)[1]
    glyphs = ink(0.2)
    assert 80 <= glyphs.min() < glyphs.max() < 970
    assert glyphs.max() - glyphs.min() > 600
    assert not ink(0.8).size


def test_flat_captions_with_cuts_fail_before_render(tmp_path):
    seg = {"id": 1, "start": 0, "end": 3, "keep": [[0, 0.5], [2, 3]]}
    result = render_caption_fixture(tmp_path, seg, {"captions": []})
    assert result.returncode and "captions.py apply" in result.stdout


def test_unspaced_tokens_respect_page_window():
    remotion = Path(__file__).resolve().parents[1] / "remotion"
    if not shutil.which("bun") or not (remotion / "node_modules" / "remotion").is_dir():
        pytest.skip("install Bun and Remotion to exercise caption paging")
    code = """
        import {captionPages} from './src/hooks/useCaptionPages';
        const words = ['日', '本', '語'].map((text, i) => ({text, startMs:i*500,endMs:i*500+420}));
        console.log(JSON.stringify(captionPages(words, 800).map(p => p.text)));
    """
    pages = json.loads(subprocess.check_output(["bun", "-e", code], cwd=remotion, text=True))
    assert pages == ["日本", "語"]


def test_separate_face_observations_do_not_create_a_split(monkeypatch):
    frames = [(i/2, [face(0.2 if i % 2 else 0.8)]) for i in range(20)]
    monkeypatch.setattr(compute_reframe, "detect_face_shots", lambda _: [frames])
    result = compute_reframe.reframe_faces("fixture", 1920, 1080, 10, "podcast", "split")
    assert result["layout"] == "fill" and "panels" not in result


def test_explicit_split_survives_a_cut_when_both_seats_stay(monkeypatch):
    frames = [(i/2, [face(0.2), face(0.8)]) for i in range(40)]
    monkeypatch.setattr(compute_reframe, "detect_face_shots", lambda _: [frames[:20], frames[20:]])
    result = compute_reframe.reframe_faces("fixture", 1920, 1080, 20, "podcast", "split")
    assert result["layout"] == "split" and len(result["panels"]) == 2 and result["shots"] == 2
    # A seat that moves at the cut cannot share one static split: report the fallback.
    moved = frames[:20] + [(t, [face(0.2), face(0.5)]) for t, _ in frames[20:]]
    monkeypatch.setattr(compute_reframe, "detect_face_shots", lambda _: [moved[:20], moved[20:]])
    result = compute_reframe.reframe_faces("fixture", 1920, 1080, 20, "podcast", "split")
    assert result["layout"] == "fill" and "split layout unavailable" in result["note"]


def test_cut_preflights_later_input_before_touching_first(tmp_path, monkeypatch):
    src = tmp_path / "clip_01.mp4"
    ffmpeg(src, "-f", "lavfi", "-i", "color=s=64x64:r=10:d=3", "-f", "lavfi", "-i",
           "sine=d=3", "-c:v", "libx264", "-c:a", "aac")
    original = src.read_bytes()
    data = {"segments": [{"id": i, "start": 0, "end": 3} for i in (1, 2)]}
    manifest = tmp_path / "segments"
    manifest.write_text(json.dumps(data))
    transcript = tmp_path / "words"
    transcript.write_text(json.dumps({"language": "en", "words": [
        {"i": 0, "start": 1, "end": 2, "text": "um"}]}))
    monkeypatch.setattr(sys, "argv", ["jumpcut", "--segments", str(manifest), "--transcript",
                                     str(transcript), "--clips-dir", str(tmp_path)])
    with pytest.raises(SystemExit):
        jumpcut.main()
    assert json.loads(manifest.read_text()) == data and src.read_bytes() == original
    assert not (tmp_path / "uncut").exists()
