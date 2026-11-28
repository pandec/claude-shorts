#!/usr/bin/env python3
"""Transcribe a video with Whisper (word-level timestamps).

Backends:
  mlx          MLX Whisper on the Apple Silicon GPU (the default on Apple Silicon
               Macs when mlx-whisper is installed)
  cuda / cpu   faster-whisper (CTranslate2) on an NVIDIA GPU or the CPU
  mps          faster-whisper on CTranslate2's experimental Apple GPU backend
               (opt-in only)

With --device auto, a failed GPU run is retried on the CPU.

Writes two files:

  transcript.json  Machine-readable. Flat `words[]` (with a stable index `i`)
                   and `sentences[]`. Used by snap_boundaries.py / captions.py.
  transcript.txt   Compact reading view, one sentence per line:
                       [262.4-268.9] Nobody talks about this.
                   This is the file Claude reads to pick segments. A one-hour
                   video is roughly 25k tokens, versus several MB of JSON.

Word times are seconds on the source media clock (the clock `ffmpeg -ss` uses),
also when the audio stream starts later than the video.

Results are cached: re-running on the same file, model, backend and options
reuses the transcript unless --force is given.

Usage:
    python3 transcribe.py INPUT --output WORK/transcript.json
    python3 transcribe.py INPUT --output WORK/transcript.json --model large-v3
    python3 transcribe.py INPUT --output WORK/transcript.json --language en \
        --initial-prompt "Names: Remotion, Omarchy, Hyprland"
"""
import argparse
import importlib.util
import json
import math
import os
import platform
import re
import subprocess
import sys
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cuda_libs  # noqa: E402
from shorts_common import fail, media_duration, probe, read_json, write_json  # noqa: E402

SENTENCE_END = re.compile(r"[.?!…。？！][\"'”’)\]]*$")
MAX_SENTENCE_WORDS = 45
MAX_SENTENCE_GAP = 1.2  # seconds of silence that force a line break
MIN_WORD_MS = 50        # length given to a word that Whisper reports as empty
SAMPLE_RATE = 16000

# faster-whisper model names -> MLX conversions on Hugging Face. A name that
# contains "/" is used as a repository as it is.
MLX_MODELS = {
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "turbo": "mlx-community/whisper-large-v3-turbo",
    "distil-large-v3": "mlx-community/distil-whisper-large-v3",
    **{name: f"mlx-community/whisper-{name}-mlx" for name in (
        "tiny", "tiny.en", "base", "base.en", "small", "small.en",
        "medium", "medium.en", "large-v2", "large-v3")},
}


def fingerprint(path):
    st = os.stat(path)
    return {"path": os.path.abspath(path), "size": st.st_size, "mtime": int(st.st_mtime)}


# --- Device ------------------------------------------------------------------

def is_apple_silicon():
    return sys.platform == "darwin" and platform.machine() == "arm64"


def mlx_model(model):
    return model if "/" in model else MLX_MODELS.get(model)


def default_cpu_threads():
    # faster-whisper uses 4 threads by default. More help up to about 12: on an
    # M5 Pro (6 performance + 12 efficiency cores) 12 threads ran large-v3-turbo
    # 1.9x faster than 4, and 18 were slower than 12.
    return max(1, min(os.cpu_count() or 4, 12))


def pick_device(requested):
    """Resolve a faster-whisper device: 'auto' becomes cuda or cpu.

    Returns (device, note).
    """
    if requested in ("cpu", "mps"):
        return requested, f"{requested} requested"
    try:
        import ctranslate2
        gpu_count = ctranslate2.get_cuda_device_count()
    except Exception as e:  # noqa: BLE001 - driver problems surface in many forms
        gpu_count, err = 0, str(e)
    else:
        err = "no CUDA device visible"

    if gpu_count < 1:
        if requested == "cuda":
            fail(f"--device cuda requested but unavailable: {err}")
        return "cpu", err

    ok, missing, pip = cuda_libs.preload()
    if not ok:
        note = (f"GPU found but CUDA libraries are missing ({', '.join(missing)}). "
                f"Install into the venv with: pip install {' '.join(repr(p) for p in pip)} "
                "(or system-wide, e.g. on Arch: sudo pacman -S cuda). Falling back to CPU.")
        if requested == "cuda":
            fail(note)
        return "cpu", note
    return "cuda", "CUDA"


def pick_backend(requested, model):
    """Resolve --device to (device, note). 'mlx' means MLX Whisper; every other
    device runs faster-whisper."""
    if requested in ("auto", "mlx"):
        problem = None
        if not is_apple_silicon():
            problem = "MLX needs an Apple Silicon Mac"
        elif importlib.util.find_spec("mlx_whisper") is None:
            problem = "mlx-whisper is not installed (re-run setup.sh)"
        elif not mlx_model(model):
            problem = f"no MLX conversion known for model {model!r}"
        if problem is None:
            return "mlx", "MLX"
        if requested == "mlx":
            fail(f"--device mlx requested but unavailable: {problem}")
        if is_apple_silicon():
            return "cpu", f"{problem}; using the CPU"
    return pick_device(requested)


