"""Draws the signs of the app, such as the snake that eats its tail, as masks that the handheld only has to color.

    python source/signs.py

The shapes are the ones of SlangPlayer for Android. This makes streams/signs.dat: a line of JSON that tells where each
mask is, followed by the masks with one byte for each dot, all packed with zlib.
"""

import json
import math
import re
import zlib
from pathlib import Path

TARGET = Path(__file__).resolve().parent / "SlangPlayer" / "streams" / "signs.dat"
FINE = 16                   # each dot is measured in so many parts, both ways
MARGIN = 14                 # dots around a sign for its tongue and its shadow


# -- shapes --------------------------------------------------------------------

def path(data):
    """The lines of an SVG path. It only knows the commands M, L, C, H, V and Z."""
    lines, x, y = [], 0, 0
    for command, numbers in re.findall(r"([MLCHVZ])([^MLCHVZ]*)", data):
        n = [float(v) for v in re.findall(r"-?\d*\.?\d+", numbers)]
        if command == "M":
            lines.append([(n[0], n[1])])
            n, command = n[2:], "L"
        if command == "L":
            lines[-1] += zip(n[::2], n[1::2])
        elif command == "H":
            lines[-1] += [(v, y) for v in n]
        elif command == "V":
            lines[-1] += [(x, v) for v in n]
        elif command == "C":
            for i in range(0, len(n), 6):
                (ax, ay), (bx, by, cx, cy, dx, dy) = lines[-1][-1], n[i:i + 6]
                for s in range(1, 25):
                    t = s / 24
                    a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
                    lines[-1].append((a * ax + b * bx + c * cx + d * dx, a * ay + b * by + c * cy + d * dy))
        elif command == "Z":
            lines[-1].append(lines[-1][0])
        x, y = lines[-1][-1]
    return lines


def moved(lines, place):
    return [[(x + place[0], y + place[1]) for x, y in line] for line in lines]


def fill(lines):
    return "fill", lines


def cut(lines):
    """Takes a shape away from what was drawn before."""
    return "cut", lines


def stroke(lines, thick, butt=False):
    return "stroke", lines, thick, butt


def dot(x, y, radius):
    return "dot", x, y, radius


def eye(x, y, radius):
    return "eye", x, y, radius


def body(thick, way):
    """A snake's body from its tail to its neck. way(t) is its middle and thick(t) its width, for t from 0 to 1."""
    steps, edges = 120, ([], [])
    for n in range(steps + 1):
        t = n / steps
        (ax, ay), (bx, by) = way(max(0, t - .004)), way(min(1, t + .004))
        (x, y), long = way(t), math.dist((ax, ay), (bx, by))
        for side, edge in zip((1, -1), edges):
            by_ = side * thick(t) / 2 / long
            edge.append((x - (by - ay) * by_, y + (bx - ax) * by_))
    return [edges[0] + edges[1][::-1]]


def snake():
    """The snake of the logo in three pieces, stacked like the lines of a usual menu button."""
    return 66, 49.5, [
        stroke(path("M40 8.5C32 5.6 24 6.2 16 7.4C11 8.2 8 10.5 7 14M14 22.5C24 27 36 22.5 47 28"
                    "M54.5 35.5C53 40.5 48 42.5 42 42.6"), 8.6),
        fill(path("M27 38.3H42V46.9H27Z")),
        fill(path("M36 3C46 1.2 56 5 59 13C60 17.5 55 19.5 51 18C46 16 42 12.5 36 11.6Z")),
        eye(50.7, 9.3, 2.1),
    ], [
        stroke(path("M58 18.5L60.5 22L65 22.2M60.5 22L60 26.2"), 2.2),
        fill(path("M20 36.6H25.6V48.6H20ZM10.6 39H18.6V46.2H10.6ZM9 39H5.4L0.6 42.6L5.4 46.2H9Z")),
    ]


