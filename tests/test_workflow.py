"""Tests for the workflow helpers: candidates, replay leads, review page, py.sh.

Standard library only; validate.sh is tested when FFmpeg is installed.
"""
import csv
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import candidates  # noqa: E402
import review_page  # noqa: E402
import youtube_leads  # noqa: E402


def make_transcript(sentences, start=1.0, word=0.3, gap=0.1, pause_before=None):
    """transcript.json-shaped dict from sentence strings."""
    words, sents, t = [], [], start
    for s_idx, sentence in enumerate(sentences):
        if pause_before and s_idx in pause_before:
            t += pause_before[s_idx]
        first = len(words)
        for token in sentence.split():
            words.append({"i": len(words), "text": " " + token, "start": round(t, 3),
                          "end": round(t + word, 3), "prob": 0.95})
            t += word + gap
        sents.append({"start": words[first]["start"], "end": words[-1]["end"],
                      "first_word": first, "last_word": len(words) - 1, "text": sentence})
    return {"version": 2, "language": "en", "model": "test", "duration": round(t + 1, 2),
            "sentences": sents, "words": words}


SENTENCES = [
    "So today I want to talk about scaling.",    # s0  1.0-4.1
    "Nobody tells you the hidden cost.",         # s1
    "We lost forty percent of our users.",       # s2
    "Here is what fixed it.",                    # s3
    "Ship less and measure more.",               # s4
]
SCORES = {"hook": 90, "coherence": 80, "emotion": 70, "value": 80, "payoff": 90}


def run_cli(module, *argv):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, module), *argv],
                          capture_output=True, text=True)


# --- candidates.py ------------------------------------------------------------

def resolve(tmp_path, cands, *extra, transcript=None):
    transcript = transcript or make_transcript(SENTENCES)
    (tmp_path / "transcript.json").write_text(json.dumps(transcript))
    path = tmp_path / "candidates.json"
    path.write_text(json.dumps({"candidates": cands}))
    proc = run_cli("candidates.py", "resolve", "--candidates", str(path),
                   "--transcript", str(tmp_path / "transcript.json"), *extra)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    return json.loads(path.read_text()), json.loads(proc.stdout), transcript


def test_resolve_adds_exact_opener_payoff_and_score(tmp_path):
    t = make_transcript(SENTENCES)
    s1, s3 = t["sentences"][1], t["sentences"][3]
    data, summary, _ = resolve(tmp_path, [
        {"id": "c01", "start": s1["start"], "end": s3["end"], "scores": SCORES, "reason": "x"}])
    c = data["candidates"][0]
    assert c["score"] == round(90 * .3 + 80 * .25 + 70 * .2 + 80 * .15 + 90 * .1)
    assert c["opener"] == {"sentence": 1, "words": [s1["first_word"], s1["last_word"]],
                           "start": s1["start"], "text": SENTENCES[1]}
    assert c["payoff"]["sentence"] == 3 and c["payoff"]["text"] == SENTENCES[3]
    assert c["word_range"] == [s1["first_word"], s3["last_word"]]
    assert c["status"] == "candidate" and c["rank"] == 1 and c["reason"] == "x"
    assert summary["candidates"][0]["opener"].startswith(f"s1 w{s1['first_word']}: Nobody")
    assert data["transcript"]["sentence_count"] == len(SENTENCES)


def test_resolve_marks_overlapping_lower_score_as_duplicate(tmp_path):
    t = make_transcript(SENTENCES)
    s = t["sentences"]
    weak = dict(SCORES, hook=60)
    data, summary, _ = resolve(tmp_path, [
        {"id": "c01", "start": s[1]["start"], "end": s[3]["end"], "scores": weak},
        {"id": "c02", "start": s[2]["start"], "end": s[4]["end"], "scores": SCORES},
        {"id": "c03", "start": s[0]["start"], "end": s[0]["end"], "scores": {k: 30 for k in SCORES}},
    ], "--clip-length", "1-60")
    by_id = {c["id"]: c for c in data["candidates"]}
    assert by_id["c02"]["status"] == "candidate" and by_id["c02"]["rank"] == 1
    assert by_id["c01"]["status"] == "duplicate" and by_id["c01"]["duplicate_of"] == "c02"
    assert by_id["c03"]["status"] == "below_threshold"
    assert "rank" not in by_id["c01"]
    assert summary["presented"] == 1 and summary["duplicates"] == 1


