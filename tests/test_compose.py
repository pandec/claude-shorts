"""Tests for compose mode: storyboard/theme validation, timeline, staging, prepare CLI,
and validate.sh --allow-silent. Standard library only (ffmpeg and jq for the last one)."""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SCRIPTS = os.path.join(ROOT, "scripts")
FONT = os.path.join(ROOT, "remotion", "public", "fonts", "Inter-Bold.ttf")
sys.path.insert(0, SCRIPTS)

import compose_storyboard as cs  # noqa: E402


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False) if not isinstance(data, (str, bytes)) else data)
    return path


@pytest.fixture
def brand(tmp_path):
    """A theme in its own folder (relative font and logo) and a storyboard elsewhere."""
    theme_dir = tmp_path / "brand"
    (theme_dir / "fonts").mkdir(parents=True)
    shutil.copy(FONT, theme_dir / "fonts" / "Heading.ttf")
    write(theme_dir / "logo.png", "png")
    write(theme_dir / "theme.json", {
        "version": 1, "name": "Test",
        "colors": {"background": "#101010", "text": "#fff", "accent": "#ffb000"},
        "fonts": {"heading": {"files": [{"path": "fonts/Heading.ttf", "unicode_range": "U+0000-00FF"}],
                              "weight": 800, "stretch": "62%"}},
        "logo": "logo.png",
    })
    write(tmp_path / "reel" / "shot.png", "png")
    return tmp_path


def board(brand, scenes=None, **top):
    data = {"version": 1, "id": 3, "theme": "../brand/theme.json", "scenes": scenes or [
        {"type": "title", "duration": 5, "title": "Zażółć *gęślą* jaźń"},
        {"type": "stat", "duration": 3, "value": 1000000, "prefix": "do ", "suffix": " PLN"},
        {"type": "screenshot", "duration": 4, "image": "shot.png", "transition": "fade"},
        {"type": "outro", "duration": 3, "cta": "Zadzwoń"},
    ], **top}
    return write(brand / "reel" / "short.json", data)


def errors_of(path):
    with pytest.raises(cs.StoryboardError) as info:
        cs.check(str(path))
    return "\n".join(info.value.errors)


def test_valid_storyboard_resolves_paths_fills_defaults_and_stages_files(brand):
    assets = brand / "work" / "compose" / "assets"
    props, warnings = cs.check(str(board(brand)), str(assets))
    assert props["id"] == 3 and props["fps"] == 30 and props["lang"] == "pl" and props["progressBar"]
    theme = props["theme"]
    assert theme["colors"]["surface"] == "#101010" and theme["colors"]["accent_text"] == "#101010"
    assert theme["fonts"]["body"]["weight"] == 400  # body falls back to the heading files
    face = theme["fonts"]["heading"]["faces"][0]
    assert face["unicode_range"] == "U+0000-00FF" and face["src"].endswith(".ttf")
    staged = sorted(os.listdir(assets))
    assert face["src"] in staged and theme["logo"] in staged and props["scenes"][2]["image"] in staged
    stat, shot = props["scenes"][1], props["scenes"][2]
    assert stat["suffix"] == " PLN" and stat["prefix"] == "do " and stat["decimals"] == 0
    assert shot["frame"] == "phone" and shot["scroll"] == [0.0, 0.0]
    assert props["scenes"][0]["transition"]["type"] == "none"  # nothing to transition from
    assert warnings == []


def test_timeline_overlaps_each_scene_with_the_next_transition(brand):
    props, _ = cs.check(str(board(brand)))
    scenes = props["scenes"]
    assert props["durationInFrames"] == 15 * 30
    assert [s["from"] for s in scenes] == [0, 150, 240, 360]
    assert [s["length"] for s in scenes] == [150, 90, 120, 90]
    assert scenes[2]["transition"] == {"type": "fade", "duration": 0.5, "frames": 15}
    # The stat stays on screen under the screenshot's fade-in.
    assert scenes[1]["frames"] == 90 + 15 and scenes[-1]["frames"] == 90


def test_transition_is_capped_at_half_a_scene(brand):
    path = board(brand, [{"type": "kinetic", "duration": 3, "text": "a"},
                         {"type": "kinetic", "duration": 0.6, "text": "b", "transition": {"type": "wipe", "duration": 2}}])
    props, _ = cs.check(str(path))
    assert props["scenes"][1]["transition"]["frames"] == 9  # 18 frames // 2