# --- Transcription -----------------------------------------------------------

def extract_audio(video_path, audio_path):
    """Extract the first audio stream (0:a:0) as 16 kHz mono WAV on the source
    media clock.

    `aresample=async=1:first_pts=0` pads silence before an audio stream that
    starts after the start of the file, and fills timestamp gaps. Sample n of
    the WAV is then at n / 16000 s on the same clock as `ffmpeg -ss`, which
    extract_clips.sh uses to cut the clips.
    """
    result = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", video_path, "-map", "0:a:0", "-vn",
         "-af", "aresample=async=1:first_pts=0",
         "-acodec", "pcm_s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", audio_path],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        fail(f"Audio extraction failed: {result.stderr[-400:]}")


def load_audio(audio_path):
    """Read the 16 kHz mono 16-bit WAV as float32 samples in [-1, 1).

    Passing samples (not a path) keeps faster-whisper from decoding with PyAV.
    """
    import numpy as np

    with wave.open(audio_path, "rb") as f:
        frames = f.readframes(f.getnframes())
    return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0


class TranscriptInfo:
    def __init__(self, language, language_probability):
        self.language = language
        self.language_probability = language_probability


def _word(text, start, end, prob):
    return {"text": text, "start": round(float(start), 3), "end": round(float(end), 3),
            "prob": round(float(prob), 2)}


def run_faster_whisper(audio, model_size, device, compute_type, language, initial_prompt,
                       batch_size, cpu_threads):
    from faster_whisper import BatchedInferencePipeline, WhisperModel

    model = WhisperModel(model_size, device=device, compute_type=compute_type,
                         cpu_threads=cpu_threads if device == "cpu" else 0)
    options = dict(
        language=language,
        beam_size=5,
        word_timestamps=True,
        initial_prompt=initial_prompt,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=500, speech_pad_ms=200),
    )
    if batch_size and batch_size > 1:
        segments_iter, info = BatchedInferencePipeline(model=model).transcribe(
            audio, batch_size=batch_size, **options)
    else:
        # Not conditioning on previous text prevents a hallucinated or repeated
        # line from snowballing through the rest of a long recording.
        segments_iter, info = model.transcribe(
            audio, condition_on_previous_text=False, **options)

    words = [_word(w.word, w.start, w.end, w.probability)
             for segment in segments_iter for w in segment.words or [] if w.word.strip()]
    return words, TranscriptInfo(info.language, float(info.language_probability))


def mlx_detect_language(audio, repo):
    """Detect the language from the first 30 s, as mlx_whisper does, but keep the
    probability. Returns (language, probability) or (None, None)."""
    try:
        import mlx.core as mx
        from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim
        from mlx_whisper.transcribe import ModelHolder

        model = ModelHolder.get_model(repo, mx.float16)  # cached for transcribe()
        if not model.is_multilingual:
            return "en", 1.0
        mel = log_mel_spectrogram(audio[:N_SAMPLES], n_mels=model.dims.n_mels, padding=N_SAMPLES)
        _, probs = model.detect_language(pad_or_trim(mel, N_FRAMES, axis=-2).astype(mx.float16))
        language = max(probs, key=probs.get)
        return language, float(probs[language])
    except Exception:  # noqa: BLE001 - internal API; mlx_whisper detects by itself then
        return None, None


def run_mlx(audio, model_size, language, initial_prompt):
    """MLX Whisper. It has no VAD and no beam search; on silence and noise test
    audio it produced no extra words without them."""
    import mlx_whisper

    repo = mlx_model(model_size)
    probability = 1.0 if language else None
    if not language:
        language, probability = mlx_detect_language(audio, repo)
    result = mlx_whisper.transcribe(
        audio, path_or_hf_repo=repo, language=language, initial_prompt=initial_prompt,
        word_timestamps=True, condition_on_previous_text=False, verbose=None)
    words = [_word(w["word"], w["start"], w["end"], w.get("probability", 0))
             for segment in result.get("segments", []) for w in segment.get("words", [])
             if w["word"].strip()]
    return words, TranscriptInfo(result.get("language") or language, probability)


def run_whisper(audio_path, model_size, device, compute_type, language=None,
                initial_prompt=None, batch_size=0, cpu_threads=None):
    """Transcribe the WAV. Returns (words, info) where words is a list of
    {text, start, end, prob}; `text` keeps Whisper's leading space, and info has
    `language` and `language_probability` (None if unknown)."""
    audio = load_audio(audio_path)
    if device == "mlx":
        return run_mlx(audio, model_size, language, initial_prompt)
    return run_faster_whisper(audio, model_size, device, compute_type, language,
                              initial_prompt, batch_size, cpu_threads or default_cpu_threads())


