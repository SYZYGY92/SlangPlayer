"""Built-in themes, and themes imported from .pstheme files made with the Theme Maker."""

import base64
import json
import os
import re

COLORS = ["background", "panel", "line", "select", "select_text", "accent", "text", "soft", "warn"]
UNNAMED = "my theme"                # what the Theme Maker calls a theme at first
FORMAT = "pocket-streams-theme"        # the old name of the app, kept so older theme files work
MAX_FILE = 4 * 1024 * 1024
MOST = 100                          # theme files read from one card
HERE = os.path.dirname(os.path.abspath(__file__))
BUILT_IN = os.path.join(HERE, "themes.json")
SNAKE = os.path.join(HERE, "snake.pstheme")        # has a picture, so it has its own file


def _light(color):
    parts = [c / 255 for c in color]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    high, low = sorted((_light(a), _light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _whole(data, key, low, high, default):
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{key} is not a number")
    return int(max(low, min(high, value)))


def check(data):
    """Turn a theme file's contents into a theme. Raises ValueError saying what is wrong."""
    if not isinstance(data, dict) or data.get("format", FORMAT) != FORMAT:
        raise ValueError("it is not a SlangPlayer theme")
    if data.get("version", 1) != 1:
        raise ValueError("it needs a newer SlangPlayer")
    name = data.get("name")
    name = " ".join("".join(c for c in name if c.isprintable()).split())[:40] \
        if isinstance(name, str) else ""
    if not name:
        raise ValueError("it has no name")
    given, colors = data.get("colors"), {}
    for key in COLORS:
        value = given.get(key) if isinstance(given, dict) else None
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError(f"the {key.replace('_', ' ')} color is missing")
        colors[key] = tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
    if contrast(colors["text"], colors["background"]) < 1.6:
        raise ValueError("its text would be unreadable")
    image, back = None, data.get("background")
    if back is not None:
        if not isinstance(back, dict) or not isinstance(back.get("image"), str):
            raise ValueError("its picture is damaged")
        m = re.match(r"data:image/(?:jpeg|png);base64,", back["image"])
        try:
            image = base64.b64decode(back["image"][m.end():], validate=True) if m else b""
        except ValueError:
            image = b""
        if image[:3] != b"\xff\xd8\xff" and image[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError("its picture is damaged")
    return {"name": name, "colors": colors, "corners": _whole(data, "corners", 0, 16, 6),
            "selection": "bar" if data.get("selection") == "bar" else "fill",
            "image": image, "dim": _whole(back or {}, "dim", 0, 95, 50),
            "panel_opacity": _whole(data, "panel_opacity", 20, 100, 100)}


def load(path):
    try:
        if os.path.getsize(path) > MAX_FILE:
            raise ValueError("the file is too large")
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as e:
        raise ValueError("the file could not be read") from e
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as e:
        raise ValueError("it is not a SlangPlayer theme") from e
    return check(data)


def load_named(path):
    """Load a theme. If nobody named it in the Theme Maker, name it after its file."""
    theme = load(path)
    if theme["name"].casefold() == UNNAMED:
        stem = os.path.splitext(os.path.basename(path))[0]
        # A browser adds "(1)" when it saves the same name again.
        name = " ".join(re.sub(r"\s*\(\d+\)$", "", stem).replace("_", " ").split())[:40]
        if name and name.isprintable() and name.casefold() != UNNAMED:
            theme["name"] = name[0].upper() + name[1:]
    return theme


class Themes:
    def __init__(self, data_folder):
        self.folder = os.path.join(data_folder, "themes")
        with open(BUILT_IN, encoding="utf-8") as f:
            self.built_in = [load(SNAKE)] + [check(t) for t in json.load(f)]
        self.imported = []          # (path, name); pictures are only loaded when used
        self.on_cards = []          # the same, for files in a Themes folder that were not used yet
        self.refresh()

    def refresh(self):
        self.imported = []
        try:
            names = sorted(os.listdir(self.folder))
        except OSError:
            return
        for n in names:
            if n.endswith(".pstheme") and not n.startswith("."):
                path = os.path.join(self.folder, n)
                try:
                    self.imported.append((path, load(path)["name"]))
                except ValueError as e:
                    print(f"theme {n}: {e}", flush=True)

    def look_on_cards(self, roots):
        """Find the theme files in a folder called Themes on each storage card."""
        self.on_cards, known = [], None
        for root in roots:
            try:
                folders = [os.path.join(root, n) for n in os.listdir(root) if n.lower() == "themes"]
                paths = [os.path.join(f, n) for f in folders if os.path.isdir(f)
                         for n in sorted(os.listdir(f), key=str.lower)
                         if n.lower().endswith(".pstheme") and not n.startswith(".")]
            except OSError:
                continue
            for path in paths[:MOST]:
                if known is None:
                    known = self.built_in + [self.get("file:" + os.path.basename(p))
                                             for p, _n in self.imported]
                try:
                    theme = load_named(path)
                except ValueError as e:
                    print(f"theme {path}: {e}", flush=True)
                    continue
                if theme not in known:
                    known.append(theme)
                    self.on_cards.append((path, theme["name"]))

    def choices(self):
        """Rows of (id, name, where it is from). The id is what the settings remember."""
        return [(t["name"], t["name"], "") for t in self.built_in] + [
            ("file:" + os.path.basename(p), n, "Imported") for p, n in self.imported] + [
            ("card:" + p, n, "SD card") for p, n in self.on_cards]

    def get(self, which):
        if isinstance(which, str) and which.startswith("card:"):
            try:
                return load_named(which[5:])
            except ValueError as e:
                print(f"theme: {e}", flush=True)
        if isinstance(which, str) and which.startswith("file:"):
            try:
                return load(os.path.join(self.folder, os.path.basename(which[5:])))
            except ValueError as e:
                print(f"theme: {e}", flush=True)
        return next((t for t in self.built_in if t["name"] == which), self.built_in[0])

    def add(self, path):
        """Import a theme file. Returns its id. The same name replaces the older import."""
        name = load_named(path)["name"]
        stem = re.sub(r"[^\w-]+", "_", name).strip("_").lower() or "theme"
        target = os.path.join(self.folder, stem + ".pstheme")
        try:
            os.makedirs(self.folder, exist_ok=True)
            with open(path, "rb") as f:
                raw = f.read(MAX_FILE + 1)
            data = json.loads(raw.decode("utf-8-sig"))
            if data["name"] != name:
                raw = json.dumps({**data, "name": name}).encode()
            with open(target + ".new", "wb") as f:
                f.write(raw)
            os.replace(target + ".new", target)
        except OSError as e:
            raise ValueError("it could not be saved") from e
        self.refresh()
        return "file:" + os.path.basename(target)

    def remove(self, which):
        try:
            os.unlink(os.path.join(self.folder, os.path.basename(which[5:])))
        except OSError as e:
            print(f"theme: {e}", flush=True)
        self.refresh()
