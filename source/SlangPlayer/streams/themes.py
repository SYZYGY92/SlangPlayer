"""Built-in themes, and themes imported from .pstheme files made with the Theme Maker."""

import base64
import json
import os
import re

from .framing import MOST as LARGEST, Framing

COLORS = ["background", "panel", "line", "select", "select_text", "accent", "visual", "text", "soft", "warn"]
# What can be made transparent, besides the header and the background picture, which have older names of their own.
CLEAR = ["text", "soft", "accent", "visual", "select", "select_text", "line", "warn", "art", "menu", "shadow"]
LOOKS = ["smooth", "arcade", "dots"]        # the two in large dots belong to the hidden game
UNNAMED = "my theme"                # what the Theme Maker calls a theme at first
FORMAT = "pocket-streams-theme"        # the old name of the app, kept so older theme files work
MAX_FILE = 4 * 1024 * 1024
MOST = 100                          # theme files read from one card
HERE = os.path.dirname(os.path.abspath(__file__))
BUILT_IN = os.path.join(HERE, "themes.json")
SNAKE = os.path.join(HERE, "snake.pstheme")        # has a picture, so it has its own file
HIDDEN = [os.path.join(HERE, n) for n in ("arcade.pstheme", "dot_matrix.pstheme")]


def _light(color):
    parts = [c / 255 for c in color]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    """How well two colors can be told apart, from 1 to 21."""
    high, low = sorted((_light(a[:3]), _light(b[:3])), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _number(data, key, low, high, default):
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        raise ValueError(f"{key} is not a number")
    return max(low, min(high, value))


def _whole(data, key, low, high, default):
    return int(_number(data, key, low, high, default))


def readable(theme):
    """Whether the text can be told from the background."""
    solid, colors = theme["opacity"].get("text", 100), theme["colors"]
    return contrast([(t * solid + b * (100 - solid)) // 100 for t, b in zip(colors["text"], colors["background"])],
                    colors["background"]) >= 1.6


def _picture(text):
    m = re.match(r"data:image/(?:jpeg|png);base64,", text) if isinstance(text, str) else None
    try:
        image = base64.b64decode(text[m.end():], validate=True) if m else b""
    except ValueError:
        image = b""
    if image[:3] != b"\xff\xd8\xff" and image[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("its picture is damaged")
    return image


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
        if key == "visual" and value is None:
            continue            # then it is the accent
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError(f"the {key.replace('_', ' ')} color is missing")
        colors[key] = tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
    colors.setdefault("visual", colors["accent"])
    seen = data.get("opacity") if isinstance(data.get("opacity"), dict) else {}
    opacity = {key: _whole(seen, key, 0, 100, 100) for key in CLEAR if key in seen}
    opacity["panel"] = _whole(data, "panel_opacity", 0, 100, 100)
    if not readable({"colors": colors, "opacity": opacity}):
        raise ValueError("its text would be unreadable")
    image, back = None, data.get("background")
    if back is not None:
        if not isinstance(back, dict):
            raise ValueError("its picture is damaged")
        image = _picture(back.get("image"))
    return {"name": name, "colors": colors, "opacity": opacity, "corners": _whole(data, "corners", 0, 16, 6),
            "selection": "bar" if data.get("selection") == "bar" else "fill",
            "image": image, "dim": _whole(back or {}, "dim", 0, 95, 50),
            "look": data["look"] if data.get("look") in LOOKS else "smooth"}


def to_change(data):
    """The theme in a file's contents with all that the editor needs: its whole "picture" and the "framing" of that. The
    "image" is only what a screen of this shape shows of it, ready made. A visual without a color of its own has none
    here, so that it follows the accent."""
    theme, back = check(data), data.get("background") or {}
    colors = {key: color for key, color in theme["colors"].items() if key in data["colors"]}
    picture, framing = theme["image"], Framing()
    if "picture" in back:
        try:
            picture = _picture(back["picture"])
            framing = Framing(_number(back, "zoom", 0, LARGEST, 100), _number(back, "x", -1000, 1000, 50),
                              _number(back, "y", -1000, 1000, 50), _whole(back, "blur", 0, 100, 0))
        except ValueError as e:
            print(f"theme {theme['name']}: {e}", flush=True)
    return {**theme, "colors": colors, "picture": picture, "framing": framing}


def contents(theme, image=None):
    """The contents of a file for a theme from the editor, like those that the Theme Maker and SlangPlayer for Android
    write. image is its picture as this screen shows it, if that is not just the middle of the whole one."""
    def packed(raw):
        return f"data:image/{'png' if raw[0] == 0x89 else 'jpeg'};base64," + base64.b64encode(raw).decode()
    data = {"format": FORMAT, "version": 1, "name": theme["name"],
            "colors": {key: "#%02x%02x%02x" % color for key, color in theme["colors"].items()},
            "corners": theme["corners"], "selection": theme["selection"],
            "panel_opacity": theme["opacity"].get("panel", 100),
            "opacity": {key: solid for key, solid in theme["opacity"].items() if key != "panel" and solid < 100}}
    if theme["look"] != "smooth":
        data["look"] = theme["look"]
    if theme["picture"]:
        back, framing = {"image": packed(image or theme["picture"]), "dim": theme["dim"]}, theme["framing"]
        if image:
            back.update(picture=packed(theme["picture"]), zoom=round(framing.zoom, 2), x=round(framing.x, 2),
                        y=round(framing.y, 2), blur=framing.blur)
        data["background"] = back
    return data


def read(path):
    """The contents of a theme file as they are."""
    try:
        if os.path.getsize(path) > MAX_FILE:
            raise ValueError("the file is too large")
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except OSError as e:
        raise ValueError("the file could not be read") from e
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as e:
        raise ValueError("it is not a SlangPlayer theme") from e


def load(path):
    return check(read(path))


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
            self.files = {t["name"]: t for t in [read(SNAKE)] + json.load(f) + [read(p) for p in HIDDEN]}
        self.built_in = [check(t) for t in self.files.values()]
        self.found = False          # the hidden game was found, which also opens its two themes
        self.known = {}             # the themes in files that were read, by path, with what tells whether they changed
        self.imported = []          # (path, name); pictures are only loaded when used
        self.on_cards = []          # the same, for files in a Themes folder that were not used yet
        self.refresh()

    def stock(self):
        return self.built_in if self.found else self.built_in[:-len(HIDDEN)]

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
                    self.imported.append((path, self.load(path)["name"]))
                except ValueError as e:
                    print(f"theme {n}: {e}", flush=True)

    def load(self, path):
        """The theme in a file, which is only read again if it has changed. It can have a large picture."""
        try:
            about = os.stat(path)
        except OSError as e:
            raise ValueError("the file could not be read") from e
        state = about.st_mtime_ns, about.st_size
        if path not in self.known or self.known[path][0] != state:
            self.known[path] = state, load_named(path)
        return self.known[path][1]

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
                    theme = self.load(path)
                except ValueError as e:
                    print(f"theme {path}: {e}", flush=True)
                    continue
                if theme not in known:
                    known.append(theme)
                    self.on_cards.append((path, theme["name"]))

    def choices(self):
        """Rows of (id, name, where it is from). The id is what the settings remember."""
        hidden = self.built_in[-len(HIDDEN):]
        return [(t["name"], t["name"], "Unlocked" if t in hidden else "") for t in self.stock()] + [
            ("file:" + os.path.basename(p), n, "Added") for p, n in self.imported] + [
            ("card:" + p, n, "SD card") for p, n in self.on_cards]

    def path(self, which):
        """Where the file of a theme is, or None for a stock theme."""
        kind, _, rest = str(which).partition(":")
        return rest if kind == "card" else os.path.join(self.folder, os.path.basename(rest)) if kind == "file" else None

    def get(self, which):
        path = self.path(which)
        if path:
            try:
                return self.load(path)
            except ValueError as e:
                print(f"theme: {e}", flush=True)
        return next((t for t in self.built_in if t["name"] == which), self.built_in[0])

    def file(self, which):
        """The contents of the file that this theme comes from."""
        path = self.path(which)
        if path:
            try:
                return read(path)
            except ValueError as e:
                print(f"theme: {e}", flush=True)
        return self.files[self.get(which)["name"]]

    def added(self, which):
        """Whether this is one of the themes in the app's own folder, which can be changed and deleted."""
        return any(path == self.path(which) for path, _name in self.imported)

    def saved(self, name):
        """The id of an added theme with this name, or None."""
        return next(("file:" + os.path.basename(p) for p, n in self.imported if n.casefold() == name.casefold()), None)

    def unused(self, name):
        """This name for a new theme, with a number if an added one is called so already."""
        new, n = name[:40], 1
        while self.saved(new):
            n += 1
            new = f"{name[:36]} {n}"
        return new

    def add(self, path):
        """Import a theme file. Returns its id. The same name replaces the older import."""
        name = load_named(path)["name"]
        return self.keep({**read(path), "name": name})

    def keep(self, data):
        """Save a theme in the app's own folder. Returns its id. Only one with the same name is replaced."""
        name, text = check(data)["name"], json.dumps(data)
        if len(text) > MAX_FILE:
            raise ValueError("its picture is too large")
        stem, n = re.sub(r"[^\w-]+", "_", name).strip("_").lower() or "theme", 1
        target = self.path(self.saved(name)) or os.path.join(self.folder, stem + ".pstheme")
        while not self.saved(name) and os.path.exists(target):
            n += 1
            target = os.path.join(self.folder, f"{stem}_{n}.pstheme")
        try:
            os.makedirs(self.folder, exist_ok=True)
            with open(target + ".new", "w", encoding="utf-8") as f:
                f.write(text)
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
