"""The signs of the app, such as the snakes for shuffle and repeat, as smooth shapes or in large dots."""

import json
import os
import zlib

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "signs.dat")        # made by source/signs.py

# In large dots, where # stands for the main color and o for the other one.
DOTS = {name: rows.split() for name, rows in {
    "play": ".#....... .###..... .#####... .#######. .######## .#######. .#####... .###..... .#.......",
    "pause": ".###.###. " * 9,
    "next": ".#.....## .##....## .###...## .####..## .#####.## .####..## .###...## .##....## .#.....##",
    "previous": "##.....#. ##....##. ##...###. ##..####. ##.#####. ##..####. ##...###. ##....##. ##.....#.",
    "stop": "......... .#######. .#######. .#######. .#######. .#######. .#######. .#######. .........",
    "equalizer": ".#..#..#. .#..#..#. .#.###.#. .#.###.#. .#..#..#. .#..#.### ###.#.### ###.#..#. .#..#..#.",
    "snake": "...........####... .########.##.###.. .###############o. ............####.o .................. "
             ".###########...... .#############.... ............####.. .............###.. ..oo.#########.... "
             "oooo.#######...... ..oo.............. ..................",
    "heart": "..ooo...###.. .ooooo.#####. oooooo.##..## oooooo.###.## oooooo.#.#.## oooooo.###.## "
             ".ooooo..o.##. ..oooo.o.##.. ...ooo..##... ....oo.##.... .....o.#.....",
    "empty heart": "..ooo...###.. .o...o.#####. o....o.##..## o....o.###.## o....o.#.#.## o....o.###.## "
                   ".o...o..o.##. ..o..o.o.##.. ...o.o..##... ....oo.##.... .....o.#.....",
    "twins": "...........####.. ##.........##.##. ####......######o ..####...######.. ....###.##....... "
             ".....##.#........ ......#.##....... .....#.##........ ....##.###....... ..####...######.. "
             "####......######o ##.........##.##. ...........####..",
    "ring": "....#######...... ..##########.##.. .###......###.##. .##.......######. ##..........####. "
            "##...........##.. ##.............## ##.............## ##.............## .##...........##. "
            ".###.........###. ..#############.. ....#########....",
    "ring one": "....#######...... ..##########.##.. .###......###.##. .##.....o.######. ##.....oo...####. "
                "##....o.o....##.. ##......o......## ##......o......## ##......o......## .##.....o.....##. "
                ".###.........###. ..#############.. ....#########....",
    # The digits tell how good the signal must be for a dot to be lit.
    "wifi": "..4444444.. .4.......4. 4..33333..4 ..3.....3.. ....222.... ...2...2... .....1..... .....1.....",
    "bluetooth": "...#... ...##.. ...#.#. .#.#.#. ..###.. #..#..# ..###.. .#.#.#. ...#.#. ...##.. ...#...",
}.items()}


def in_dots(rows, dot, gap, wanted):
    """The mask of what is drawn with the wanted letters, each a square of so many pixels."""
    on, off = b"\xff" * (dot - gap) + b"\0" * gap, b"\0" * dot
    empty = b"\0" * dot * len(rows[0])
    out = b""
    for row in rows:
        out += b"".join(on if letter in wanted else off for letter in row) * (dot - gap) + empty * gap
    return out