def heart(full):
    """Half a heart and half a snake."""
    half = fill(path("M28.4 16C26 8.5 20.5 4 14.8 4C7.6 4 2.5 9.8 2.5 17.2C2.5 28.5 14 38 28.4 50.6Z")) if full else \
        stroke(path("M26.6 17C24 10 19.5 6 14.8 6C8.8 6 4.5 10.9 4.5 17.2C4.5 27 14.2 35.6 26.6 46.4Z"), 4)
    return 60, 54, [
        stroke(path("M37.6 40.5C46 33 53.6 26.6 53.6 17.6C53.6 11.9 49.9 7.9 45 7.9C41 7.9 38.6 10.4 37.6 14.6"), 7.8, True),
        fill(path("M35.2 37.4L31.6 41.4V50.6L40.4 43.2Z")),
        fill(path("M33.9 13.4C31.9 17.2 31.4 21.6 32.8 25.6C33.8 28.6 38 29 39.6 26.2C41.7 22.6 42.2 18.6 41.3 14.4Z")),
        eye(35.1, 20.3, 1.7),
    ], [half, stroke(path("M35.7 28.4L35.4 31.8L33.3 34.6M35.4 31.8L37.6 34.4"), 1.9)]


def twins():
    """Two snakes that cross each other, for shuffle."""
    def way(start, end):
        def at(t):
            turn = min(1, max(0, (t - .1) / .8))
            return 3 + 39 * t, start + (end - start) * turn * turn * (3 - 2 * turn)
        return at

    def thick(t):
        return 7.4 * min(1, .34 + t * 2.2)
    head = path("M-1 -3.7C2 -3.9 3.4 -8.2 7.4 -8.4C11.6 -8.6 16.4 -4.6 18 -1.7C18.5 -0.7 18.5 0.7 18 1.7"
                "C16.4 4.6 11.6 8.6 7.4 8.4C3.4 8.2 2 3.9 -1 3.7Z")
    main, other = [fill(body(thick, way(14, 40))), cut(body(lambda t: 12.4, way(40, 14))), fill(body(thick, way(40, 14)))], []
    for x, y in ((42, 14), (42, 40)):
        main += [fill(moved(head, (x, y))), eye(x + 9, y - 4.2, 1.7), eye(x + 9, y + 4.2, 1.7)]
        other.append(stroke(moved(path("M18 0H22L25 -2.4M22 0L25 2.4"), (x, y)), 2))
    return 70, 54, main, other


def ring(one):
    """A snake that eats its own tail, for repeat."""
    def way(t):
        angle = math.radians(-76 + 333 * t)
        return 35 + 25.5 * math.cos(angle), 28.5 + 19.5 * math.sin(angle) + 1.2 * max(0, 1 - t * 12)
    x, y = way(1)
    head = path("M-2 -3.8C1.6 -4.2 2.6 -8 7.6 -8.3C12.6 -8.6 18.4 -6.4 19.4 -3.9C20 -2.3 19 -1.5 17.4 -1.7"
                "C14 -2.2 11 -1.8 8.6 0.6C10.6 2.8 13.4 3.9 16 4.3C17.6 4.6 17.6 6.4 16 6.8C10.6 8 4 6.8 -2 3.8Z")
    return 70, 54, [fill(body(lambda t: 7.6 * min(1, .22 + t * 2.2), way)), dot(x, y, 3.8), fill(moved(head, (x, y))),
                    eye(x + 8.4, y - 4.3, 1.6)], \
        [fill(path("M31.1 25.1L35.9 20.7H38.9V40.1H34.5V26.5L31.1 29.1Z"))] if one else []


def simple(name, w):
    """The signs of the buttons, w dots wide. Their straight edges lie between two dots."""
    def bar(x, wide):
        a, b, top, low = round(w * x), round(w * (x + wide)), round(w * .1), round(w * .9)
        return fill([[(a, top), (b, top), (b, low), (a, low)]])

    def wedge(a, b):
        return fill([[(w * a, w * .1), (w * b, w * .5), (w * a, w * .9)]])

    def line(x1, y1, x2, y2):
        return stroke([[(w * x1, w * y1), (w * x2, w * y2)]], max(1.7, w * .11))
    if name == "equalizer":
        parts = []
        for x, y in ((.14, .66), (.5, .3), (.86, .55)):
            parts += [line(x, .05, x, .95), dot(w * x, w * y, w * .14)]
    else:
        parts = {
            "play": [wedge(.18, .95)], "pause": [bar(.15, .25), bar(.6, .25)], "next": [wedge(.05, .7), bar(.75, .17)],
            "previous": [wedge(.95, .3), bar(.08, .17)], "stop": [bar(.1, .8)],
        }[name]
    return w, w, parts, []


