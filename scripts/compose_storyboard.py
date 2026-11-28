#!/usr/bin/env python3
"""Compose mode: check storyboards and themes, stage their files, make QA sheets.

  prepare  Validate one or more storyboards (and the theme each one names),
           copy every font, logo and image they use into WORK/compose/assets/
           under a content-hash name, and write the render props to
           WORK/compose/short_NN.json for remotion/compose.mjs.
               python3 compose_storyboard.py prepare WORK/storyboards/short_01.json --work WORK

  sheet    One frame per scene of each composed render (after its entrance
           animation), in a grid, to check the text and layout of every scene.
           --transitions adds the midpoint of every transition between them.
               python3 compose_storyboard.py sheet --work WORK [--only 1,3] [--transitions]

The storyboard and theme formats are documented in references/compose.md.
Relative paths in a storyboard resolve against the storyboard's folder;
relative paths in a theme against the theme's folder.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shorts_common import fail, read_json, write_json  # noqa: E402

VERSION = 1
FPS_CHOICES = (24, 25, 30, 50, 60)
MAX_TOTAL = 180.0           # what all three platforms accept
MIN_TOTAL = 3.0             # validate.sh minimum
SCENE_MIN, SCENE_MAX = 0.5, 30.0
WORDS_PER_SECOND = 3.0      # comfortable on-screen reading speed
TRANSITIONS = ("none", "fade", "slide", "wipe")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".svg")
FONT_EXT = (".ttf", ".otf", ".woff", ".woff2")
HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
STRETCH = re.compile(r"^\d{2,3}(?:\.\d+)?%$")

VALIGNS = ("top", "center", "bottom")
VALIGN = ("enum:" + ",".join(VALIGNS), False)

# Scene fields: name -> (kind, required). Text fields accept *accent* markup.
SCENES = {
    "title": {"kicker": ("text", False), "title": ("text", True), "subtitle": ("text", False), "valign": VALIGN},
    "kinetic": {"text": ("text", True), "valign": VALIGN},
    "stat": {"value": ("number", True), "count_from": ("number", False), "decimals": ("int", False),
             "prefix": ("affix", False), "suffix": ("affix", False), "label": ("text", False),
             "caption": ("text", False), "valign": VALIGN},
    "bullets": {"title": ("text", False), "items": ("items", True), "valign": VALIGN},
    "screenshot": {"image": ("image", True), "frame": ("enum:phone,browser", False),
                   "url": ("plain", False), "caption": ("text", False),
                   "scroll": ("range01", False), "zoom": ("zoom", False)},
    "image": {"image": ("image", True), "caption": ("text", False), "fit": ("enum:cover,contain", False),
              "focus": ("range01", False), "zoom": ("zoom", False)},
    "quote": {"text": ("text", True), "author": ("plain", True), "source": ("plain", False), "valign": VALIGN},
    "outro": {"title": ("text", False), "cta": ("plain", True), "detail": ("plain", False),
              "logo": ("bool", False), "valign": VALIGN},
}
# Fields the reading-time check skips: contact lines and the browser bar are
# looked up, not read.
NOT_READ = {"outro": {"cta", "detail"}, "screenshot": {"url"}}
COMMON = {"type", "duration", "transition"}
TOP = {"version", "id", "name", "theme", "fps", "lang", "progress_bar", "transition", "valign", "scenes",
       "voiceover", "notes"}
THEME_TOP = {"version", "name", "colors", "fonts", "logo", "logo_reveal", "background", "radius", "notes"}
REVEAL_KEYS = {"type", "strokes", "duration"}
STROKES_TOP = {"version", "size", "strokes", "wipes", "notes"}
COLORS_REQUIRED = ("background", "text", "accent")
COLORS_OPTIONAL = ("surface", "muted", "accent_text")
FONT_KEYS = {"family", "files", "weight", "stretch", "uppercase", "letter_spacing", "line_height"}
FACE_KEYS = {"path", "weight", "stretch", "style", "unicode_range"}


def png_size(path):
    """(width, height) of a PNG file, None for anything else."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
    except OSError:
        return None
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