class Signs:
    """Draws them. A sign has two colors, its shadow, and an edge to lie on something else."""

    def __init__(self, gfx):
        self.g = gfx
        with open(DATA, "rb") as f:
            places, _, self.data = zlib.decompress(f.read()).partition(b"\n")
        self.places = json.loads(places.decode())
        self.made = {}

    def draw(self, name, x, y, wide, main, other=None, shadow=0, edge=None, size=1.0):
        """Draw a sign with its middle at x, y. shadow is how dark that is, and size makes the sign larger."""
        look = self.g.look
        if look != "smooth":
            return self._draw_dots(name, x, y, wide, main, other or main, shadow, edge)
        key = f"{name} {wide}"
        if size != 1.0 and f"{name} {wide * 2}" in self.places:
            key, wide, size = f"{name} {wide * 2}", wide * 2, size / 2
        left, top = x - wide * size / 2, y - self.places[key]["high"] * size / 2
        for layer, color in (("shadow", shadow and (0, 0, 0, shadow)), ("edge", edge), ("main", main),
                             ("other", other or main)):
            if color and layer in self.places[key]:
                dx, dy, w, h, at = self.places[key][layer]
                if (key, layer) not in self.made:
                    self.made[key, layer] = self.g.mask(w, h, self.data[at:at + w * h])
                self.g.stamp(self.made[key, layer], round(left) + dx * size, round(top) + dy * size, w * size,
                             h * size, color)

    def _draw_dots(self, name, x, y, wide, main, other, shadow, edge):
        rows = DOTS[name]
        high = self.places.get(f"{name} {wide}", {"high": wide})["high"]
        columns = len(rows[0])
        dot = max(1, int(min(wide / columns, high / len(rows)) + .3))
        left, top = int(x - dot * columns / 2), int(y - dot * len(rows) / 2)
        # On the display of a phone the dots do not touch each other.
        gap = max(1, round(dot / 8)) if self.g.look == "dots" and dot > 3 else 0

        def put(wanted, color, at_x=left, at_y=top, gap=gap):
            key = (name, dot, gap, wanted)
            w, h = columns * dot, len(rows) * dot
            if key not in self.made:
                self.made[key] = self.g.mask(w, h, in_dots(rows, dot, gap, wanted))
            self.g.stamp(self.made[key], at_x, at_y, w, h, color)
        if shadow:
            put("#o", (0, 0, 0, shadow), left + 2, top + 2)
        if edge:
            for dx, dy in ((dot, 0), (-dot, 0), (0, dot), (0, -dot)):
                put("#o", edge, left + dx, top + dy, 0)
        put("#", main)
        put("o", other)

    def glow(self, x, y, far, color):
        """Light around a place that reaches so far. Among large dots it goes out in steps."""
        if self.g.look == "smooth":
            if "glow" not in self.made:
                _x, _y, w, h, at = self.places["glow 96"]["main"]
                self.made["glow"] = self.g.mask(w, h, self.data[at:at + w * h])
            return self.g.stamp(self.made["glow"], x - far, y - far, far * 2, far * 2, color)
        for part in (1, .8, .6):
            half = round(far * part)
            self.g.box(x - half, y - half, half * 2, half * 2, (*color[:3], color[3] // 3))

    def disc(self, x, y, color, shadow):
        """A round button, 60 wide, or a square one among large dots."""
        if self.g.look != "smooth":
            if shadow:
                self.g.box(x - 26, y + 30, 60, 4, (0, 0, 0, shadow))
                self.g.box(x + 30, y - 26, 4, 56, (0, 0, 0, shadow))
            return self.g.box(x - 30, y - 30, 60, 60, color)
        if shadow:
            self.draw("disc", x, y, 60, None, None, shadow)
        self.g.box(x - 30, y - 30, 60, 60, color, 30)

    def wifi(self, x, y, level, on, off):
        """In large dots: the ones for up to this level, from 0 to 4, are lit."""
        self._small("wifi", x, y, ("1234"[:level], on), ("1234"[level:], off))

    def bluetooth(self, x, y, color):
        """In large dots, 14 wide and 22 high."""
        self._small("bluetooth", x, y, ("#", color))

    def _small(self, name, x, y, *layers):
        """A sign for the bar at the top. Each layer has the letters that are drawn, and their color."""
        rows = DOTS[name]
        w, h = len(rows[0]) * 2, len(rows) * 2
        for wanted, color in layers:
            if wanted:
                key = (name, wanted)
                if key not in self.made:
                    self.made[key] = self.g.mask(w, h, in_dots(rows, 2, 0, wanted))
                self.g.stamp(self.made[key], x, y, w, h, color)