# -- drawing -------------------------------------------------------------------

class Sheet:
    """Paper of w by h dots. Each row of fine dots is a whole number, whose bits are the dots."""

    def __init__(self, w, h, scale=1):
        self.w, self.h, self.scale, self.rows = w, h, scale, [0] * (h * FINE)

    def _place(self, x, y):
        return (x * self.scale + MARGIN) * FINE, (y * self.scale + MARGIN) * FINE

    def _span(self, row, a, b, on=True):
        a, b = max(0, math.ceil(a - .5)), min(self.w * FINE, math.ceil(b - .5))
        if 0 <= row < len(self.rows) and b > a:
            bits = ((1 << (b - a)) - 1) << a
            self.rows[row] = self.rows[row] | bits if on else self.rows[row] & ~bits

    def fill(self, lines, on=True):
        edges = []
        for line in lines:
            points = [self._place(*p) for p in line]
            for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
                if ay != by:
                    edges.append((ay, by, ax, (bx - ax) / (by - ay)))
        if not edges:
            return
        for row in range(math.floor(min(min(e[:2]) for e in edges)), math.ceil(max(max(e[:2]) for e in edges)) + 1):
            y, turns, start = row + .5, 0, 0
            crossed = sorted((x + (y - a) * lean, 1 if a < b else -1) for a, b, x, lean in edges if min(a, b) <= y < max(a, b))
            for x, way in crossed:
                if turns == 0:
                    start = x
                turns += way
                if turns == 0:
                    self._span(row, start, x, on)

    def dot(self, x, y, radius, on=True):
        (x, y), r = self._place(x, y), radius * self.scale * FINE
        for row in range(math.floor(y - r), math.ceil(y + r) + 1):
            half = r * r - (row + .5 - y) ** 2
            if half > 0:
                self._span(row, x - math.sqrt(half), x + math.sqrt(half), on)

    def stroke(self, lines, thick, butt):
        for line in lines:
            for (ax, ay), (bx, by) in zip(line, line[1:]):
                long = math.dist((ax, ay), (bx, by))
                if long:
                    x, y = (by - ay) * thick / 2 / long, (ax - bx) * thick / 2 / long
                    self.fill([[(ax + x, ay + y), (bx + x, by + y), (bx - x, by - y), (ax - x, ay - y)]])
            for x, y in line[1:-1] if butt else line:
                self.dot(x, y, thick / 2)

    def draw(self, parts):
        for kind, *what in parts:
            if kind == "fill":
                self.fill(*what)
            elif kind == "cut":
                self.fill(*what, on=False)
            elif kind == "stroke":
                self.stroke(*what)
            else:
                self.dot(*what, on=kind == "dot")
        return self

    def grown(self, by):
        """The same, larger by so many dots all around."""
        new, far = Sheet(self.w, self.h), round(by * FINE)
        for down in range(-far, far + 1):
            wide = int(math.sqrt(far * far - down * down))
            for n, row in enumerate(self.rows):
                if row and 0 <= n + down < len(new.rows):
                    # Shifting it by one, two, four and so on puts it next to itself again and again.
                    done, smear = 0, row
                    while done < 2 * wide:
                        step = min(done + 1, 2 * wide - done)
                        smear |= smear << step
                        done += step
                    new.rows[n + down] |= smear >> wide
        return new

    def dots(self):
        """How much of each dot is covered, from 0 to 255."""
        out, few = bytearray(), (1 << FINE) - 1
        for y in range(self.h):
            rows = self.rows[y * FINE:(y + 1) * FINE]
            out += bytes(sum(bin(row >> x * FINE & few).count("1") for row in rows) * 255 // (FINE * FINE)
                         if any(rows) else 0 for x in range(self.w))
        return bytes(out)