class StoryboardError(ValueError):
    """All problems found in a storyboard or theme, one per line."""

    def __init__(self, errors):
        super().__init__("\n".join(errors))
        self.errors = errors


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# A number written in digit groups ("1 000 000", "+48 600 100 200") reads as one word.
DIGIT_GROUPS = re.compile(r"(?<=\d)[ \u00a0\u202f.,-](?=\d)")


def words(text):
    """Words a viewer reads: whitespace-separated tokens with a letter or digit."""
    tokens = DIGIT_GROUPS.sub("", text.replace("*", "")).split()
    return sum(1 for t in tokens if any(c.isalnum() for c in t))


def resolve(base_dir, value):
    path = os.path.expanduser(value)
    return os.path.abspath(path if os.path.isabs(path) else os.path.join(base_dir, path))


class Stager:
    """Copies referenced files into one directory under content-hash names."""

    def __init__(self, assets_dir=None):
        self.assets_dir = assets_dir
        self.files = {}  # absolute source path -> staged name

    def add(self, path):
        if path in self.files:
            return self.files[path]
        digest = hashlib.sha1()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        name = digest.hexdigest()[:16] + os.path.splitext(path)[1].lower()
        if self.assets_dir:
            os.makedirs(self.assets_dir, exist_ok=True)
            target = os.path.join(self.assets_dir, name)
            if not os.path.exists(target):
                shutil.copyfile(path, f"{target}.tmp")
                os.replace(f"{target}.tmp", target)
        self.files[path] = name
        return name