# --- Output shaping ----------------------------------------------------------

def clean_word_times(words, duration=None):
    """Put word timings in order and make them safe for binary search.

    Afterwards, for consecutive words a, b: 0 <= a.start < a.end <= b.start,
    and every end is <= duration when it is known. Words keep their token order
    when they start at the same time. An overlap is resolved by ending the
    earlier word where the later one starts; words that start at or after the
    end of the media are dropped. Indices `i` are assigned last.
    """
    # Round down: an end past the media duration makes the word unselectable.
    limit = math.floor(duration * 1000) if duration else None
    out = []
    for w in sorted(words, key=lambda w: w["start"]):  # stable: ties keep token order
        start = max(0, int(round(w["start"] * 1000)))
        end = int(round(w["end"] * 1000))
        if out and start < out[-1]["_end"]:
            prev = out[-1]
            if start > prev["_start"]:
                prev["_end"] = start
            else:  # same start: give the earlier word a minimal length first
                prev["_end"] = min(prev["_end"], prev["_start"] + MIN_WORD_MS)
                start = prev["_end"]
        if end <= start:
            end = start + MIN_WORD_MS
        if limit is not None:
            end = min(end, limit)
            if start >= end:
                continue
        out.append({**w, "_start": start, "_end": end})

    for i, w in enumerate(out):
        w["start"], w["end"] = w.pop("_start") / 1000, w.pop("_end") / 1000
        w["i"] = i
    for a, b in zip(out, out[1:]):
        assert 0 <= a["start"] < a["end"] <= b["start"] < b["end"], (a, b)
    return out


def build_sentences(words):
    """Group words into sentence-ish lines for the reading view."""
    sentences = []
    current = []

    def flush():
        if not current:
            return
        text = "".join(w["text"] for w in current).strip()
        sentences.append({
            "start": current[0]["start"],
            "end": current[-1]["end"],
            "first_word": current[0]["i"],
            "last_word": current[-1]["i"],
            "text": text,
        })
        current.clear()

    for idx, word in enumerate(words):
        if current and word["start"] - current[-1]["end"] > MAX_SENTENCE_GAP:
            flush()
        current.append(word)
        ends_sentence = bool(SENTENCE_END.search(word["text"].strip()))
        nxt = words[idx + 1] if idx + 1 < len(words) else None
        if ends_sentence or len(current) >= MAX_SENTENCE_WORDS or nxt is None:
            flush()
    return sentences


def render_reading_view(meta, sentences):
    lines = [
        f"# Transcript: {os.path.basename(meta['source']['path'])}",
        f"# duration={meta['duration']}s language={meta['language']} "
        f"words={meta['word_count']} model={meta['model']}",
        "# Format: [start-end] sentence   (times in seconds from the start of the source video)",
        "# A blank line marks a pause longer than 2 seconds.",
        "",
    ]
    prev_end = None
    for s in sentences:
        if prev_end is not None and s["start"] - prev_end > 2.0:
            lines.append("")
        lines.append(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}")
        prev_end = s["end"]
    return "\n".join(lines) + "\n"


def build_output(words, source, duration, language, language_probability, model,
                 device, compute_type, elapsed):
    words = clean_word_times(words, duration)
    sentences = build_sentences(words)
    return {
        "version": 2,
        "source": source,
        "language": language,
        "language_probability": language_probability,
        "duration": round(duration, 2),
        "word_count": len(words),
        "model": model,
        "device": device,
        "compute_type": compute_type,
        "transcription_time_sec": round(elapsed, 1),
        "sentences": sentences,
        "words": words,
    }


def summary(output, out_path, txt_path, cached, note=""):
    elapsed = output.get("transcription_time_sec") or 0
    data = {
        "action": "transcribe",
        "cached": cached,
        "output": out_path,
        "reading_view": txt_path,
        "language": output["language"],
        "language_probability": output.get("language_probability"),
        "duration": output["duration"],
        "word_count": output["word_count"],
        "sentence_count": len(output["sentences"]),
        "model": output["model"],
        "device": output["device"],
        "transcription_time_sec": elapsed,
        "realtime_factor": round(output["duration"] / elapsed, 1) if elapsed else None,
    }
    if note:
        data["note"] = note
    print(json.dumps(data, indent=2))


def cache_options(args, device, compute_type):
    """Everything besides the source and model that changes the transcript."""
    return {
        "language": args.language,
        "initial_prompt": args.initial_prompt,
        "device": device,
        "compute_type": compute_type,
        # Batched and sequential decoding are different inference paths.
        "batch_size": args.batch_size if device != "mlx" and args.batch_size > 1 else 0,
    }