def blurred(dots, w, h, spread, down):
    """Soft, and moved down a little."""
    reach = math.ceil(spread * 3)
    bell = [math.exp(-n * n / (2 * spread * spread)) for n in range(-reach, reach + 1)]
    bell = [b / sum(bell) for b in bell]

    def smear(rows):
        out = []
        for row in rows:
            row = [0] * reach + row + [0] * reach
            out.append([sum(b * v for b, v in zip(bell, row[x:x + len(bell)])) for x in range(len(row) - 2 * reach)])
        return out
    rows = smear([list(dots[y * w:(y + 1) * w]) for y in range(h)])
    columns = smear([list(c) for c in zip(*rows)])
    # Where it lies between two dots, it belongs to both.
    whole, part = int(down), down - int(down)
    columns = [[0] * (whole + 1) + c for c in columns]
    columns = [[c[y + 1] * (1 - part) + c[y] * part for y in range(h)] for c in columns]
    return bytes(min(255, round(v)) for row in zip(*columns) for v in row)


def cropped(dots, w, h):
    """[x, y, wide, high] of what is not empty, and only that."""
    rows = [y for y in range(h) if any(dots[y * w:(y + 1) * w])]
    columns = [x for x in range(w) if any(dots[x::w])]
    if not rows:
        return [0, 0, 0, 0], b""
    x, y, wide, high = columns[0], rows[0], columns[-1] - columns[0] + 1, rows[-1] - rows[0] + 1
    return [x - MARGIN, y - MARGIN, wide, high], b"".join(dots[(y + n) * w + x:(y + n) * w + x + wide] for n in range(high))


def main():
    # Each sign in the widths it is used in, whether it needs a shadow, and an edge to lie on something else.
    wanted = [("snake", snake(), (35, 70), False, False)]
    for name, full in (("heart", True), ("empty heart", False)):
        wanted.append((name, heart(full), (31,), True, False))
    wanted += [("heart", heart(True), (19,), False, False), ("heart", heart(True), (16,), False, True)]
    wanted += [(name, shape, (40,), True, False) for name, shape in
               (("twins", twins()), ("ring", ring(False)), ("ring one", ring(True)))]
    wanted += [(name, simple(name, 20), (20,), True, False) for name in ("play", "pause", "next", "previous", "stop")]
    wanted.append(("equalizer", simple("equalizer", 18), (18,), False, False))

    places, data = {}, b""

    def keep(name, layer, dots, w, h):
        nonlocal data
        place, dots = cropped(dots, w, h)
        places.setdefault(name, {})[layer] = [*place, len(data)]
        data += dots

    for name, (wide, high, one, two), sizes, raised, edged in wanted:
        for size in sizes:
            scale = size / wide
            w, h = size + 2 * MARGIN, math.ceil(high * scale) + 2 * MARGIN
            key = f"{name} {size}"
            places[key] = {"high": round(high * scale)}
            keep(key, "main", Sheet(w, h, scale).draw(one).dots(), w, h)
            if two:
                keep(key, "other", Sheet(w, h, scale).draw(two).dots(), w, h)
            both = Sheet(w, h, scale).draw(one + two)
            if raised:
                keep(key, "shadow", blurred(both.dots(), w, h, 2.9, 1.8), w, h)
            if edged:
                keep(key, "edge", both.grown(1.5).dots(), w, h)

    # The shadow of a round button, without what lies below that, as a theme can make the button transparent.
    size, w = 60, 60 + 2 * MARGIN
    disc = Sheet(w, w).draw([dot(30, 30, 30)]).dots()
    soft = blurred(disc, w, w, 5.3, 3.6)
    places["disc 60"] = {"high": 60}
    keep("disc 60", "shadow", bytes(s * (255 - d) // 255 for s, d in zip(soft, disc)), w, w)
    # Light that gets weaker from its middle to its edge.
    size = 96
    glow = bytes(max(0, round(255 * (1 - math.dist((x + .5, y + .5), (48, 48)) / 48))) for y in range(size) for x in range(size))
    places["glow 96"] = {"high": 96, "main": [0, 0, size, size, len(data)]}
    data += glow

    packed = zlib.compress(json.dumps(places, separators=(",", ":")).encode() + b"\n" + data, 9)
    TARGET.write_bytes(packed)
    print(TARGET, len(places), "signs,", len(data), "bytes, packed", len(packed))


if __name__ == "__main__":
    main()
