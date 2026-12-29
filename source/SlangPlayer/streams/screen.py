"""Draws the lists, the player, the menus, and what is around them."""

import math
import time

from . import gfx as G
from .about import SNAKE_WIDE, Page
from .art import LARGE, SMALL, STRIP
from .signs import DOTS
from .snake_view import SnakeView
from .visual_view import VisualView

TOP, ROW, SHOWN = 44, 36, 9         # where lists begin, how high a line is, and how many of them fit
HIGH = {24: 32, 17: 25, 15: 22, 13: 19}     # of a line of text in the player
# What is left out first if there is no room for all hints, as with the wide letters of the hidden looks.
SPARE = ["L1/R1 Cursor", "A Type", "D-pad Level", "X Reset", "L2 Visual", "D-pad Skip"]
STATES = {"stopped": "Finished", "connecting": "Connecting…", "reconnecting": "Reconnecting…",
          "buffering": "Buffering…", "playing": "Playing", "paused": "Paused"}


def clock(seconds):
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def beats(part):
    """How many beats there were after a part of the time that SELECT is held for the game, from 0 to 1. They come
    faster and faster."""
    return part * (14 + 9 * part)


class Screen:
    def __init__(self, app):
        self.app, self.g = app, app.g
        self.visual = VisualView(app.g, app.visual)
        self.snakes = SnakeView(app.g)
        self.laid, self.places = None, []           # which hints were laid out last, and where each of them is

    def draw(self):
        app = self.app
        if app.game:
            app.game.draw()
        else:
            self.under()
            if app.page:
                self.page(app.page)
            elif app.menu:
                self.menu(app.menu)
            if not app.bare or app.keyboard or app.page or app.menu or app.full:
                self.hints(self.help())
            if app.message:
                self.message(app.message)
        self.g.end()

    def under(self):
        """All that a menu or a page can lie on."""
        app, g = self.app, self.g
        g.begin(app.looks.backdrop(), app.store.settings["fade"])
        if app.keyboard:
            app.keyboard.draw(g)
            if app.keyboard.on_change:
                self.results(app.keyboard.bottom)
        elif app.full:
            app.full.draw()
        elif app.bare:
            self.visual.draw(app.store.settings["visual"], 0, 0, G.W, G.H)
            if app.engine.state == "error" or app.streaming and app.engine.state in ("connecting", "reconnecting"):
                g.text(self.status(), 320, 440, 17, G.WARN if app.engine.state == "error" else G.ACCENT, "centre", 600)
        else:
            self.header()
            if app.in_player:
                self.player(app.current())
            else:
                self.list()
                self.strip(app.current())

    def behind(self):
        """What is on the screen now, out of focus, for behind the game."""
        self.under()
        if not self.app.bare:
            self.hints(self.help())
        return self.g.snapshot(4)

    # -- what the buttons do -----------------------------------------------

    def help(self):
        app = self.app
        if app.keyboard:
            return "A Type", "B Delete", "X Space", "Y Shift", "L1/R1 Cursor", "START Done", "SELECT Cancel"
        if app.page:
            return "D-pad Scroll", "L2/R2 Page", "B Back"
        if app.menu:
            if app.menu.on_done:
                return "A Tick", "START Done", "B Cancel"
            return ("A Choose", "X Delete", "B Back") if app.menu.at in app.menu.deletes else ("A Choose", "B Back")
        if app.full:
            return app.full.help()
        if app.in_player:
            act = "A Retry" if app.engine.state == "error" else "A Pause" if app.sounding else "A Play"
            skip = ["D-pad Skip"] if app.engine.duration else []
            again = ["R3 Repeat"] if app.current()["local"] else []
            return [act, *skip, "Y Full screen", "L2 Visual", "R2 Favorite", *again, "SELECT Menu"]
        level = app.level
        act = ["A Play" if level.plays else "A Open"] if len(level) else []     # an empty list says itself what A does
        first = ["B Back", "X Type"] if app.searching else ["X Search"] if app.tab is app.songs else ["X Add"]
        return [*act, *first, "Y Playing", "L1/R1 Tabs", "SELECT Menu"]

    def hints(self, items):
        """The names of the buttons along the bottom."""
        g, wanted = self.g, (self.g.look, *items)
        if self.laid != wanted:
            self.laid, self.places = wanted, self.lay_out(list(items))
        g.panel(0, 450, G.W, 30)
        for key, left, what, right in self.places:
            g.text(key, left, 465, 13, G.ACCENT)
            g.text(what, right, 465, 13, G.SOFT, "right")

    def lay_out(self, items):
        """Where the hints begin and end. Without room for all, some are left out, but never the last."""
        g = self.g
        while len(items) > 2 and sum(g.width(item, 13) + 9 for item in items) > G.W - 15:
            items.remove(next((item for item in SPARE if item in items), items[-2]))
        x, spare, places = 12, G.W - 24 - sum(g.width(item, 13) for item in items), []
        for item in items:
            key, _, what = item.partition(" ")
            places.append((key, x, what, x + g.width(item, 13)))
            x += g.width(item, 13) + spare / max(1, len(items) - 1)
        return places

    # -- the bar at the top ------------------------------------------------

    def bar(self, snake=True):
        """The bar, and what is always at its right. Returns where that begins."""
        app, g, x = self.app, self.g, 628
        g.panel(0, 0, G.W, 38)
        if snake:
            self.snake(611, 19)
            x = 583
        if app.battery:
            g.battery(x - 30, 12, *app.battery)
            x -= 36
            x -= g.text(f"{app.battery[0]}%", x, 19, 13, G.SOFT, "right") + 12
        if app.streaming and app.wifi is not None:
            g.wifi(x - 22, 11, app.wifi)
            x -= 34
        if app.headphones:
            g.bluetooth(x - 16, 9)
            x -= 28
        return x - g.text(time.strftime("%H:%M"), x, 19, 15, G.SOFT, "right") - 14

    def snake(self, x, y):
        """The sign of the menu. While SELECT is held it grows a little, glows and pulses."""
        signs, grown = self.g.signs, self.app.grown
        if grown:
            pulse = math.cos(math.pi * beats(grown)) * min(1, grown * 5)
            light = G.weaker(G.ACCENT, max(0, int(55 * grown + 8 * pulse)))
            signs.glow(x, y, round(24 + 20 * grown + 2 * pulse), light)
            grown = .2 * grown + .03 * pulse
        signs.draw("snake", x, y, 35, G.TEXT, G.WARN, size=1 + grown)

    def header(self):
        app, g, right = self.app, self.g, self.bar()
        if app.in_player:
            self.visual.small(16, 11)
            x = 42 + g.text("Now Playing", 42, 19, 17) + 14
            g.signs.draw("equalizer", right - 9, 19, 18, G.ACCENT if app.store.eq["on"] else G.weaker(G.SOFT, 55))
            if len(app.queue) > 1:
                g.text(f"{app.order.now + 1} of {len(app.queue)}", x, 19, 13, G.SOFT, room=right - 30 - x)
            return
        x, deep = 16, len(app.here.stack) > 1
        if app.searching:
            x += g.text("‹", x, 17, 24, G.ACCENT) + 10
            x += g.text(app.search.text, x, 19, 17, room=250 if deep else right - x) + 18
        else:
            for name, tab in app.tabs.items():
                on = tab is app.tab
                wide = g.text(name, x, 19, 17, G.TEXT if on else G.SOFT)
                if on:
                    g.box(x, 35, wide, 3, G.ACCENT)
                x += wide + 22
        if app.index.scanning and app.here is app.songs:
            g.text(f"Scanning… {app.index.done}", x, 19, 13, G.SOFT, room=right - x)
        elif deep:
            x += g.text("‹", x, 18, 17, G.ACCENT) + 7
            g.text(g.fit(app.level.title(), 13, right - x, keep_end=app.here is app.cards), x, 19, 13, G.SOFT)

    # -- lists -------------------------------------------------------------

    def rows(self, things, x, y, wide, shown, paint):
        """The part of a list or menu that fits, with a scroll bar if this is not all. paint(n, y, on) draws a line."""
        g, first = self.g, things.first(shown)
        for n in range(first, min(len(things), first + shown)):
            top, on = y + (n - first) * ROW, n == things.at
            if on:
                g.box(x, top, wide, ROW - 2, G.SELECT, G.CORNERS)
                if G.STYLE == "bar":
                    g.box(x, top + 7, 4, ROW - 16, G.ACCENT, G.rounded(2))
            paint(n, top + ROW // 2 - 1, on)
        if len(things) > shown:
            full = shown * ROW - 2
            tall = max(20, full * shown // len(things))
            g.box(x + wide + 3, y, 3, full, G.GROOVE)
            g.box(x + wide + 3, y + (full - tall) * first // (len(things) - shown), 3, tall, G.SOFT)

    def list(self):
        level = self.app.level
        if len(level):
            self.rows(level, 10, TOP, 612, SHOWN, lambda n, y, on: self.line(level[n], y, on, level.pictures))
            return
        g, blank = self.g, level.blank()
        g.text(blank.title, 320, 160, 24, align="centre", room=600)
        lines = g.wrap(blank.more, 15, 440, 3)
        for n, line in enumerate(lines):
            g.text(line, 320, 198 + 22 * n, 15, G.SOFT, "centre")
        if blank.button:
            text, y = "A   " + blank.button, 204 + 22 * len(lines)
            wide = g.width(text, 17) + 40
            g.box(320 - wide // 2, y, wide, 40, G.SELECT, G.CORNERS)
            g.text(text, 320, y + 19, 17, G.ink(G.SELECT_TEXT, G.SELECT), "centre")

    def line(self, line, y, on, pictures):
        """A line of a list: its mark or picture, its name, and a note at the right."""
        app, g, now = self.app, self.g, self.app.current()
        playing = now is not None and line.has(now["url"])
        main = G.SELECT_TEXT if on else G.ACCENT if playing else G.TEXT
        x, name = (36, 62) if pictures else (33, 54)
        cover = line.cover and app.art.get(line.cover, SMALL)
        if cover:
            if on and G.LOOK == "dots":             # which has dark dots and nothing between them
                g.box(x - 16, y - 16, 32, 32, G.BG)
            g.picture(cover, x - 16, y - 16, 32, 32, G.ART)
        elif line.mark == "♥":
            g.signs.draw("heart", x, y, 19, main if on else G.ACCENT, main if on else G.WARN)
        else:
            quiet = line.mark == "♪" and not playing
            g.text(line.mark, x, y, 24 if pictures else 17,
                   (G.ink(G.ACCENT, G.SELECT) if playing else main) if on else G.SOFT if quiet else G.ACCENT, "centre")
        if line.track and line.track["url"] in app.store.favorites:
            right, low = (14, 10) if pictures else (9, 7)
            g.signs.draw("heart", x + right, y + low, 16, main if on else G.ACCENT, main if on else G.WARN,
                         edge=G.over(G.SELECT, G.BG) if on else G.BG)
        room = 612 - name
        if line.note:
            room -= g.text(line.note, 612, y, 13, main if on else G.SOFT, "right", 200) + 14
        g.text(line.name, name, y, 17, main, room=room)

    def results(self, y):
        """The first things that a search finds, below the keyboard."""
        g, level = self.g, self.app.search.level
        if not len(level):
            blank = level.blank()
            g.text(blank.more or blank.title, 320, y + 40, 15, G.SOFT, "centre")
            return
        g.text(f"{len(level)} found", 620, 28, 15, G.SOFT, "right")
        for n in range(min(3, len(level))):
            self.line(level[n], y + n * ROW + ROW // 2, False, level.pictures)

    # -- what is playing ---------------------------------------------------

    def status(self):
        engine = self.app.engine
        return engine.error if engine.state == "error" else STATES[engine.state]

    def progress(self):
        """How much of a song was heard, from 0 to 1."""
        engine = self.app.engine
        return max(0, min(1, engine.position / engine.duration)) if engine.duration else 0

    def cover(self, track, size):
        """The picture of what is playing, if it has one."""
        return self.app.art.steady(track["url"] if track and track["local"] else None, size)

    def strip(self, track):
        """What is playing, below the list."""
        app, g, e, x = self.app, self.g, self.app.engine, 20
        cover = self.cover(track, STRIP)
        if track and e.duration:
            g.box(0, 375, G.W, 3, G.GROOVE)
            g.box(0, 375, G.W * self.progress(), 3, G.ACCENT)
        else:
            g.box(0, 376, G.W, 1, G.LINE)
        if not track:
            g.text("Nothing playing", x, 413, 15, G.SOFT)
            return
        if cover:
            g.picture(cover, 12, 385, STRIP, STRIP, G.ART)
            x = 82
        g.text(track["local"] and e.song or track["name"], x, 401, room=580 - x)
        x += g.text(self.status(), x, 427, 15, G.WARN if e.state == "error" else G.ACCENT, room=580 - x) + 14
        if x < 540:
            g.text(e.artist or track.get("artist", "") if track["local"] else e.title, x, 427, 15, G.SOFT, room=580 - x)
        if app.halting > .2:            # START is held, which stops and clears
            g.signs.draw("stop", 604, 407, 20, G.TEXT)
            g.box(584, 429, 40, 4, G.GROOVE, G.rounded(2))
            g.box(584, 429, round(40 * app.halting), 4, G.WARN, G.rounded(2))
        else:
            g.signs.draw("pause" if app.sounding else "play", 604, 413, 20, G.TEXT)

    def names(self, track, room):
        """What is playing and how it goes, as lines of (text, size, color)."""
        g, e = self.g, self.app.engine
        if track["local"]:
            title = e.song or track["name"]
            under = [e.artist or track.get("artist", ""), e.album or track.get("album", "")]
        else:
            title = e.title or track["name"]
            under = [track["name"]] if title != track["name"] else []
        lines = [(line, 24, G.TEXT) for line in g.wrap(title, 24, room, 2)]
        lines += [(line, size, G.SOFT) for line, size in zip(under, (17, 15)) if line]
        failed = e.state == "error"
        lines.append((self.status(), 17, G.WARN if failed else G.ACCENT))
        more = e.detail if failed or e.state == "reconnecting" else e.quality
        if more:
            lines.append((more, 13, G.SOFT))
        return lines + [("Press A to try again", 15, G.SOFT)] if failed else lines

    def player(self, track):
        app, g, x, room = self.app, self.g, 320, 592
        cover = self.cover(track, LARGE)
        if cover:
            g.picture(cover, 24, 50, LARGE, LARGE, G.ART)
            x, room = 448, 352
        lines, kind = self.names(track, room), app.store.settings["visual"]
        high = sum(HIGH[size] for _line, size, _color in lines)
        y = 48 if kind != "off" else 166 - high // 2
        for line, size, color in lines:
            g.text(line, x, y + HIGH[size] // 2, size, color, "centre", room)
            y += HIGH[size]
        if kind != "off" and y < 250:
            self.visual.draw(kind, x - room // 2, y + 6, room, 280 - y - 6)
        self.times(306)
        self.controls(track, 380)
        if app.sleep_at:
            left = max(1, round((app.sleep_at - time.monotonic()) / 60))
            g.text(f"Sleep in {left} min", 320, 433, 13, G.SOFT, "centre")

    def times(self, y):
        """The time line, or only the time of a stream without an end."""
        g, e = self.g, self.app.engine
        if not e.duration:
            if e.state not in ("connecting", "stopped"):
                g.text(clock(e.position), 320, y, 24, align="centre")
            return
        left = 38 + g.text(clock(e.position), 24, y, 15, G.SOFT)
        wide = 602 - g.text(clock(e.duration), 616, y, 15, G.SOFT, "right") - left
        at, dark = left + round(wide * self.progress()), (0, 0, 0, G.shadow(G.ACCENT))
        g.box(left, y - 3, wide, 6, G.GROOVE, G.rounded(3))
        if G.LOOK == "smooth":
            g.box(at - 9, y - 6, 18, 18, G.weaker(dark, 35), 9)
            g.box(at - 8, y - 6, 16, 16, G.weaker(dark, 50), 8)
        else:
            g.box(at - 6, y - 6, 16, 16, dark)
        g.box(left, y - 3, at - 8 - left, 6, G.ACCENT, G.rounded(3))
        g.box(at - 8, y - 8, 16, 16, G.ACCENT, G.rounded(8))

    def controls(self, track, y):
        """The same buttons as on a touchscreen. Here they show what is on, and which pad button is which."""
        app, g, s = self.app, self.g, self.app.store.settings
        signs = g.signs
        for name, x in (("stop", 172), ("previous", 246), ("next", 394)):
            signs.draw(name, x, y, 20, G.TEXT, shadow=G.shadow(G.TEXT))
        for key, x in (("L1", 246), ("R1", 394)):
            g.text(key, x, y + 32, 13, G.ACCENT, "centre")
        self.hold_start(172, y + 32)
        signs.disc(320, y, G.SELECT, G.shadow(G.SELECT))
        signs.draw("pause" if app.sounding else "play", 320, y, 20, G.ink(G.SELECT_TEXT, G.SELECT))
        lit = track["url"] in app.store.favorites
        if lit:
            signs.glow(468, y, 28, G.weaker(G.WARN, 45))
        color = G.ACCENT if lit else G.SOFT
        signs.draw("heart" if lit else "empty heart", 468, y, 31, color, G.WARN if lit else color, G.shadow(color))
        if not track["local"]:          # a station plays day and night, and never leads to another
            return
        for name, x, lit in (("twins", 98, s["shuffle"]),
                             ("ring one" if s["repeat"] == "one" else "ring", 542, s["repeat"] != "off")):
            if lit:
                signs.glow(x, y, 32, G.weaker(G.ACCENT, 45))
            color = G.ACCENT if lit else G.weaker(G.SOFT, 55)
            signs.draw(name, x, y, 40, color, G.WARN if lit else color, G.shadow(color))

    def hold_start(self, x, y):
        """What stops and clears. The bar below it fills while START is held."""
        g, wide = self.g, self.g.width("Hold START", 13)
        x = min(x - wide // 2, 218 - wide)      # or wide letters would run into the L1 beside it
        g.text("Hold", x, y, 13, G.SOFT)
        g.text("START", x + wide, y, 13, G.ACCENT, "right")
        if self.app.halting > .2:       # not at a short press
            g.box(x, y + 12, wide, 4, G.GROOVE, G.rounded(2))
            g.box(x, y + 12, round(wide * self.app.halting), 4, G.WARN, G.rounded(2))

    # -- over the lists ----------------------------------------------------

    def dim(self, percent, x=0, y=0, w=G.W, h=G.H):
        """Dim what was drawn there. The more of it a menu lets through, the more it must suit the menu's text."""
        clear = 255 - G.MENU[3]
        self.g.box(x, y, w, h, (*(c * clear // 255 for c in G.BG[:3]), percent * 255 // 100))

    def over(self, x, y, w, h):
        """A box over the dimmed screen."""
        g = self.g
        self.dim(60)
        g.box(x, y, w, h, G.MENU, G.CORNERS)
        g.frame(x, y, w, h, G.LINE, G.CORNERS)

    def menu(self, menu):
        g = self.g
        heading = g.wrap(menu.heading, 15, 392, 3)
        head = 22 + 20 * len(heading) + (20 if menu.hint else 0)
        shown = min(len(menu), (438 - head - 10) // ROW)
        high = head + shown * ROW + 10
        x, y = 100, 225 - high // 2
        self.over(x, y, 440, high)
        for n, line in enumerate(heading):
            g.text(line, x + 22, y + 23 + 20 * n, 15, G.SOFT)
        if menu.hint:
            g.text(menu.hint, x + 22, y + head - 13, 13, G.SOFT, room=396)
        first = menu.first(shown)
        for part in menu.parts:
            if first < part < first + shown:
                g.box(x + 22, y + head + (part - first) * ROW - 2, 392, 1, G.LINE)

        def paint(n, y, on):
            item = menu.items[n]
            used = g.text(item.value, x + 412, y, 15, G.SELECT_TEXT if on else G.ACCENT, "right", 170)
            g.text(item.name, x + 24, y, 17, G.SELECT_TEXT if on else G.TEXT, room=376 - used)
        self.rows(menu, x + 8, y + head, 416, shown, paint)

    def page(self, page):
        g, store = self.g, self.app.store
        self.over(38, 6, 564, 438)
        g.text(page.heading, 60, 28, 17, G.SOFT)
        for n, (style, what) in enumerate(page.lines[page.top:page.top + Page.SHOWN]):
            y = 63 + 25 * n
            if style == "art":
                self.logo(what, y)
            elif style == "score":
                self.snakes.score_row(what, store.scores[what], 58, y)
            elif style == "feat":
                lit, title = what
                for wanted, color in (("#", G.ACCENT), ("o", G.WARN)):
                    self.snakes.sign("heart", DOTS["heart"], wanted, 62, y - 8, 2,
                                     color if lit else G.weaker(G.SOFT, 25))
                g.text(title, 98, y, 15, G.TEXT if lit else G.SOFT)
            elif style == "how":
                g.text(what, 98, y - 3, 13, G.SOFT)
            else:
                if style == "item":
                    g.box(63, y - 2, 4, 4, G.ACCENT)
                g.text(what, 78 if style in ("item", "more") else 60, y, 15, G.ACCENT if style == "title" else G.TEXT)
        if len(page.lines) > Page.SHOWN:
            tall = 372 * Page.SHOWN // len(page.lines)
            g.box(590, 52, 3, 372, G.GROOVE)
            g.box(590, 52 + (372 - tall) * page.top // (len(page.lines) - Page.SHOWN), 3, tall, G.SOFT)

    def logo(self, rows, y):
        """Two rows of the letter art. Its signs are only in the smooth font."""
        g = self.g
        before, g.look, g.fonts = (g.look, g.fonts), "smooth", g.smooth
        for half, row in enumerate(rows.split("\n")):
            for column, letter in enumerate(row):
                if letter != " ":       # one by one, as the font is not evenly spaced
                    color = G.ACCENT if column < SNAKE_WIDE else G.TEXT
                    g.text(letter, 64 + 7 * column, y - 6 + 12 * half, 13, color, "centre")
        g.look, g.fonts = before

    def message(self, text):
        """What the app has to say. In the player that is at the top, as its buttons are at the bottom."""
        g, app = self.g, self.app
        lines = g.wrap(text, 17, 560, 2)
        wide, high = max(g.width(line, 17) for line in lines) + 40, 16 + 24 * len(lines)
        y = 50 if app.in_player and not app.full and not app.keyboard else 438 - high
        g.box(320 - wide // 2, y, wide, high, G.ACCENT, G.CORNERS)
        for n, line in enumerate(lines):
            g.text(line, 320, y + 20 + 24 * n, 17, G.ink(G.BG, G.ACCENT), "centre")
