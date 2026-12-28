"""The editor for themes on the screen: a preview at the left, and the lines of draft.py at the right."""

import math
import os
import time
from types import SimpleNamespace

from . import gfx as G, library, themes
from .art import find
from .draft import EDITOR, SCREEN, Draft, code, color_of
from .framing import Fit, Framing, limit
from .lists import Item, Menu
from .pictures import SIDE
from .visual_view import VisualView

SEEN = .9                           # seconds that nothing but the picture and one line is seen after a change of it
PAGE = 8                            # lines that L2 and R2 move
SPEED = 420                         # dots that the right stick moves the picture in a second
VIEW = 12, 48, 262, 392             # where the preview is, as (x, y, w, h)
LINES = 286, 44, 334, 400           # and the lines
BARS = SimpleNamespace(bands=[.55, .9, .74, .8, .5, .62, .38, .45, .3, .2],
                       caps=[.63, 1, .92, .88, .63, .8, .46, .58, .48, .28])


def between(colors, part):
    """The color at a part of the way along several ones, which are all as long."""
    at = part * (len(colors) - 1)
    n = min(int(at), len(colors) - 2)
    return tuple(round(a + (b - a) * (at - n)) for a, b in zip(colors[n], colors[n + 1]))


class ThemePage:
    """Opens the editor for a theme. One that was added is changed, and a stock theme is copied. page is the one to
    begin with, if it is not the first. picture is another one for the theme, with its transparency. It is out of focus
    by at least as much as blur."""

    def __init__(self, app, which, page="", picture=None, blur=0):
        self.app, self.g, self.looks = app, app.g, app.looks
        self.old = which if self.looks.themes.added(which) else None
        theme = themes.to_change(self.looks.themes.file(which))
        self.kept = self.about(theme)           # what its "image" was made of
        theme["framing"] = theme["framing"]._replace(blur=max(blur, theme["framing"].blur))
        if not self.old:
            theme["name"] = self.looks.themes.unused(f"My {theme['name']}")
        self.raw = self.whole = self.drawn = self.how = None        # the picture as a file, opened, and ready to draw
        self.quick = page == "picture" and not theme["picture"]     # it is only there for a picture to be chosen
        self.reframed = False       # the page of the picture was left with Done
        self.alone, self.moved = 0.0, False     # until when the picture is seen alone, and whether the stick moved it
        self.last = time.monotonic()            # when tick() was called last
        self.first = {}             # the first line on the screen of each page
        self.draft = Draft(theme, self.looks.themes.found, self.ask, self.measure)
        if picture:
            self.draft.take(*picture, blur)
            self.draft.direct = True
        elif page:
            self.draft.open(page, direct=True)

    def close(self):
        self.g.forget(self.drawn)
        self.g.pictures.discard(self.whole)
        self.drawn = self.whole = None
        self.looks.close_editor()

    # -- the picture -------------------------------------------------------

    def measure(self, raw):
        """Open a picture, if it is not the one that is open. Returns its size, or None if it cannot be opened."""
        if raw is not self.raw:
            self.g.pictures.discard(self.whole)
            self.raw, self.whole, self.how = raw, self.g.pictures.open(raw, SIDE), None
        return self.whole and self.g.pictures.size(self.whole)

    def ready(self):
        """What to draw the picture with, made anew if it is another one or if its blur has changed."""
        theme = self.draft.theme
        if not theme["picture"] or not self.measure(theme["picture"]):
            return None
        blur, dots = theme["framing"].blur, theme["look"] != "smooth"
        if self.how != (blur, dots):
            self.g.forget(self.drawn)
            self.how = blur, dots
            self.drawn = self.g.adopt(self.g.pictures.blurred(self.whole, blur), sharp=dots and not blur)
        return self.drawn

    @staticmethod
    def about(theme):
        """All that decides what is seen of its picture."""
        return theme["picture"], theme["framing"], theme["colors"]["background"]

    def as_shown(self):
        """The picture as a file that shows what this screen does, or None if that is just the middle of it."""
        theme, pictures = self.draft.theme, self.g.pictures
        if theme["framing"] == Framing():
            return None
        if self.about(theme) == self.kept:
            return theme["image"]
        fit = self.draft.fit
        soft = fit and pictures.blurred(self.whole, theme["framing"].blur)
        if not soft:
            return None
        flat = pictures.framed(soft, fit.place, fit.size, *SCREEN, self.draft.color("background"))
        pictures.discard(soft)
        return pictures.file(flat, 88)

    # -- what is asked -----------------------------------------------------

    def ask(self, what):
        {"name": self.ask_name, "code": self.ask_code, "picture": self.choose_picture}[what]()

    def ask_name(self):
        def done(name):
            name = " ".join(name.split())[:40]
            if not name:
                return "Type a name for the theme"
            self.draft.set(name=name)
        self.app.ask("Name of the theme", self.draft.theme["name"], done)

    def ask_code(self):
        def done(typed):
            color = color_of(typed)
            if not color:
                return "A color code looks like #37ff00"
            self.draft.type_code(color)
        self.app.ask("Color code", code(self.draft.color(self.draft.part)), done)

    def choose_picture(self, folder=None, came=None):
        """A menu of the folders and pictures in a folder, or of the cards. came is the folder that was left for it."""
        rows, cards = [], [row["path"] for row in library.list_folder(None)]
        if folder is None and len(cards) == 1:
            folder = cards[0]
        try:
            rows = [row for row in library.list_folder(folder) if row["kind"] in ("folder", "image")]
        except OSError as e:
            print(f"folder: {e}", flush=True)

        def back():
            if folder is not None and [folder] != cards:
                self.choose_picture(None if folder in cards else os.path.dirname(folder), folder)
            elif self.quick:
                self.close()
        items = [Item(row["name"], lambda row=row: self.choose_picture(row["path"]), "▸")
                 if row["kind"] == "folder" else
                 Item(row["name"], lambda row=row: self.take(row["path"])) for row in rows]
        self.app.menu = Menu(library.nice_path(folder) if folder else "Choose a picture",
                             items or [Item("No pictures here", lambda: (self.app.close_menu(), back()))],
                             next((n for n, row in enumerate(rows) if row["path"] == came), 0), on_cancel=back)

    def take(self, path):
        self.app.close_menu()
        self.app.say("Opening the picture…")
        self.app.screen.draw()
        raw = next(find(path), None)
        raw = raw and self.g.pictures.packed(raw, self.draft.color("background"))
        if raw and self.measure(raw):
            self.app.say("")
            self.draft.take(raw)
            self.draft.direct |= self.quick
            self.quick = False
        else:
            self.app.say("That picture could not be opened")
            if self.quick:
                self.close()

    def save(self):
        draft, app = self.draft, self.app
        name, kept = draft.theme["name"], self.looks.themes
        if not themes.readable(draft.theme):
            return app.say("That text could not be read. Change its color or its transparency.")

        def keep():
            app.say("Saving…")
            app.screen.draw()
            try:
                which = kept.keep(themes.contents(draft.theme, draft.theme["picture"] and self.as_shown()))
            except ValueError as e:
                return app.say(f"Not saved: {e}")
            if self.old and self.old != which:
                kept.remove(self.old)
            self.looks.saved(which, self.reframed)
            self.close()
            app.say("Theme saved")
        other = kept.saved(name)
        if other in (None, self.old):
            keep()
        else:
            app.confirm(f"There is a theme called {name}. Replace it?", "Replace it", keep)

    def leave(self):
        if self.draft.inside:
            if self.draft.undo():
                self.close()
        elif self.draft.theme == self.draft.before:
            self.close()
        else:
            self.app.confirm("Leave without saving your theme?", "Leave", self.close, "Stay")

    # -- buttons -----------------------------------------------------------

    def help(self):
        act = "A Change" if self.draft.fields()[self.draft.at].act else "D-pad Change"
        if self.draft.page == "picture" and self.draft.fit:
            return act, "L1/R1 Zoom", "R-stick Move", "START Done", "B Cancel"
        return (act, "START Done", "B Cancel") if self.draft.inside else (act, "START Save", "B Back")

    def move(self, x, y, _fresh):
        draft = self.draft
        fields, self.alone = draft.fields(), 0
        if y:
            draft.at = (draft.at + y) % len(fields)
        elif fields[draft.at].slide:
            field = fields[draft.at]
            field.slide(limit(field.amount + x * field.step, 0, 1))
            self.look()

    def look(self, moved=False):
        """The picture is changed, so show it for a moment without the lines that lie over it."""
        self.alone, self.moved = time.monotonic() + SEEN, moved

    def button(self, name):
        draft, self.alone, self.quick = self.draft, 0, False
        fields = draft.fields()
        if name in ("L2", "R2"):
            draft.at = limit(draft.at + (PAGE if name == "R2" else -PAGE), 0, len(fields) - 1)
        elif name in ("L1", "R1") and draft.page == "picture" and draft.fit:
            draft.at = 0
            draft.zoom(draft.fit.amount + (.05 if name == "R1" else -.05))
            self.look()
        elif name == "A" and fields[draft.at].act:
            fields[draft.at].act()
        elif name in ("A", "START") and draft.inside:
            self.reframed |= draft.page == "picture"
            draft.keep()
        elif name == "START":
            self.save()
        elif name in ("B", "SELECT", "MENU"):
            self.leave()

    def tick(self, now):
        """Let the right stick move the picture. Returns how long it can wait until the next time."""
        since, self.last = min(.1, now - self.last), now
        if self.alone and now >= self.alone:
            self.alone, self.app.dirty = 0, True
        if self.draft.page != "picture" or not self.app.pad:
            return 1
        x, y = (way if abs(way) > .2 else 0 for way in (self.app.pad.sticks["rx"], self.app.pad.sticks["ry"]))
        if not (x or y):
            return 1
        self.draft.push(x * SPEED * since, y * SPEED * since)
        self.look(True)
        self.app.touch()
        return .015

    # -- drawing -----------------------------------------------------------

    def draw(self):
        g, draft = self.g, self.draft
        fields, framing = draft.fields(), draft.page == "picture"
        x, y, wide, high = LINES
        if framing:
            self.behind(0, 0, G.W, G.H)
            if not self.alone:
                g.box(x - 14, 38, G.W - x + 14, 412, G.weaker(G.BG, 88))
        else:
            self.preview()
        right = self.app.screen.bar(snake=False)
        at = 16 + g.text(draft.title, 16, 19, 17) + 16
        g.text(draft.theme["name"], at, 19, 13, G.SOFT, room=right - at)

        tall = [36 if field.amount is None else 50 for field in fields]
        first = min(self.first.get(draft.page, 0), draft.at)
        while sum(tall[first:draft.at + 1]) > high:
            first += 1
        while first and sum(tall[first - 1:]) <= high:
            first -= 1
        self.first[draft.page] = first
        for n in range(first, len(fields)):
            if y + tall[n] > LINES[1] + high:
                break
            if not (framing and self.alone) or n == draft.at and not self.moved:
                self.line(fields[n], x, y, wide, tall[n], n == draft.at)
            y += tall[n]
        if sum(tall) > high and not (framing and self.alone):
            size = high * high // sum(tall)
            g.box(x + wide + 5, LINES[1], 3, high, G.GROOVE)
            g.box(x + wide + 5, LINES[1] + high * sum(tall[:first]) // sum(tall), 3, size, G.SOFT)

    def line(self, field, x, y, wide, tall, on):
        g = self.g
        if on:
            g.box(x, y, wide, tall - 2, G.SELECT, G.CORNERS)
        main, soft = (G.SELECT_TEXT, G.SELECT_TEXT) if on else (G.TEXT, G.SOFT)
        middle, right = y + (17 if field.amount is None else 15), x + wide - 12
        if field.color:
            g.box(right - 42, middle - 12, 42, 24, field.color, 5)
            g.frame(right - 42, middle - 12, 42, 24, soft, 5, 1)
            right -= 54
        right -= g.text(field.value, right, middle, 13, soft, "right") + 12
        g.text(field.name, x + 12, middle, 15, main, room=right - x - 12)
        if field.amount is not None:
            self.slider(field, x + 20, y + 35, wide - 40)

    def slider(self, field, x, y, wide):
        g, at = self.g, x + round(wide * field.amount)
        if field.track:
            for n in range(0, wide, 3):
                color = between(field.track, n / wide)
                g.box(x + n, y - 5, 3, 10, color if len(color) > 3 else (*color, 255))
            g.box(at - 9, y - 9, 18, 18, G.BLACK, 9)
            g.box(at - 7, y - 7, 14, 14, G.WHITE, 7)
            return
        percent = 100 if field.slide else 35
        g.box(x, y - 3, wide, 6, G.weaker(G.SOFT, 35), 3)
        if field.slide:
            g.box(x, y - 3, at - x, 6, G.ACCENT, 3)
        g.box(at - 8, y - 8, 16, 16, G.weaker(G.ACCENT, percent), 8)

    def behind(self, x, y, w, h):
        """What lies behind everything in the theme, for a part of the screen."""
        g, theme, picture = self.g, self.draft.theme, self.ready()
        color = self.draft.color("background")
        g.box(x, y, w, h, (*color, 255))
        if picture:
            fit = Fit(theme["framing"], self.measure(theme["picture"]), (w, h))
            g.picture_in(picture, (x, y, w, h), fit.place, fit.size)
            g.box(x, y, w, h, (*color, theme["dim"] * 255 // 100))

    def preview(self):
        """What the app would look like. It shows the part that is being changed."""
        g, theme, part, (x, y, w, h) = self.g, self.draft.theme, self.draft.shown, VIEW
        g.set_colors({**theme, "colors": {**theme["colors"], "visual": self.draft.color("visual")}})
        self.behind(*VIEW)
        g.panel(x, y, w, 36)
        wide = g.text("Streams", x + 12, y + 17, 15)
        g.box(x + 12, y + 33, wide, 3, G.ACCENT)
        g.text("Library", x + 26 + wide, y + 17, 15, G.SOFT, room=w - 78 - wide)
        g.signs.draw("snake", x + w - 27, y + 18, 35, G.TEXT, G.WARN)
        if part in ("visual", "art"):
            self.sample_player(x + 12, y + 52, w - 24)
        else:
            for n, name in enumerate(("A selected line", "What is playing", "Another line")):
                self.sample_line(name, x + 6, y + 42 + 36 * n, w - 12, n)
        low = y + h - 74
        g.box(x, low, w, 1, G.LINE)
        g.text("What is playing", x + 14, low + 27, 15, room=w - 130)
        at = x + 14 + g.text("Playing", x + 14, low + 49, 13, G.ACCENT, room=70) + 12
        g.text("Warning", at, low + 49, 13, G.WARN, room=x + w - 114 - at)
        g.signs.draw("heart", x + w - 92, low + 37, 31, G.ACCENT, G.WARN, G.shadow(G.ACCENT))
        g.signs.disc(x + w - 40, low + 37, G.SELECT, G.shadow(G.SELECT))
        g.signs.draw("play", x + w - 40, low + 37, 20, G.ink(G.SELECT_TEXT, G.SELECT))
        if part == "menu":
            self.sample_menu(x + 24, y + 126, w - 48)
        if G.LOOK == "arcade":
            g.boxes([(x, top, w, 1) for top in range(y, y + h, 3)], (0, 0, 0, 66))
        g.set_colors(EDITOR)
        g.frame(x - 1, y - 1, w + 2, h + 2, G.LINE, 0, 1)

    def sample_line(self, name, x, y, wide, n):
        g, main = self.g, (G.SELECT_TEXT, G.ACCENT, G.TEXT)[n]
        if n == 0:
            g.box(x, y, wide, 34, G.SELECT, G.CORNERS)
            if G.STYLE == "bar":
                g.box(x, y + 7, 4, 20, G.ACCENT, G.rounded(2))
        used = g.text("Small text", x + wide - 10, y + 17, 13, G.SOFT if n else main, "right", 100)
        g.text(name, x + 14, y + 17, 15, main, room=wide - used - 32)

    def sample_player(self, x, y, wide):
        """Album art, made up here, and a visual."""
        g, side = self.g, wide * 2 // 5
        for n in range(side):
            far = max(0, G.CORNERS - n - .5, n + .5 - side + G.CORNERS)         # into the round corners
            less = round(G.CORNERS - math.sqrt(G.CORNERS ** 2 - far ** 2))
            g.box(x + less, y + n, side - 2 * less, 1, (*between([G.SELECT[:3], G.WARN[:3]], n / side), G.ART))
        g.text("♪", x + side // 2, y + side // 2, 24, (255, 255, 255, G.ART), "centre")
        VisualView(g, BARS).draw("bars", x + side + 14, y, wide - side - 14, side)

    def sample_menu(self, x, y, wide):
        g = self.g
        self.app.screen.dim(60, *VIEW)
        g.box(x, y, wide, 124, G.MENU, G.CORNERS)
        g.frame(x, y, wide, 124, G.LINE, G.CORNERS)
        g.text("A menu", x + 16, y + 22, 13, G.SOFT)
        g.text("What can be chosen", x + 16, y + 56, 15, room=wide - 32)
        used = g.text("On", x + wide - 16, y + 92, 15, G.ACCENT, "right")
        g.text("Another line", x + 16, y + 92, 15, room=wide - 44 - used)