def test_resolve_flags_mid_sentence_edges_length_and_assigns_ids(tmp_path):
    t = make_transcript(SENTENCES)
    s2 = t["sentences"][2]
    data, _, _ = resolve(tmp_path, [
        {"id": "c01", "start": s2["start"] + 1.0, "end": s2["end"] - 1.0, "scores": SCORES},
        {"start": t["sentences"][4]["start"], "end": t["sentences"][4]["end"], "score": 70},
    ], "--clip-length", "15-35")
    by_id = {c["id"]: c for c in data["candidates"]}
    assert {"starts mid-sentence", "ends mid-sentence"} <= set(by_id["c01"]["flags"])
    assert any("shorter than 15-35" in f for f in by_id["c01"]["flags"])
    assert by_id["c02"]["score"] == 70  # given directly, kept
    assert data["clip_length"] == "15-35"


def test_resolve_rejects_duplicate_ids(tmp_path):
    (tmp_path / "transcript.json").write_text(json.dumps(make_transcript(SENTENCES)))
    path = tmp_path / "candidates.json"
    path.write_text(json.dumps({"candidates": [{"id": "c01", "start": 1, "end": 5},
                                               {"id": "c01", "start": 6, "end": 9}]}))
    proc = run_cli("candidates.py", "resolve", "--candidates", str(path),
                   "--transcript", str(tmp_path / "transcript.json"))
    assert proc.returncode != 0 and "duplicate id c01" in proc.stderr


def test_resolve_includes_short_words_at_both_edges(tmp_path):
    words = [{"i": i, "text": text, "start": a, "end": b, "prob": 0.9} for i, (text, a, b) in
             enumerate([(" I", 1.0, 1.03), (" know.", 1.03, 1.5), (" Yes", 2.0, 2.4), (" ok.", 2.4, 2.43)])]
    sents = [{"start": 1.0, "end": 1.5, "first_word": 0, "last_word": 1, "text": "I know."},
             {"start": 2.0, "end": 2.43, "first_word": 2, "last_word": 3, "text": "Yes ok."}]
    transcript = {"language": "en", "sentences": sents, "words": words}
    data, _, _ = resolve(tmp_path, [{"id": "c01", "start": 1.0, "end": 2.43, "score": 70}],
                         "--clip-length", "1-60", transcript=transcript)
    c = data["candidates"][0]
    assert c["word_range"] == [0, 3]
    assert (c["opener"]["text"], c["payoff"]["text"]) == ("I know.", "Yes ok.")


def test_resolve_again_after_moving_into_silence_drops_old_evidence(tmp_path):
    t = make_transcript(SENTENCES, pause_before={4: 10})
    s3, s4 = t["sentences"][3], t["sentences"][4]
    cand = {"id": "c01", "start": s3["start"], "end": s3["end"], "scores": SCORES}
    data, _, _ = resolve(tmp_path, [cand], "--clip-length", "1-60", transcript=t)
    assert data["candidates"][0]["opener"]
    moved = dict(data["candidates"][0], start=s3["end"] + 1, end=s4["start"] - 1)
    data, summary, _ = resolve(tmp_path, [moved], "--clip-length", "1-60", transcript=t)
    c = data["candidates"][0]
    assert not {"word_range", "opener", "payoff"} & set(c)
    assert "no transcript words in range" in c["flags"] and "opener" not in summary["candidates"][0]


def test_parse_length():
    assert candidates.parse_length("15–35 s") == (15.0, 35.0)
    with pytest.raises(ValueError):
        candidates.parse_length("60-20")


