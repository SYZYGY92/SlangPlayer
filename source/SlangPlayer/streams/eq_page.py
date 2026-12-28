"""The page of the equalizer: a slider for the preamp and for each band, and the curve they make."""

import math

from . import equalizer as E, gfx as G
from .lists import Item, Menu

STEP, SPAN = 4, 32                  # pixels between two points of the curve, and dB from its bottom to its top
TIMES = 154
POINTS = [E.LOWEST * (E.HIGHEST / E.LOWEST) ** (n / TIMES) for n in range(TIMES + 1)]
LEFT, TOP, HIGH = 12, 44, 130       # where the curve is, and how high
WIDE = 56                           # of a slider's column


def short(value, places):
    """A number without zeros that say nothing."""
    text = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def decibels(gain):
    return ("+" if gain > 0 else "") + short(gain, 1)


def hertz(hz, places=1):
    return str(round(hz)) if hz < 1000 else short(hz / 1000, places) + "k"


def place(hz):
    """Where a frequency lies in the curve, as ears hear it."""
    return LEFT + TIMES * STEP * math.log(hz / E.LOWEST) / math.log(E.HIGHEST / E.LOWEST)


def height(gain):
    return TOP + HIGH / 2 - HIGH * gain / SPAN


class EqPage:
    def __init__(self, app):
        self.app, self.g, self.store = app, app.g, app.store
        self.at = 1                 # the chosen slider, 0 being the preamp
        self.known = None           # the settings that these two belong to
        self.curve, self.highest = [], 0

    # -- changes -----------------------------------------------------------

    def use(self, eq):
        """Other settings. They are saved once no more follow."""
        self.store.eq = eq
        self.app.engine.set_eq(eq)
        self.app.save(soon=True)

    def change(self, **new):
        """Change the chosen slider. This also turns the equalizer on, or it would seem to do nothing."""
        eq = {**self.store.eq, "on": True, "name": ""}
        if "gain" in new:
            new["gain"] = round(E.limit(new["gain"], -E.MOST, E.MOST), 1)
        if self.at:
            eq["bands"] = eq["bands"][:]
            eq["bands"][self.at - 1] = {**eq["bands"][self.at - 1], **new}
        else:
            eq["preamp"] = new["gain"]
        self.use(eq)

    @property
    def band(self):
        """The chosen band, or None at the preamp."""
        return self.store.eq["bands"][self.at - 1] if self.at else None

    # -- buttons -----------------------------------------------------------

    @staticmethod
    def tick(_now):
        """Nothing here moves by itself."""
        return 1

    @staticmethod
    def help():
        return "D-pad Level", "L1/R1 Hz", "L2/R2 Width", "Y Type", "X Reset", "START On/off", "A Presets"

    def move(self, x, y, fresh):
        if x:
            self.at = (self.at + x) % (len(self.store.eq["bands"]) + 1)
        else:
            self.change(gain=(self.band["gain"] if self.at else self.store.eq["preamp"]) - y / 2)

    def button(self, name):
        band = self.band
        if name in ("A", "SELECT"):
            self.open_presets()
        elif name in ("B", "MENU"):
            self.app.full = None
        elif name == "START":
            self.use({**self.store.eq, "on": not self.store.eq["on"]})
        elif name == "X":
            self.change(gain=0.0)
        elif not band:
            return
        elif name in ("L1", "R1"):
            self.change(hz=E.limit(band["hz"] * 2 ** (1 / 6 if name == "R1" else -1 / 6), E.LOWEST, E.HIGHEST))
        elif name in ("L2", "R2"):              # narrower, wider
            self.change(q=E.limit(band["q"] * 2 ** (1 / 4 if name == "L2" else -1 / 4), E.WIDE, E.NARROW))
        elif name == "Y":
            shapes = list(E.SHAPES)
            self.change(shape=shapes[(shapes.index(band["shape"]) + 1) % len(shapes)])

    def open_presets(self):
        eq, own = self.store.eq, self.store.presets
        every = E.PRESETS + own

        def use(preset):
            self.app.close_menu()
            self.use({**preset, "on": True})

        def lower():
            self.app.close_menu()
            self.use({**eq, "on": True, "name": "", "preamp": E.safe_preamp(eq)})

        def named(name):
            if not name:
                return "Type a name for the preset"
            if any(p["name"].lower() == name.lower() for p in E.PRESETS):
                return "That name is taken"
            new = {**self.store.eq, "name": name}
            own[:] = [p for p in own if p["name"].lower() != name.lower()] + [new]
            self.app.say("Preset saved")
            self.use(new)

        def remove():
            def delete():
                own.remove(every[menu.at])
                self.app.save()
            if menu.at < len(E.PRESETS):
                self.app.say("Built-in presets cannot be deleted")
            elif menu.at < len(every):
                self.app.confirm(f"Delete the preset {every[menu.at]['name']}?", "Delete", delete)
        items = [Item(p["name"], lambda p=p: use(p), "✓" if p["name"] == eq["name"] else "") for p in every]
        if eq["on"] and E.highest(eq) >= .05:
            items.append(Item("Lower the preamp to", lower, f"{E.safe_preamp(eq):.1f} dB"))
        items.append(Item("Save these settings", lambda: self.app.ask("Name of the preset", "", named)))
        at = next((n for n, p in enumerate(every) if p["name"] == eq["name"]), 0)
        menu = self.app.menu = Menu("Presets", items, at, parts=(len(E.PRESETS), len(every)), on_x=remove,
                                    deletes=range(len(E.PRESETS), len(every)))

    # -- drawing -----------------------------------------------------------

    def draw(self):
        g, eq = self.g, self.store.eq
        if self.known is not eq:
            self.known, self.curve = eq, E.curve(eq, POINTS)
            self.highest = E.highest(eq) if eq["on"] else 0
        right = self.app.screen.bar(snake=False)
        x = 16 + g.text("Equalizer", 16, 19, 17) + 16
        word, under, ink = ("On", G.SELECT, G.SELECT_TEXT) if eq["on"] else ("Off", G.LINE, G.TEXT)
        g.box(x, 7, 46, 24, under, G.CORNERS)
        g.text(word, x + 23, 18, 15, G.ink(ink, under), "centre")
        g.text(eq["name"], x + 60, 19, 15, G.SOFT, room=right - x - 60)
        color = G.ACCENT if eq["on"] else G.SOFT
        self.draw_curve(color)
        for n in range(len(eq["bands"]) + 1):
            self.draw_slider(n, color)
        band = self.band
        g.text(f"{E.SHAPES[band['shape']]}   {hertz(band['hz'], 2)}Hz   Q {short(band['q'], 2)}" if band
               else "Preamp, for all of the sound", 320, 416, 15, align="centre")
        if self.highest >= .05:
            g.text("Loud music may distort. Lower the preamp at the left.", 320, 437, 13, G.WARN, "centre", 616)

    def draw_curve(self, color):
        """How much each frequency is lifted or lowered."""
        g, wide = self.g, TIMES * STEP
        g.box(LEFT, TOP, wide, HIGH, G.weaker(G.PANEL, 70), min(8, G.CORNERS))
        faint = G.weaker(G.SOFT, 22)
        for gain in (-12, -6, 0, 6, 12):
            g.box(LEFT, height(gain), wide, 1, faint if gain else G.weaker(G.SOFT, 60))
        for hz in (100, 1000, 10_000):
            g.box(place(hz), TOP, 1, HIGH, faint)
        high = [E.limit(height(gain), TOP, TOP + HIGH - 1) for gain in self.curve]
        middle, area, dots = round(height(0)), [], []
        if G.LOOK == "smooth":
            for n, (a, b) in enumerate(zip(high, high[1:])):
                for half in (0, 1):
                    y = round(a + (b - a) * (.25 + half / 2))
                    area.append((LEFT + n * STEP + half * 2, min(y, middle), 2, abs(y - middle)))
        else:                       # in steps
            last = None
            for n, y in enumerate(high[1:]):
                y = TOP + int((y - TOP) / 4) * 4
                area.append((LEFT + n * STEP, min(y, middle), STEP, abs(y - middle)))
                before = y if last is None else last
                dots.append((LEFT + n * STEP, min(y, before), STEP, abs(y - before) + STEP))
                last = y
        g.boxes(area, G.weaker(color, 22))
        if dots:
            g.boxes(dots, color)
        else:
            soft = G.weaker(color, 55)
            path = g.path([(LEFT + n * STEP, y) for n, y in enumerate(high)])
            g.lines(path, [(0, -1, soft), (0, 1, soft), (0, 0, color)])
        for n, band in enumerate(self.store.eq["bands"], 1):
            x, half = place(band["hz"]), 6 if n == self.at else 3
            y, wide = high[round((x - LEFT) / STEP)], half * 2 + 1
            g.box(round(x) - half, round(y) - half, wide, wide, G.TEXT if n == self.at else color, G.rounded(half))

    def draw_slider(self, n, color):
        """One of the upright sliders, with its value above and its name below."""
        g, eq, chosen = self.g, self.store.eq, n == self.at
        gain, name = (eq["bands"][n - 1]["gain"], hertz(eq["bands"][n - 1]["hz"])) if n else (eq["preamp"], "Pre")
        x, middle, reach = LEFT + n * WIDE, 292, 80
        under = G.weaker(G.SELECT, 22 if chosen else 0)
        if chosen:
            g.box(x + 1, 181, WIDE - 2, 224, under, min(8, G.CORNERS))
            g.frame(x + 1, 181, WIDE - 2, 224, G.weaker(G.ACCENT, 80), min(8, G.CORNERS))
        x += WIDE // 2
        g.text(decibels(gain), x, 194, 11, G.ink(G.TEXT if gain else G.SOFT, under), "centre")
        g.box(x - 2, middle - reach, 4, reach * 2, G.weaker(G.SOFT, 35), G.rounded(2))
        g.box(x - 8, middle, 16, 1, G.weaker(G.SOFT, 70))
        y = middle - round(gain / E.MOST * reach)
        if abs(y - middle) > 6:
            g.box(x - 2, min(y + 6, middle), 4, abs(y - middle) - 6, color)
        g.box(x - 13, y - 6, 26, 12, color, min(6, G.CORNERS))
        g.text(name, x, 392, 11, G.ink(G.TEXT if chosen or not n else G.SOFT, under), "centre")