@pytest.mark.parametrize("scenes,top,message", [
    ([{"type": "carousel", "duration": 2}], {}, "unknown scene type"),
    ([{"type": "title", "duration": 2, "title": "x", "colour": "red"}], {}, "unknown field 'colour'"),
    ([{"type": "bullets", "duration": 4}], {}, "missing 'items'"),
    ([{"type": "kinetic", "duration": 4, "text": "*niezamknięty akcent"}], {}, "unbalanced *"),
    ([{"type": "image", "duration": 4, "image": "missing.png"}], {}, "file not found"),
    ([{"type": "image", "duration": 4, "image": "short.json"}], {}, "must be one of"),
    ([{"type": "title", "duration": 0.1, "title": "x"}], {}, "duration must be"),
    ([{"type": "title", "duration": 30, "title": "x"}] * 7, {}, "total duration"),
    ([{"type": "title", "duration": 4, "title": "x", "transition": "spin"}], {}, "unknown transition"),
    ([{"type": "quote", "duration": 5, "text": "Cytat"}], {}, "missing 'author'"),
    ([{"type": "title", "duration": 4, "title": "x"}], {"voiceover": {"audio": "vo.wav"}}, "version 2"),
    ([{"type": "title", "duration": 4, "title": "x"}], {"version": 2}, "version must be 1"),
    ([{"type": "title", "duration": 4, "title": "x"}], {"id": 0}, "id must be"),
])
def test_invalid_storyboards_name_the_problem(brand, scenes, top, message):
    assert message in errors_of(board(brand, scenes, **top))


def test_invalid_theme_is_reported_with_the_storyboard(brand):
    theme = brand / "brand" / "theme.json"
    data = json.loads(theme.read_text())
    data["colors"]["accent"] = "gold"
    data["fonts"]["heading"]["stretch"] = "condensed"
    write(theme, data)
    errors = errors_of(board(brand))
    assert "colors.accent" in errors and "stretch" in errors


def test_reading_time_warning(brand):
    path = board(brand, [{"type": "kinetic", "duration": 3, "text": " ".join(["słowo"] * 12)}])
    _, warnings = cs.check(str(path))
    assert len(warnings) == 1 and "12 words" in warnings[0]


def run_prepare(*argv):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, "compose_storyboard.py"), "prepare", *argv],
                          capture_output=True, text=True)


def test_prepare_writes_props_and_rejects_duplicate_ids(brand):
    work = brand / "work"
    first = board(brand)
    second = write(brand / "reel" / "other.json", json.loads(first.read_text()))
    proc = run_prepare(str(first), str(second), "--work", str(work))
    out = json.loads(proc.stdout)
    assert proc.returncode == 1 and out["failed"] == 1
    assert "also used by" in out["results"][1]["errors"][0]
    props = json.loads((work / "compose" / "short_03.json").read_text())
    assert props["scenes"][0]["title"] == "Zażółć *gęślą* jaźń"

    dry = run_prepare(str(first), "--work", str(brand / "dry"), "--dry-run")
    assert dry.returncode == 0 and not (brand / "dry").exists()


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("jq")), reason="needs ffmpeg and jq")
def test_validate_allows_silence_only_when_asked(tmp_path):
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=black:s=1080x1920:r=30:d=4",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(tmp_path / "short_01_yt.mp4")], check=True)

    def validate(*extra):
        proc = subprocess.run(["bash", os.path.join(SCRIPTS, "validate.sh"), "--output-dir", str(tmp_path), *extra],
                              capture_output=True, text=True)
        return proc.returncode, json.loads(proc.stdout)["files"][0]

    code, strict = validate()
    assert code == 1 and any("silent" in i for i in strict["issues"])
    code, allowed = validate("--allow-silent")
    assert code == 0 and allowed["pass"] and any("silent" in w for w in allowed["warnings"])


def test_reading_time_counts_digit_groups_once_and_skips_contact_lines(brand):
    assert cs.words("Zadzwoń: +48 600 100 200") == 2
    assert cs.words("do 1 000 000 zł · *biuro@example.com*") == 4
    path = board(brand, [{"type": "outro", "duration": 3, "title": "Porozmawiajmy", "cta": "Zadzwoń: 600 100 200",
                          "detail": "example.com · biuro@example.com · ul. Przykładowa 1, 00-001 Warszawa"}])
    assert cs.check(str(path))[1] == []


def test_valign_defaults_per_storyboard_and_scene(brand):
    path = board(brand, [{"type": "title", "duration": 3, "title": "a"},
                         {"type": "kinetic", "duration": 3, "text": "b", "valign": "top"},
                         {"type": "screenshot", "duration": 3, "image": "shot.png"}], valign="bottom")
    props, _ = cs.check(str(path))
    assert [s.get("valign") for s in props["scenes"]] == ["bottom", "top", None]
    assert props["storyboard"] == str(path)
    assert cs.check(str(board(brand)))[0]["scenes"][0]["valign"] == "center"
    assert "valign must be" in errors_of(board(brand, valign="middle"))
    assert "valign" in errors_of(board(brand, [{"type": "screenshot", "duration": 3, "image": "shot.png",
                                                "valign": "top"}]))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_music_check_finds_a_quiet_intro(tmp_path):
    track = tmp_path / "bed.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "aevalsrc='sin(2*PI*220*t)*if(lt(t,6),0.005,0.4)':s=48000:d=14", str(track)], check=True)
    proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "music_check.py"), str(track)],
                          capture_output=True, text=True)
    out = json.loads(proc.stdout)
    assert proc.returncode == 0 and 5.5 <= out["quiet_intro_sec"] <= 6.0
    assert out["short_term_lufs"][0][0] == 3