def test_final_reports_opener_payoff_and_length(tmp_path):
    segs = {"segments": [{"id": 1, "start": 10.0, "end": 50.0, "render_duration": 38.2,
                          "hook_line1": "Hook"}, {"id": 2, "start": 0, "end": 20}]}
    caps = {"version": 2, "by_segment": {"1": [{"text": " " + w} for w in
                                               "Nobody tells you this. It costs money. Ship less.".split()]}}
    (tmp_path / "s.json").write_text(json.dumps(segs))
    (tmp_path / "c.json").write_text(json.dumps(caps))
    proc = run_cli("candidates.py", "final", "--segments", str(tmp_path / "s.json"),
                   "--captions", str(tmp_path / "c.json"), "--clip-length", "15-35")
    out = json.loads(proc.stdout)["segments"]
    assert out[0]["opener"] == "Nobody tells you this." and out[0]["payoff"] == "Ship less."
    assert any("38.2" in f for f in out[0]["flags"])
    assert "no captions for this segment" in out[1]["flags"]


def test_final_keeps_unspaced_japanese_sentences_apart(tmp_path):
    segs = {"segments": [{"id": 1, "start": 0, "end": 20}]}
    caps = {"by_segment": {"1": [{"text": t} for t in ["最初", "です。", "最後", "です。"]]}}
    (tmp_path / "s.json").write_text(json.dumps(segs))
    (tmp_path / "c.json").write_text(json.dumps(caps))
    proc = run_cli("candidates.py", "final", "--segments", str(tmp_path / "s.json"),
                   "--captions", str(tmp_path / "c.json"))
    out = json.loads(proc.stdout)["segments"][0]
    assert (out["opener"], out["payoff"]) == ("最初です。", "最後です。")


# --- youtube_leads.py -----------------------------------------------------------

def leads_for(tmp_path, info, transcript=None):
    transcript = transcript or make_transcript(SENTENCES)
    (tmp_path / "transcript.json").write_text(json.dumps(transcript))
    info_path = tmp_path / "info.json"
    info_path.write_text(info if isinstance(info, str) else json.dumps(info))
    proc = run_cli("youtube_leads.py", "--work", str(tmp_path), "--info-json", str(info_path))
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout), (tmp_path / "moment_leads.txt").read_text()


def heatmap(duration, peaks, step=2.0):
    bins, t = [], 0.0
    while t < duration:
        bins.append({"start_time": t, "end_time": t + step, "value": peaks.get(t, 0.1)})
        t += step
    return bins


def test_leads_map_peaks_to_sentences_and_skip_intro(tmp_path):
    t = make_transcript(SENTENCES)
    info = {"id": "abc", "duration": t["duration"],
            "heatmap": heatmap(t["duration"], {0.0: 1.0, 4.0: 1.0, 10.0: 0.9})}
    result, text = leads_for(tmp_path, info, t)
    assert result["leads"] >= 1
    first = text.splitlines()[5]
    assert first.startswith("[10.0-12.0]") and "replay 0.90" in first
    assert "s3 " in first and SENTENCES[3] in first
    assert "[0.0-" not in text and "[4.0-" not in text  # intro peaks are never leads
    assert "not a score dimension" in text


