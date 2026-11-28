"""Tests for transcribe.py: word-time cleanup, the audio clock, backend choice and caching.

No Whisper model is needed. The audio-clock test needs FFmpeg.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import transcribe  # noqa: E402


def w(text, start, end):
    return {"text": " " + text, "start": start, "end": end, "prob": 0.9}


def assert_invariants(words, duration=None):
    for i, word in enumerate(words):
        assert word["i"] == i
        assert 0 <= word["start"] < word["end"]
        if duration:
            assert word["end"] <= duration
        if i:
            assert words[i - 1]["end"] <= word["start"]


# --- clean_word_times -------------------------------------------------------------

def test_overlap_is_resolved_so_ends_are_sorted():
    words = transcribe.clean_word_times([w("long", 0.1, 1.9), w("short", 0.2, 0.3)])
    assert [(x["start"], x["end"]) for x in words] == [(0.1, 0.2), (0.2, 0.3)]
    assert_invariants(words)


def test_same_start_keeps_token_order():
    words = transcribe.clean_word_times([w("a", 1.0, 1.5), w("b", 1.0, 1.2), w("c", 1.0, 1.0)])
    assert [x["text"] for x in words] == [" a", " b", " c"]
    assert_invariants(words)


def test_words_after_the_end_of_the_media_are_dropped():
    words = transcribe.clean_word_times(
        [w("last", 1.5, 1.9), w("ghost", 2.1, 2.4), w("edge", 2.0, 2.0)], duration=2.0)
    assert [x["text"] for x in words] == [" last"]
    assert_invariants(words, duration=2.0)


def test_word_running_past_the_end_is_clamped():
    words = transcribe.clean_word_times([w("tail", 1.8, 2.5)], duration=2.0)
    assert (words[0]["start"], words[0]["end"]) == (1.8, 2.0)


def test_word_clamped_to_fractional_millisecond_end_can_be_snapped():
    import snap_boundaries

    duration = 2.0006
    words = transcribe.clean_word_times([w("end.", 1.9, 2.05)], duration=duration)
    assert_invariants(words, duration=duration)
    start, end, first, last, _ = snap_boundaries.snap_segment(
        words, {"start": 1.8, "end": duration}, duration, 0, 10)
    assert (first, last) == (0, 0) and end <= duration


def test_messy_input_always_satisfies_the_invariants():
    import random

    rng = random.Random(7)
    for _ in range(200):
        raw = []
        for k in range(rng.randint(1, 30)):
            start = round(rng.uniform(-0.5, 12), 3)
            raw.append(w(str(k), start, round(start + rng.uniform(-0.3, 2.0), 3)))
        assert_invariants(transcribe.clean_word_times(raw, duration=10.0), duration=10.0)


# --- Audio clock ---------------------------------------------------------------------

@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_audio_that_starts_late_stays_on_the_source_clock(tmp_path):
    """A tone that is audible 1.5 s into the file must be 1.5 s into the WAV."""
    tone = tmp_path / "tone.wav"
    video = tmp_path / "late_audio.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "sine=frequency=1000:sample_rate=48000:duration=2,volume='if(lt(t,0.5),0,1)':eval=frame",
                    str(tone)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=black:s=64x64:r=25:d=4",
                    "-itsoffset", "1.0", "-i", str(tone),
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", str(video)], check=True)

    wav = tmp_path / "audio.wav"
    transcribe.extract_audio(str(video), str(wav))
    audio = transcribe.load_audio(str(wav))
    first_loud = int((abs(audio) > 0.1).argmax()) / transcribe.SAMPLE_RATE
    assert first_loud == pytest.approx(1.5, abs=0.03)


# --- Backend choice and cache ---------------------------------------------------------

def test_mlx_is_not_chosen_off_apple_silicon(monkeypatch):
    monkeypatch.setattr(transcribe, "is_apple_silicon", lambda: False)
    monkeypatch.setattr(transcribe, "pick_device", lambda d: ("cpu", "no CUDA device visible"))
    assert transcribe.pick_backend("auto", "large-v3-turbo")[0] == "cpu"
    with pytest.raises(SystemExit):
        transcribe.pick_backend("mlx", "large-v3-turbo")


def test_unknown_model_on_apple_silicon_uses_the_cpu(monkeypatch):
    monkeypatch.setattr(transcribe, "is_apple_silicon", lambda: True)
    device, note = transcribe.pick_backend("auto", "my-custom-ct2-model")
    assert device == "cpu" and note


def run_main(monkeypatch, tmp_path, argv, fake):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"not really a video")
    monkeypatch.setattr(transcribe, "run_whisper", fake)
    monkeypatch.setattr(transcribe, "extract_audio", lambda v, a: open(a, "wb").close())
    monkeypatch.setattr(transcribe, "probe", lambda p: {"streams": [{"codec_type": "audio"}]})
    monkeypatch.setattr(transcribe, "media_duration", lambda p: 30.0)
    out = tmp_path / "work" / "transcript.json"
    monkeypatch.setattr(sys, "argv", ["transcribe.py", str(video), "--output", str(out), *argv])
    transcribe.main()
    return json.loads(out.read_text())


def test_failed_gpu_run_falls_back_to_cpu_and_is_recorded(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(transcribe, "pick_backend", lambda d, m: ("mlx", "MLX"))
    calls = []

    def fake(audio_path, model, device, compute_type, **kwargs):
        calls.append(device)
        if device == "mlx":
            raise RuntimeError("Metal unavailable")
        return [w("hello.", 1.0, 1.4)], transcribe.TranscriptInfo("en", 0.97)

    data = run_main(monkeypatch, tmp_path, [], fake)
    assert calls == ["mlx", "cpu"]
    assert data["device"] == "cpu" and data["options"]["device"] == "cpu"
    summary = json.loads(capsys.readouterr().out)
    assert "Metal unavailable" in summary["note"]
    assert summary["language_probability"] == 0.97

    # The next auto run resolves to MLX again, so the CPU result is not reused.
    calls.clear()
    run_main(monkeypatch, tmp_path, [], fake)
    assert calls == ["mlx", "cpu"]


def test_cache_key_includes_backend_and_decoding_mode(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(transcribe, "pick_backend", lambda d, m: ("cuda", "CUDA"))
    calls = []

    def fake(*args, **kwargs):
        calls.append(1)
        return [w("hello.", 1.0, 1.4)], transcribe.TranscriptInfo("en", 0.9)

    run_main(monkeypatch, tmp_path, [], fake)
    run_main(monkeypatch, tmp_path, [], fake)
    assert len(calls) == 1
    run_main(monkeypatch, tmp_path, ["--batch-size", "8"], fake)
    assert len(calls) == 2
    run_main(monkeypatch, tmp_path, ["--batch-size", "8", "--compute-type", "int8_float16"], fake)
    assert len(calls) == 3