def default_compute_type(device):
    if device == "cpu":
        return "int8"
    return "float16"  # cuda, mps (which maps int8_float16 to float16), mlx


def main():
    parser = argparse.ArgumentParser(description="Transcribe video with Whisper")
    parser.add_argument("input", help="Input video or audio file")
    parser.add_argument("--output", required=True, help="Output JSON path (transcript.json)")
    parser.add_argument("--model", default="large-v3-turbo",
                        help="Whisper model (default: large-v3-turbo; large-v3 for max accuracy, "
                             "small for low VRAM)")
    parser.add_argument("--language", default=None,
                        help="Language code (e.g. en). Default: auto-detect")
    parser.add_argument("--initial-prompt", default=None,
                        help="Spelling hints: names, jargon, product names in the video")
    parser.add_argument("--device", default="auto", choices=["auto", "mlx", "cuda", "mps", "cpu"],
                        help="auto: MLX on Apple Silicon, else CUDA if usable, else CPU")
    parser.add_argument("--compute-type", default="auto",
                        choices=["auto", "float16", "int8_float16", "int8", "float32"],
                        help="faster-whisper only (MLX always uses float16)")
    parser.add_argument("--batch-size", type=int, default=0,
                        help="Batched inference (e.g. 8) for faster CUDA transcription. "
                             "Default 0 = sequential")
    parser.add_argument("--cpu-threads", type=int, default=0,
                        help=f"CPU threads (default: {default_cpu_threads()} on this machine)")
    parser.add_argument("--force", action="store_true", help="Ignore cached transcript")
    args = parser.parse_args()

    if not os.path.isfile(args.input):
        fail(f"Input file not found: {args.input}")

    out_path = os.path.abspath(args.output)
    txt_path = os.path.splitext(out_path)[0] + ".txt"
    source = fingerprint(args.input)

    device, device_note = pick_backend(args.device, args.model)
    compute_type = args.compute_type
    if compute_type == "auto" or device == "mlx":
        compute_type = default_compute_type(device)
    options = cache_options(args, device, compute_type)

    # Cache hit?
    if not args.force and os.path.isfile(out_path):
        try:
            cached = read_json(out_path)
        except (OSError, json.JSONDecodeError):
            cached = None
        if (cached and cached.get("version") == 2 and cached.get("source") == source
                and cached.get("model") == args.model and cached.get("words")
                and cached.get("options", {}) == options):
            if not os.path.isfile(txt_path):
                with open(txt_path, "w", encoding="utf-8") as f:
                    f.write(render_reading_view(cached, cached["sentences"]))
            summary(cached, out_path, txt_path, cached=True)
            return

    info = probe(args.input)
    if not info or not any(s.get("codec_type") == "audio" for s in info.get("streams", [])):
        fail("Input has no audio stream — nothing to transcribe")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    # Keep the WAV next to the output rather than in /tmp (tmpfs on many distros).
    audio_path = os.path.splitext(out_path)[0] + ".audio.wav"

    def transcribe_on(dev, ctype):
        return run_whisper(audio_path, args.model, dev, ctype, language=args.language,
                           initial_prompt=args.initial_prompt, batch_size=args.batch_size,
                           cpu_threads=args.cpu_threads or None)

    start_time = time.time()
    extract_audio(args.input, audio_path)
    try:
        try:
            words, whisper_info = transcribe_on(device, compute_type)
        except Exception as e:  # noqa: BLE001
            if device == "cpu" or args.device != "auto":
                fail(f"Transcription failed: {type(e).__name__}: {e}",
                     hint="If the model could not be downloaded, check network access to "
                          "huggingface.co. If memory ran out, try --model small.")
            device_note = f"{device} transcription failed ({type(e).__name__}: {e}); retried on CPU"
            device, compute_type = "cpu", "int8"
            words, whisper_info = transcribe_on(device, compute_type)
    finally:
        if os.path.exists(audio_path):
            os.unlink(audio_path)
    elapsed = time.time() - start_time

    if not words:
        fail("No speech detected in the input")

    probability = whisper_info.language_probability
    output = build_output(
        words, source, media_duration(args.input), whisper_info.language,
        None if probability is None else round(float(probability), 3),
        args.model, device, compute_type, elapsed)

    # Record what actually ran, so a fallback result is not reused for a
    # later run that resolves to another backend.
    output["options"] = cache_options(args, device, compute_type)
    write_json(out_path, output)
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(render_reading_view(output, output["sentences"]))

    summary(output, out_path, txt_path, cached=False,
            note=device_note if device == "cpu" and args.device == "auto" else "")


if __name__ == "__main__":
    main()