def test_leads_peak_in_long_silence_maps_forward_or_nowhere(tmp_path):
    t = make_transcript(["First line here.", "After the pause."], start=12.0, pause_before={1: 30})
    gap_start = t["sentences"][0]["end"]
    after = t["sentences"][1]["start"]
    peaks = {}
    near = float(int(after - 4) // 2 * 2)      # a few seconds before speech resumes
    far = float(int(gap_start + 2) // 2 * 2)   # deep in the silence
    peaks[near], peaks[far] = 0.9, 1.0
    info = {"duration": t["duration"], "heatmap": heatmap(t["duration"], peaks)}
    _, text = leads_for(tmp_path, info, t)
    lines = {ln.split("]")[0] + "]": ln for ln in text.splitlines() if ln.startswith("[")}
    assert "After the pause." in lines[f"[{near:.1f}-{near + 2:.1f}]"]
    assert "no speech nearby" in lines[f"[{far:.1f}-{far + 2:.1f}]"]
    assert "First line here." not in text.split("\n", 5)[-1]


@pytest.mark.parametrize("info,note", [
    ({"id": "abc"}, "no replay heatmap"),
    ({"heatmap": [{"start_time": "x"}, None, {"end_time": 3}]}, "no replay heatmap"),
    ({"duration": 999.0, "heatmap": heatmap(999, {10.0: 1.0})}, "not the same cut"),
    ("not json", "cannot read"),
    ("[1, 2]", "not a JSON object"),
])
def test_leads_degrade_gracefully(tmp_path, info, note):
    result, text = leads_for(tmp_path, info)
    assert result["leads"] == 0 and note in result["note"]
    assert "# No leads:" in text


def test_leads_without_url_or_source(tmp_path):
    (tmp_path / "transcript.json").write_text(json.dumps(make_transcript(SENTENCES)))
    proc = run_cli("youtube_leads.py", "--work", str(tmp_path))
    assert json.loads(proc.stdout)["note"].startswith("no source URL")
    assert (tmp_path / "moment_leads.txt").exists()


def test_pick_peaks_spacing_and_limit():
    bins = [{"start": float(s), "end": s + 2.0, "value": v}
            for s, v in [(2, 1.0), (10, 0.99), (12, 0.95), (40, 0.8), (70, 0.7), (100, 0.6), (130, 0.5)]]
    peaks = youtube_leads.pick_peaks(bins, duration=150)
    assert [p["start"] for p in peaks] == [10.0, 40.0, 70.0]  # 12 is too close; limit max(3, 150//60)


# --- review_page.py -------------------------------------------------------------

def test_review_page_escapes_and_uses_relative_paths(tmp_path):
    work, out = tmp_path / "work", tmp_path / "out"
    (work / "qa").mkdir(parents=True)
    out.mkdir()
    evil = '<script>alert(1)</script>"'
    (work / "snapped_segments.json").write_text(json.dumps({"segments": [
        {"id": 1, "start": 62.0, "end": 101.0, "score": 87, "hook_line1": evil, "candidate_id": "c01"}]}))
    (work / "candidates.json").write_text(json.dumps({"candidates": [
        {"id": "c01", "reason": "Contrarian", "opener": {"text": "Nobody talks"}, "payoff": {"text": "Ship"}}]}))
    (work / "source.json").write_text(json.dumps({"url": "javascript:alert(1)", "title": evil}))
    (work / "validation.json").write_text(json.dumps({"files": [
        {"file": "short_01_yt.mp4", "pass": True, "integrated_lufs": -14.1, "true_peak_dbtp": -1.2,
         "issues": [], "warnings": ["Loudness <odd>"]}]}))
    (work / "qa" / "notes.json").write_text(json.dumps({"1": "Crop tight at 0:12"}))
    for name in ("short_01_yt.mp4", "short_01_tt.mp4", "short_02_yt.partial.mp4", "other.mp4"):
        (out / name).write_bytes(b"")
    (out / "short_01.md").write_text(
        "# Short 01\n\n## Title\nNobody talks about this\n\n## Description\nLine one.\nLine two & more.\n"
        "\n## Hashtags\n#a #b\n\n## TikTok description\nShort <b>variant</b>\n")

    proc = run_cli("review_page.py", "--work", str(work), "--out", str(out))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {"action": "review_page", "output": str(out / "review.html"),
                                       "shorts": 1, "videos": 2}
    page = (out / "review.html").read_text()
    assert "<script>alert" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;&quot;" in page
    assert 'href="javascript' not in page
    assert 'src="short_01_yt.mp4"' in page and 'src="short_01_tt.mp4"' in page
    assert str(tmp_path) not in page.split("<main>")[1]  # no absolute paths in the body
    assert "partial" not in page and "other.mp4" not in page
    for text in ("01:02 → 01:41", "Contrarian", "Nobody talks", "Crop tight at 0:12", "-14.1 LUFS",
                 "Line one.\nLine two &amp; more.", "Short &lt;b&gt;variant&lt;/b&gt;", "TikTok description"):
        assert text in page
    assert page.count('data-copy="copy-1-') == 4


def test_posting_csv_rows_per_export_and_formula_guard(tmp_path):
    (tmp_path / "short_01_yt.mp4").write_bytes(b"")
    (tmp_path / "short_01_tt.mp4").write_bytes(b"")
    (tmp_path / "short_01.md").write_text("## Title\n=HYPERLINK(\"x\")\n\n## Hashtags\n#a #b\n")
    proc = run_cli("review_page.py", "--work", str(tmp_path), "--out", str(tmp_path), "--csv")
    assert json.loads(proc.stdout)["csv"] == str(tmp_path / "posting.csv")
    with open(tmp_path / "posting.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [r["platform"] for r in rows] == ["YouTube", "TikTok"]
    assert all(r["Title"] == "'=HYPERLINK(\"x\")" and r["Hashtags"] == "#a #b" for r in rows)


def test_sidecar_sections_skip_preamble_and_empty(tmp_path):
    md = tmp_path / "short_01.md"
    md.write_text("# Title\nintro\n## A\n\n## B\ntext\n")
    assert review_page.sidecar_sections(str(md)) == [("B", "text")]


# --- shell scripts ------------------------------------------------------------------

@pytest.mark.skipif(not shutil.which("jq"), reason="needs jq")
@pytest.mark.parametrize("arg", ["", "../setup.sh", "-c", "lib.sh", "missing.py"])
def test_py_sh_rejects_anything_but_a_bundled_script(arg):
    proc = subprocess.run(["bash", os.path.join(SCRIPTS, "py.sh"), arg], capture_output=True, text=True)
    assert proc.returncode == 2 and json.loads(proc.stdout)["pass"] is False


# --- Shell entry points with a fake HOME ------------------------------------------

def stub(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def run_bash(tmp_path, script, *argv, **env):
    clean = {k: v for k, v in os.environ.items()
             if k not in ("CLAUDE_CONFIG_DIR", "XDG_CACHE_HOME", "SHORTS_TMP", "SHORTS_VENV")}
    clean.update(HOME=str(tmp_path / "home"), PATH=f"{tmp_path / 'bin'}:{clean['PATH']}", **env)
    return subprocess.run(["bash", script, *argv], capture_output=True, text=True, env=clean, timeout=20)


@pytest.mark.skipif(not shutil.which("jq"), reason="needs jq")
def test_py_sh_runs_the_selected_venv(tmp_path):
    home = tmp_path / "home"
    for venv in (".shorts-skill", ".video-skill", "custom"):
        stub(home / venv / "bin" / "python3", f'echo {venv} "$@"')
    py = os.path.join(SCRIPTS, "py.sh")
    proc = run_bash(tmp_path, py, "candidates.py", "-x", SHORTS_VENV=str(home / "custom"))
    assert proc.stdout.split() == ["custom", os.path.abspath(os.path.join(SCRIPTS, "candidates.py")), "-x"]
    assert run_bash(tmp_path, py, "candidates.py").stdout.split()[0] == ".shorts-skill"


@pytest.mark.skipif(not shutil.which("jq"), reason="needs jq")
@pytest.mark.parametrize("probe,error", [("", None), ("av<19", "av<19")])
def test_preflight_warns_about_the_old_shared_venv(tmp_path, probe, error):
    stub(tmp_path / "home" / ".video-skill" / "bin" / "python3", f"echo '{probe}'")
    proc = run_bash(tmp_path, os.path.join(SCRIPTS, "preflight.sh"), str(tmp_path / "missing.mp4"),
                    SHORTS_TMP=str(tmp_path / "cache"))
    out = json.loads(proc.stdout)
    assert any("~/.video-skill" in w for w in out["warnings"])
    assert any(error in e for e in out["errors"]) if error else not any("venv" in e for e in out["errors"])


@pytest.mark.skipif(not shutil.which("jq"), reason="needs jq")
def test_fetch_source_takes_one_video_and_uninstall_removes_its_downloads(tmp_path):
    args = tmp_path / "args"
    stub(tmp_path / "bin" / "yt-dlp", f'printf "%s\\n" "$@" > {args}\n'
         'echo \'{"id": "abc", "title": "T", "filepath": "/x/yt-abc.mp4", "playlist_id": "PL1"}\'')
    cache = tmp_path / "cache"
    fetch = os.path.join(SCRIPTS, "fetch_source.sh")
    proc = run_bash(tmp_path, fetch, "https://example.com/playlist?list=PL1", SHORTS_TMP=str(cache))
    out = json.loads(proc.stdout)
    assert out["input"] == "/x/yt-abc.mp4" and "first video" in out["note"]
    assert {"--playlist-items", "--max-downloads"} <= set(args.read_text().split())
    assert (cache / "downloads" / ".claude-shorts-work").is_file()

    proc = run_bash(tmp_path, fetch, "https://example.com/v", "--dir")
    assert proc.returncode == 1 and "--dir needs" in json.loads(proc.stdout)["error"]

    proc = run_bash(tmp_path, os.path.join(ROOT, "uninstall.sh"), "--all", SHORTS_TMP=str(cache),
                    CLAUDE_CONFIG_DIR=str(tmp_path / "claude"))
    assert proc.returncode == 0, proc.stderr
    assert cache.is_dir() and not (cache / "downloads").exists()


def test_uninstall_keeps_an_unpacked_checkout_at_the_skill_path(tmp_path):
    skill = tmp_path / "claude" / "skills" / "shorts"
    (skill / "scripts").mkdir(parents=True)
    shutil.copy(os.path.join(ROOT, "uninstall.sh"), skill)
    shutil.copy(os.path.join(SCRIPTS, "lib.sh"), skill / "scripts")
    proc = run_bash(tmp_path, str(skill / "uninstall.sh"), CLAUDE_CONFIG_DIR=str(tmp_path / "claude"))
    assert proc.returncode == 0 and "Kept" in proc.stdout and (skill / "uninstall.sh").is_file()


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("jq")), reason="needs ffmpeg and jq")
def test_validate_reports_loudness_and_stream_gap(tmp_path):
    def make(name, audio, extra=()):
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "color=black:s=1080x1920:r=30:d=4",
                        "-f", "lavfi", "-i", audio, *extra, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-ar", "48000", str(tmp_path / name)], check=True)
    make("short_01_yt.mp4", "anoisesrc=d=4:c=pink:a=0.3:seed=1", ["-af", "loudnorm=I=-14:TP=-1", "-shortest"])
    make("short_02_yt.mp4", "anoisesrc=d=2:c=pink:a=0.3:seed=1", ["-af", "loudnorm=I=-14:TP=-1"])
    report = tmp_path / "validation.json"
    proc = subprocess.run(["bash", os.path.join(SCRIPTS, "validate.sh"), "--output-dir", str(tmp_path),
                           "--report", str(report)], capture_output=True, text=True,
                          env=dict(os.environ, LC_ALL="pl_PL.UTF-8"))
    result = json.loads(proc.stdout)
    assert json.loads(report.read_text()) == result
    files = {f["file"]: f for f in result["files"]}
    good, short_audio = files["short_01_yt.mp4"], files["short_02_yt.mp4"]
    assert good["pass"] and abs(good["integrated_lufs"] + 14) < 1.5
    assert isinstance(good["true_peak_dbtp"], float)
    assert not any("Loudness" in w for w in good["warnings"])
    assert not short_audio["pass"] and any("out of sync" in i for i in short_audio["issues"])
    assert proc.returncode == 1