def test_review_page_describes_composed_reels(brand):
    import review_page
    work, out = brand / "work", brand / "out"
    props, _ = cs.check(str(board(brand)))
    write(work / "compose" / "short_03.json", props)
    write(work / "render" / "nomusic" / "music.json",
          {"short_03.mp4": {"music": "/music/bed-d.wav", "start_sec": 2, "volume_db": 0}})
    write(out / "short_03_yt.mp4", "")
    page = review_page.build(str(work), str(out))[0]
    assert "Reels review · work" in page and "Storyboard" in page and str(board(brand)) in page
    assert "<dt>Hook</dt><dd>Zażółć gęślą jaźń</dd>" in page
    assert "4. outro 3.0 s: Zadzwoń" in page and "bed-d.wav from 2 s, 0 dB" in page


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("jq")), reason="needs ffmpeg and jq")
def test_export_limits_true_peak(tmp_path):
    render = tmp_path / "render"
    render.mkdir()
    # Quiet music with short loud bursts: loudness normalisation alone lets the bursts peak near 0 dBTP.
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=black:s=1080x1920:r=30:d=4",
                    "-f", "lavfi", "-i", "aevalsrc='0.05*sin(2*PI*330*t)+0.95*sin(2*PI*90*t)*lt(mod(t,0.8),0.05)':s=48000:d=4",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "320k",
                    str(render / "short_01.mp4")], check=True)
    out = tmp_path / "out"
    subprocess.run(["bash", os.path.join(SCRIPTS, "export.sh"), "--input-dir", str(render), "--output-dir", str(out),
                    "--platform", "all", "--cpu"], check=True, capture_output=True)
    proc = subprocess.run(["bash", os.path.join(SCRIPTS, "validate.sh"), "--output-dir", str(out)],
                          capture_output=True, text=True)
    files = json.loads(proc.stdout)["files"]
    assert len(files) == 3 and all(f["true_peak_dbtp"] <= -0.5 for f in files), files


def strokes_file(brand, **over):
    data = {"version": 1, "size": [120, 60], "strokes": [
        {"name": "R", "points": [[10, 50, 4], [30, 10, 5.5]]},
        {"points": [[60, 10, 3], [90, 50, 3], [110, 30, 2]]},
    ], "wipes": [[0, 52, 120, 8]]}
    data.update(over)
    return write(brand / "brand" / "logo-strokes.json", data)


def set_reveal(brand, reveal):
    theme = brand / "brand" / "theme.json"
    data = json.loads(theme.read_text())
    data["logo_reveal"] = reveal
    write(theme, data)


def test_logo_reveal_inlines_the_strokes_and_defaults_to_none(brand):
    props, _ = cs.check(str(board(brand)))
    assert props["theme"]["logo_reveal"] is None
    strokes_file(brand)
    set_reveal(brand, {"type": "write", "strokes": "logo-strokes.json", "duration": 1.5})
    props, _ = cs.check(str(board(brand)))
    assert props["theme"]["logo_reveal"] == {
        "type": "write", "duration": 1.5, "size": [120, 60],
        "strokes": [[[10, 50, 4], [30, 10, 5.5]], [[60, 10, 3], [90, 50, 3], [110, 30, 2]]],
        "wipes": [[0, 52, 120, 8]],
    }


@pytest.mark.parametrize("reveal, over, message", [
    ({"type": "draw"}, {}, 'must be "write"'),
    ({"duration": 9}, {}, "must be 0.5-4 s"),
    ({"speed": 2}, {}, "unknown field 'speed'"),
    ({"strokes": "missing.json"}, {}, "cannot read"),
    ({}, {"size": [120]}, "[width, height]"),
    ({}, {"strokes": []}, "non-empty list"),
    ({}, {"strokes": [{"points": [[1, 2, 3]]}]}, "2 or more [x, y, radius] points"),
    ({}, {"strokes": [{"points": [[1, 2, 0], [3, 4, 1]]}]}, "radius > 0"),
    ({}, {"strokes": [{"points": [[1, 2, 3], [3, 4, 1]], "width": 4}]}, "unknown field 'width'"),
    ({}, {"wipes": [[0, 0, 0, 5]]}, "[x, y, width, height]"),
])
def test_invalid_logo_reveal_names_the_problem(brand, reveal, over, message):
    strokes_file(brand, **over)
    set_reveal(brand, {"type": "write", "strokes": "logo-strokes.json", **reveal})
    assert message in errors_of(board(brand))


def test_logo_reveal_size_must_match_a_png_logo(brand):
    png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + (200).to_bytes(4, "big") + (60).to_bytes(4, "big")
    (brand / "brand" / "logo.png").write_bytes(png + b"\x08\x06\x00\x00\x00")
    strokes_file(brand)
    set_reveal(brand, {"type": "write", "strokes": "logo-strokes.json"})
    assert "the logo is [200, 60] px" in errors_of(board(brand))
