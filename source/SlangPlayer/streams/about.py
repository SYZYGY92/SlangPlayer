"""What About says."""

import os

from . import VERSION
from .lists import many
from .snake import FEATS

LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.txt")
SNAKE_WIDE = 20             # columns of the letter art that are the snake


class Page:
    """Text to read and scroll. Lines are (style, text), and screen.py knows the styles."""

    SHOWN = 15

    def __init__(self, heading, lines):
        self.heading, self.lines, self.top = heading, lines, 0

    def move(self, by):
        self.top = max(0, min(self.top + by, len(self.lines) - self.SHOWN))


def _logo():
    """The letter art. Each line of the page holds two rows of it."""
    try:
        with open(LOGO, encoding="utf-8") as f:
            rows = f.read().rstrip("\n").split("\n")
    except OSError:
        return []
    rows += [""] * (len(rows) % 2)
    return [("art", "\n".join(rows[n:n + 2])) for n in range(0, len(rows), 2)]


def _game(store):
    """What was reached in the hidden game. Nothing here tells of it before it is found."""
    if not store.feats:
        return []
    scores = [("title", "High scores")] + [("score", n) for n in range(len(store.scores))] if store.scores else []
    return scores + [("title", f"Achievements   {len(store.feats)} of {len(FEATS)}")] + [
        line for key, title, how, _done in FEATS for line in (("feat", (key in store.feats, title)), ("how", how))]


def about(app):
    store = app.store
    parts = [
        ("title", f"SlangPlayer v{VERSION}"),
        ("text", "Plays web audio streams and the music on your SD cards."),
        ("text", "Made for the Anbernic RG35XX Pro with muOS."),
        ("title", "Developer"),
        ("text", "SYZYGY92"),
        ("text", "github.com/SYZYGY92/SlangPlayer"),
        ("title", "On this device"),
        ("item", many(len(store.streams), "saved stream")),
        ("item", many(len(app.index.entries), "song") + " in the Library"),
        ("item", many(len(store.playlists) - 1, "playlist")),
        *_game(store),
        ("title", "Buttons"),
        ("item", "A plays or opens, B goes back, and Y shows what is playing."),
        ("item", "X adds a stream or folder, searches the Library, and stops what is playing."),
        ("item", "L1 and R1 switch tabs, or tracks while playing. L2 and R2 move a page in lists."),
        ("item", "While something plays, Y shows only the visual, L2 changes it, and R2 is for favorites."),
        ("item", "START pauses. Holding it for a second stops and clears. SELECT opens the menu."),
        ("item", "While a song plays, pressing the left stick is for shuffle, and pressing the right one for repeat."),
        ("title", "Your own themes"),
        ("text", "The end of the Theme menu has an editor for colors, transparency and background pictures."),
        ("text", "Buttons are a slow way to pick colors, so there is also the Theme Maker, a page for any web browser. "
                 "You find it next to the download on GitHub. All themes work here and on Android."),
        ("title", "If something does not play"),
        ("text", "Quit the app, then look for the reason in the file launch.log in this folder:"),
        ("text", "MUOS/application/SlangPlayer/data"),
        ("text", f"Player: {app.engine.props.get('mpv-version') or 'not running'}"),
        ("title", "Credits"),
        ("text", "Sound by mpv. The font is DejaVu Sans.")]
    lines = _logo()
    for style, text in parts:
        if style == "title" and lines:
            lines.append(("text", ""))
        if style in ("text", "item"):
            lines += [("more" if n and style == "item" else style, part)
                      for n, part in enumerate(app.g.wrap(text, 15, 490, 20))]
        else:
            lines.append((style, text))
    return Page("About", lines)