class Checker:
    def __init__(self, stager):
        self.stager = stager
        self.errors = []
        self.warnings = []

    def error(self, where, message):
        self.errors.append(f"{where}: {message}")

    def file(self, where, base_dir, value, extensions):
        if not isinstance(value, str) or not value.strip():
            self.error(where, "must be a file path")
            return None
        path = resolve(base_dir, value)
        if os.path.splitext(path)[1].lower() not in extensions:
            self.error(where, f"{value!r} must be one of {', '.join(extensions)}")
            return None
        if not os.path.isfile(path):
            self.error(where, f"file not found: {path}")
            return None
        return self.stager.add(path)

    def text(self, where, value, plain=False):
        if not isinstance(value, str) or not value.strip():
            self.error(where, "must be non-empty text")
            return None
        if plain and "*" in value:
            self.error(where, "accent markup (*...*) is not supported here")
        elif value.count("*") % 2:
            self.error(where, "unbalanced * (accent markup is *word*)")
        return value.strip()

    def transition(self, where, value, default):
        if value is None:
            return dict(default)
        if isinstance(value, str):
            value = {"type": value}
        if not isinstance(value, dict) or set(value) - {"type", "duration"}:
            self.error(where, 'must be a type name or {"type": ..., "duration": seconds}')
            return dict(default)
        kind = value.get("type", default["type"])
        duration = value.get("duration", default["duration"])
        if kind not in TRANSITIONS:
            self.error(where, f"unknown transition {kind!r} (use {', '.join(TRANSITIONS)})")
            kind = "none"
        if not is_number(duration) or not 0 <= duration <= 2:
            self.error(where, "transition duration must be 0-2 seconds")
            duration = 0
        return {"type": kind, "duration": float(duration)}

    def pair(self, where, value, low, high):
        if (not isinstance(value, list) or len(value) != 2
                or not all(is_number(v) and low <= v <= high for v in value)):
            self.error(where, f"must be [start, end] with values {low}-{high}")
            return None
        return [float(v) for v in value]

    def scene(self, index, scene, base_dir):
        where = f"scenes[{index}]"
        if not isinstance(scene, dict):
            self.error(where, "must be an object")
            return None
        kind = scene.get("type")
        if kind not in SCENES:
            self.error(where, f"unknown scene type {kind!r} (use {', '.join(SCENES)})")
            return None
        where = f"scenes[{index}] ({kind})"
        fields = SCENES[kind]
        for key in sorted(set(scene) - COMMON - set(fields)):
            self.error(where, f"unknown field {key!r}")
        duration = scene.get("duration")
        if not is_number(duration) or not SCENE_MIN <= duration <= SCENE_MAX:
            self.error(where, f"duration must be {SCENE_MIN}-{SCENE_MAX} seconds")
            duration = SCENE_MIN
        out = {"type": kind, "duration": float(duration)}
        for key, (field_kind, required) in fields.items():
            if key not in scene or scene[key] is None:
                if required:
                    self.error(where, f"missing {key!r}")
                continue
            value, at = scene[key], f"{where}.{key}"
            if field_kind in ("text", "plain"):
                out[key] = self.text(at, value, plain=field_kind == "plain")
            elif field_kind == "affix":  # kept as written: " zł" needs its space
                if not isinstance(value, str) or "*" in value or len(value) > 12:
                    self.error(at, "must be up to 12 characters, no markup")
                out[key] = value
            elif field_kind == "number":
                if not is_number(value):
                    self.error(at, "must be a number")
                out[key] = value
            elif field_kind == "int":
                if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 4:
                    self.error(at, "must be an integer 0-4")
                out[key] = value
            elif field_kind == "bool":
                if not isinstance(value, bool):
                    self.error(at, "must be true or false")
                out[key] = value
            elif field_kind == "items":
                if not isinstance(value, list) or not 1 <= len(value) <= 6:
                    self.error(at, "must be a list of 1-6 items")
                    continue
                out[key] = [self.text(f"{at}[{i}]", item) for i, item in enumerate(value)]
            elif field_kind == "image":
                out[key] = self.file(at, base_dir, value, IMAGE_EXT)
            elif field_kind.startswith("enum:"):
                choices = field_kind[5:].split(",")
                if value not in choices:
                    self.error(at, f"must be one of {', '.join(choices)}")
                out[key] = value
            elif field_kind == "range01":
                out[key] = self.pair(at, value, 0, 1)
            elif field_kind == "zoom":
                out[key] = self.pair(at, value, 0.5, 3)
        self.defaults(kind, out)
        self.reading_time(where, out)
        return out

    @staticmethod
    def defaults(kind, out):
        if kind == "stat":
            out.setdefault("count_from", 0)
            if "decimals" not in out and is_number(out.get("value")):
                out["decimals"] = 0 if float(out["value"]).is_integer() else 1
        elif kind == "screenshot":
            out.setdefault("frame", "phone")
            out.setdefault("scroll", [0.0, 0.0])
            out.setdefault("zoom", [1.0, 1.0])
        elif kind == "image":
            out.setdefault("fit", "cover")
            out.setdefault("focus", [0.5, 0.5])
            out.setdefault("zoom", [1.0, 1.12])
        elif kind == "outro":
            out.setdefault("logo", True)

    def reading_time(self, where, out):
        skip = NOT_READ.get(out["type"], set())
        fields = SCENES[out["type"]]
        texts = [out[k] for k, (kind, _) in fields.items()
                 if kind in ("text", "plain", "affix") and k not in skip and isinstance(out.get(k), str)]
        texts += [v for v in out.get("items") or [] if isinstance(v, str)]
        count = sum(words(t) for t in texts)
        needed = 0.8 + count / WORDS_PER_SECOND
        if count and out["duration"] < needed:
            self.warnings.append(f"{where}: {count} words in {out['duration']:g} s is hard to read; "
                                 f"give it about {needed:.1f} s or cut words")

    def font(self, where, value, base_dir, default_weight, default_line_height):
        if not isinstance(value, dict):
            self.error(where, "must be an object with files")
            return None
        for key in sorted(set(value) - FONT_KEYS):
            self.error(where, f"unknown field {key!r}")
        files = value.get("files")
        if isinstance(files, str):
            files = [files]
        if not isinstance(files, list) or not files:
            self.error(where, "files must list at least one font file")
            files = []
        faces = []
        for i, face in enumerate(files):
            at = f"{where}.files[{i}]"
            if isinstance(face, str):
                face = {"path": face}
            if not isinstance(face, dict):
                self.error(at, "must be a path or an object with path")
                continue
            for key in sorted(set(face) - FACE_KEYS):
                self.error(at, f"unknown field {key!r}")
            name = self.file(at, base_dir, face.get("path"), FONT_EXT)
            entry = {"src": name}
            for key in ("weight", "stretch", "style", "unicode_range"):
                if key in face:
                    if not isinstance(face[key], (str, int)) or isinstance(face[key], bool):
                        self.error(f"{at}.{key}", "must be text such as \"100 900\" or \"62% 125%\"")
                    entry[key] = str(face[key])
            faces.append(entry)
        weight = value.get("weight", default_weight)
        if not isinstance(weight, int) or isinstance(weight, bool) or not 100 <= weight <= 1000:
            self.error(f"{where}.weight", "must be an integer 100-1000")
        stretch = value.get("stretch", "100%")
        if not isinstance(stretch, str) or not STRETCH.match(stretch):
            self.error(f"{where}.stretch", 'must be a percentage such as "62%"')
        spacing = value.get("letter_spacing", 0)
        if not is_number(spacing) or not -0.2 <= spacing <= 0.5:
            self.error(f"{where}.letter_spacing", "must be a number of em, -0.2 to 0.5")
        line_height = value.get("line_height", default_line_height)
        if not is_number(line_height) or not 0.8 <= line_height <= 2:
            self.error(f"{where}.line_height", "must be 0.8-2")
        uppercase = value.get("uppercase", False)
        if not isinstance(uppercase, bool):
            self.error(f"{where}.uppercase", "must be true or false")
        return {"faces": faces, "weight": weight, "stretch": stretch, "uppercase": uppercase,
                "letter_spacing": spacing, "line_height": line_height,
                "family": str(value.get("family", ""))}

    def theme(self, path):
        where = f"theme {path}"
        try:
            data = read_json(path)
        except (OSError, ValueError) as err:
            self.error(where, f"cannot read: {err}")
            return None
        if not isinstance(data, dict):
            self.error(where, "must be a JSON object")
            return None
        base_dir = os.path.dirname(path)
        if data.get("version") != VERSION:
            self.error(where, f"version must be {VERSION}")
        for key in sorted(set(data) - THEME_TOP):
            self.error(where, f"unknown field {key!r}")
        colors = data.get("colors")
        out_colors = {}
        if not isinstance(colors, dict):
            self.error(where, "colors must be an object")
            colors = {}
        for key in sorted(set(colors) - set(COLORS_REQUIRED) - set(COLORS_OPTIONAL)):
            self.error(f"{where} colors", f"unknown colour {key!r}")
        for key in COLORS_REQUIRED + COLORS_OPTIONAL:
            value = colors.get(key)
            if value is None:
                if key in COLORS_REQUIRED:
                    self.error(f"{where} colors", f"missing {key!r}")
                continue
            if not isinstance(value, str) or not HEX.match(value):
                self.error(f"{where} colors.{key}", "must be a hex colour such as #1b1830")
            out_colors[key] = value
        out_colors.setdefault("surface", out_colors.get("background", "#000000"))
        out_colors.setdefault("muted", out_colors.get("text", "#ffffff"))
        out_colors.setdefault("accent_text", out_colors.get("background", "#000000"))
        fonts = data.get("fonts")
        if not isinstance(fonts, dict) or "heading" not in fonts:
            self.error(where, "fonts.heading is required")
            fonts = {}
        for key in sorted(set(fonts) - {"heading", "body"}):
            self.error(f"{where} fonts", f"unknown font role {key!r}")
        heading = self.font(f"{where} fonts.heading", fonts.get("heading"), base_dir, 700, 1.05) \
            if "heading" in fonts else None
        # Without a body font, body text uses the heading files at body defaults.
        body_spec = fonts.get("body")
        if body_spec is None and isinstance(fonts.get("heading"), dict):
            body_spec = {"files": fonts["heading"].get("files")}
        body = self.font(f"{where} fonts.body", body_spec, base_dir, 400, 1.3) if body_spec is not None else None
        logo = None
        if data.get("logo") is not None:
            logo = self.file(f"{where} logo", base_dir, data["logo"], IMAGE_EXT)
        reveal = None
        if data.get("logo_reveal") is not None:
            if data.get("logo") is None:
                self.error(f"{where} logo_reveal", "needs a logo")
            else:
                reveal = self.logo_reveal(f"{where} logo_reveal", base_dir, data["logo_reveal"],
                                          resolve(base_dir, data["logo"]))
        background = data.get("background", "glow")
        if background not in ("glow", "grid", "plain"):
            self.error(f"{where} background", "must be glow, grid or plain")
        radius = data.get("radius", 28)
        if not is_number(radius) or not 0 <= radius <= 80:
            self.error(f"{where} radius", "must be 0-80 px")
        return {"name": str(data.get("name", "")), "colors": out_colors,
                "fonts": {"heading": heading, "body": body}, "logo": logo,
                "logo_reveal": reveal, "background": background, "radius": radius}

    def logo_reveal(self, where, base_dir, value, logo_path):
        """The pen strokes that write the logo on; their data goes into the props."""
        if not isinstance(value, dict):
            self.error(where, 'must be an object such as {"type": "write", "strokes": "logo-strokes.json"}')
            return None
        for key in sorted(set(value) - REVEAL_KEYS):
            self.error(where, f"unknown field {key!r}")
        if value.get("type") != "write":
            self.error(f"{where}.type", 'must be "write"')
        duration = value.get("duration", 1.6)
        if not is_number(duration) or not 0.5 <= duration <= 4:
            self.error(f"{where}.duration", "must be 0.5-4 s")
        if not isinstance(value.get("strokes"), str):
            self.error(f"{where}.strokes", "must be the path of a strokes JSON file")
            return None
        path = resolve(base_dir, value["strokes"])
        at = f"{where} strokes {path}"
        try:
            data = read_json(path)
        except (OSError, ValueError) as err:
            self.error(at, f"cannot read: {err}")
            return None
        if not isinstance(data, dict):
            self.error(at, "must be a JSON object")
            return None
        if data.get("version") != VERSION:
            self.error(at, f"version must be {VERSION}")
        for key in sorted(set(data) - STROKES_TOP):
            self.error(at, f"unknown field {key!r}")
        size = data.get("size")
        if not (isinstance(size, list) and len(size) == 2 and all(is_number(v) and v > 0 for v in size)):
            self.error(f"{at} size", "must be [width, height] of the logo in px")
            size = None
        elif png_size(logo_path) not in (None, tuple(size)):
            self.error(f"{at} size", f"is {size}, the logo is {list(png_size(logo_path))} px")
        strokes = []
        items = data.get("strokes")
        if not isinstance(items, list) or not items:
            self.error(at, "strokes must be a non-empty list")
            items = []
        for i, stroke in enumerate(items):
            points = stroke.get("points") if isinstance(stroke, dict) else None
            for key in sorted(set(stroke) - {"name", "points"}) if isinstance(stroke, dict) else []:
                self.error(f"{at} strokes[{i}]", f"unknown field {key!r}")
            if not (isinstance(points, list) and len(points) >= 2 and all(
                    isinstance(p, list) and len(p) == 3 and all(is_number(v) for v in p) and p[2] > 0
                    for p in points)):
                self.error(f"{at} strokes[{i}].points", "must be 2 or more [x, y, radius] points, radius > 0")
                continue
            strokes.append(points)
        wipes = data.get("wipes", [])
        if not (isinstance(wipes, list) and all(
                isinstance(w, list) and len(w) == 4 and all(is_number(v) for v in w) and w[2] > 0 and w[3] > 0
                for w in wipes)):
            self.error(f"{at} wipes", "must be a list of [x, y, width, height] boxes")
            wipes = []
        return {"type": "write", "duration": duration, "size": size, "strokes": strokes, "wipes": wipes}

    def storyboard(self, path, data):
        if not isinstance(data, dict):
            self.error(path, "must be a JSON object")
            return None
        base_dir = os.path.dirname(path)
        if data.get("version") != VERSION:
            self.error(path, f"version must be {VERSION}")
        for key in sorted(set(data) - TOP):
            self.error(path, f"unknown field {key!r}")
        if data.get("voiceover") is not None:
            self.error(path, "voiceover is planned for storyboard version 2; leave it out in version 1")
        sid = data.get("id")
        if not isinstance(sid, int) or isinstance(sid, bool) or not 1 <= sid <= 99:
            self.error(path, "id must be an integer 1-99 (the output is short_NN.mp4)")
            sid = 0
        fps = data.get("fps", 30)
        if fps not in FPS_CHOICES:
            self.error(path, f"fps must be one of {FPS_CHOICES}")
            fps = 30
        lang = data.get("lang", "pl")
        if not isinstance(lang, str) or not re.match(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$", lang):
            self.error(path, 'lang must be a language tag such as "pl"')
            lang = "pl"
        progress = data.get("progress_bar", True)
        if not isinstance(progress, bool):
            self.error(path, "progress_bar must be true or false")
        default = self.transition(f"{path} transition", data.get("transition"),
                                  {"type": "slide", "duration": 0.5})
        valign = data.get("valign", "center")
        if valign not in VALIGNS:
            self.error(path, f"valign must be one of {', '.join(VALIGNS)}")
            valign = "center"
        theme = None
        if not isinstance(data.get("theme"), str):
            self.error(path, "theme must be the path of a theme JSON file")
        else:
            theme_path = resolve(base_dir, data["theme"])
            if not os.path.isfile(theme_path):
                self.error(path, f"theme not found: {theme_path}")
            else:
                theme = self.theme(theme_path)
        scenes_in = data.get("scenes")
        if not isinstance(scenes_in, list) or not scenes_in:
            self.error(path, "scenes must be a non-empty list")
            scenes_in = []
        scenes = []
        for i, scene in enumerate(scenes_in):
            out = self.scene(i, scene, base_dir)
            if out is None:
                continue
            raw = scene.get("transition")
            out["transition"] = self.transition(f"scenes[{i}].transition", raw, default)
            if "valign" in SCENES[out["type"]]:
                out.setdefault("valign", valign)
            if not scenes:
                out["transition"] = {"type": "none", "duration": 0.0}
            scenes.append(out)
        total = sum(s["duration"] for s in scenes)
        if scenes and not MIN_TOTAL <= total <= MAX_TOTAL:
            self.error(path, f"total duration {total:.1f} s must be {MIN_TOTAL:g}-{MAX_TOTAL:g} s")
        if theme and not theme.get("logo") and any(s["type"] == "outro" and s.get("logo") for s in scenes):
            self.warnings.append("outro: the theme has no logo; set \"logo\": false or add one to the theme")
        return {"id": sid, "name": str(data.get("name", "")), "fps": fps, "lang": lang,
                "progress_bar": progress, "theme": theme, "scenes": scenes}


def timeline(board):
    """Frame positions: scene i starts where i-1's nominal time ends and draws
    on top of it for its transition; i-1 stays on screen underneath until then."""
    fps = board["fps"]
    scenes = board["scenes"]
    starts, elapsed = [], 0.0
    for scene in scenes:
        starts.append(round(elapsed * fps))
        elapsed += scene["duration"]
    total = round(elapsed * fps)
    for i, scene in enumerate(scenes):
        end = starts[i + 1] if i + 1 < len(scenes) else total
        length = end - starts[i]
        enter = min(round(scene["transition"]["duration"] * fps), length // 2)
        if i:
            enter = min(enter, (starts[i] - starts[i - 1]) // 2)
        scene["transition"]["frames"] = enter if scene["transition"]["type"] != "none" else 0
        scene["from"] = starts[i]
        scene["length"] = length
    for i, scene in enumerate(scenes):
        overlap = scenes[i + 1]["transition"]["frames"] if i + 1 < len(scenes) else 0
        scene["frames"] = scene["length"] + overlap
    return total


def check(path, assets_dir=None):
    """Validate one storyboard. Returns (props, warnings); raises StoryboardError."""
    path = os.path.abspath(path)
    try:
        data = read_json(path)
    except (OSError, ValueError) as err:
        raise StoryboardError([f"{path}: cannot read: {err}"]) from err
    checker = Checker(Stager(assets_dir))
    board = checker.storyboard(path, data)
    if checker.errors:
        raise StoryboardError(checker.errors)
    total = timeline(board)
    props = {
        "version": VERSION, "id": board["id"], "name": board["name"], "storyboard": path, "lang": board["lang"],
        "fps": board["fps"], "durationInFrames": total, "progressBar": board["progress_bar"],
        "assetBase": "", "theme": board["theme"], "scenes": board["scenes"],
    }
    return props, checker.warnings


def cmd_prepare(args):
    compose_dir = os.path.join(args.work, "compose")
    assets_dir = None if args.dry_run else os.path.join(compose_dir, "assets")
    results, failed, seen = [], 0, {}
    for path in args.storyboards:
        try:
            props, warnings = check(path, assets_dir)
        except StoryboardError as err:
            failed += 1
            results.append({"storyboard": path, "status": "invalid", "errors": err.errors})
            continue
        sid = props["id"]
        if sid in seen:
            failed += 1
            results.append({"storyboard": path, "status": "invalid",
                            "errors": [f"id {sid} is also used by {seen[sid]}"]})
            continue
        seen[sid] = path
        out = os.path.join(compose_dir, f"short_{sid:02d}.json")
        if not args.dry_run:
            write_json(out, props, indent=1)
        fps = props["fps"]
        results.append({
            "storyboard": path, "status": "ok", "id": sid, "props": None if args.dry_run else out,
            "duration_sec": round(props["durationInFrames"] / fps, 2),
            "scenes": [{"type": s["type"], "start": round(s["from"] / fps, 2), "duration": s["duration"]}
                       for s in props["scenes"]],
            "warnings": warnings,
        })
    print(json.dumps({"action": "compose_prepare", "failed": failed, "results": results}, ensure_ascii=False))
    if failed:
        sys.exit(1)


def cmd_sheet(args):
    from contact_sheet import fit, grid, label, save
    from shorts_common import grab_frames

    only = {int(x) for x in args.only.split(",")} if args.only else None
    images = []
    compose_dir = os.path.join(args.work, "compose")
    for name in sorted(os.listdir(compose_dir)) if os.path.isdir(compose_dir) else []:
        m = re.match(r"^short_(\d+)\.json$", name)
        if not m or (only and int(m.group(1)) not in only):
            continue
        sid = int(m.group(1))
        video = os.path.join(args.work, "render", f"short_{sid:02d}.mp4")
        if not os.path.isfile(video):
            continue
        props = read_json(os.path.join(compose_dir, name))
        fps = props["fps"]
        # Late in each scene: entrance animations and word reveals are done,
        # the next transition has not started. With --transitions, also the
        # middle of each transition, where two scenes share the frame.
        shots = []
        for scene in props["scenes"]:
            move = scene["transition"]
            if args.transitions and move["frames"] > 0:
                shots.append(((scene["from"] + move["frames"] / 2) / fps, f"{move['type']} > {scene['type']}"))
            shots.append(((scene["from"] + scene["length"] * 0.85) / fps, scene["type"]))
        cells = []
        for (t, frame), (_, name) in zip(grab_frames(video, [t for t, _ in shots], max_width=540), shots):
            cell = fit(frame.copy(), 405, 720)
            label(cell, f"{t:.1f}s {name}")
            cells.append(cell)
        if cells:
            images.append(save(os.path.join(args.work, "qa", f"compose_short_{sid:02d}.jpg"),
                               grid(cells, min(4, len(cells)))))
    if not images:
        fail(f"No composed renders found under {args.work}/render")
    print(json.dumps({"action": "compose_sheet", "images": images}))


def main():
    parser = argparse.ArgumentParser(description="Compose-mode storyboards")
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare", help="validate storyboards and write render props")
    prepare.add_argument("storyboards", nargs="+")
    prepare.add_argument("--work", required=True)
    prepare.add_argument("--dry-run", action="store_true", help="validate only, write nothing")
    prepare.set_defaults(func=cmd_prepare)
    sheet = sub.add_parser("sheet", help="one frame per scene of each composed render")
    sheet.add_argument("--work", required=True)
    sheet.add_argument("--only")
    sheet.add_argument("--transitions", action="store_true", help="add the midpoint of every transition")
    sheet.set_defaults(func=cmd_sheet)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
