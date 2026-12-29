"""Draws the picture of the sound, as bars, a level meter, a waveform or one of two oscilloscopes."""

import math

from . import gfx as G
from .visual import GHOSTS, RANGE, RING

LAMPS = 32                          # of the level meter, each of 1.5 dB
SHAPE = 2.3                         # of the ring, between an ellipse and a box
CALM = 14                           # points of XY that are one in large dots
FLATTEST = 5.1                      # how many times wider than high it can be before it no longer looks like one


class Oval:
    """A ring pressed flat, so that it fills most of a strip. Its points begin at the top and go around to the right,
    all as far from each other."""

    def __init__(self, x, y, w, h):
        self.middle = x + w / 2, y + h / 2
        # How far a line may go from the ring, out and in.
        self.swing = h * (.2 if w > h * 2.5 else .145)
        high = max(1, h / 2 - self.swing - 2)
        wide = max(1, min(w / 2 - self.swing - 2, high * FLATTEST))

        def bent(part):
            return math.copysign(abs(part) ** (2 / SHAPE), part)
        many = RING * 8
        fine = [(x + w / 2 + wide * bent(math.sin(2 * math.pi * n / many)),
                 y + h / 2 - high * bent(math.cos(2 * math.pi * n / many))) for n in range(many + 1)]
        way = [0.0]
        for a, b in zip(fine, fine[1:]):
            way.append(way[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        at, points = 1, []
        for n in range(RING):
            far = way[-1] * n / RING
            while way[at] < far:
                at += 1
            part = (far - way[at - 1]) / (way[at] - way[at - 1])
            points.append([a + (b - a) * part for a, b in zip(fine[at - 1], fine[at])])
        self.points = []            # each with the way out of the ring there
        for n, (px, py) in enumerate(points):
            before, after = points[n - 1], points[(n + 1) % RING]
            dx, dy = after[0] - before[0], after[1] - before[1]
            far = math.hypot(dx, dy)
            self.points.append((px, py, dy / far * self.swing, -dx / far * self.swing))

    def bend(self, values, size=1.0):
        """The points of a closed line that goes out and in by values from -1 to 1. Its size is that of the whole ring,
        which is a point in the middle at 0."""
        mx, my = self.middle
        out = [(mx + (px - mx + ox * v) * size, my + (py - my + oy * v) * size)
               for (px, py, ox, oy), v in zip(self.points, values)]
        return out + out[:1]


def calm(values):
    """Only the slow movement of (across, up), as large as the whole was, or in height nearly twice that. In large dots
    the quick one would fill everything between the lines."""
    rows = []
    for side, more in zip(zip(*values[-len(values) * 2 // 3:]), (1, 1.8)):
        slow = [sum(side[n:n + CALM]) / CALM for n in range(0, len(side) - CALM + 1, 3)]
        most = max(map(abs, slow))
        rows.append([v * min(8, min(1, max(map(abs, side)) * more) / most) for v in slow] if most else slow)
    return list(zip(*rows))


class VisualView:
    def __init__(self, gfx, visual):
        self.g, self.v = gfx, visual
        self.oval, self.room = None, None
        self.whole = False              # it has the whole screen, where all is larger

    def draw(self, kind, x, y, w, h):
        self.whole = h > 300
        {"wave": self.wave, "scope": self.scope, "scope_xy": self.scope_xy, "level": self.levels}.get(
            kind, self.bars)(x, y, w, h)

    def small(self, x, y):
        """Low, middle and high sound as three small bars for the header, 16 wide and 16 high."""
        bands, parts = self.v.bands, (0.5, 1.0, 0.7)        # which stand still if nothing is measured
        if self.v.proc and any(bands):
            low, high = len(bands) * 3 // 10, len(bands) * 7 // 10
            parts = max(bands[:low]), max(bands[low:high]), max(bands[high:])
        for n, part in enumerate(parts):
            tall = 3 + round(13 * part) if G.LOOK == "smooth" else max(1, round(part * 8)) * 2
            self.g.box(x + n * 6, y + 16 - tall, 4, tall, G.ACCENT)

    def bars(self, x, y, w, h):
        g, v = self.g, self.v
        if G.LOOK != "smooth":
            return self.blocks(x, y, w, h)
        slot = w / len(v.bands)
        wide = max(2, round(slot * .76))
        round_by, marks, thick = min(G.CORNERS, wide // 2, 4), [], 4 if self.whole else 2
        for n, (band, cap) in enumerate(zip(v.bands, v.caps)):
            left = x + round(slot * n + (slot - wide) / 2)
            tall = max(2, round((h - 6) * band))
            g.box(left, y + h - tall, wide, tall, G.VISUAL, round_by)
            if cap > .02:
                marks.append((left, y + h - 2 - thick - max(2, round((h - 6) * cap)), wide, thick))
        g.boxes(marks, G.like(G.WARN, G.VISUAL))

    def blocks(self, x, y, w, h):
        """The bars as stacks of blocks. The high ones have other colors."""
        v = self.v
        slot = w / len(v.bands)
        wide, step = int(slot * .8), 16 if self.whole else max(4, min(8, int(slot * .3)))
        rows, parts = h // step, ([], [], [])
        for n, (band, cap) in enumerate(zip(v.bands, v.caps)):
            lit, top = max(1, round(band * rows)), round(cap * rows) - 1
            left = x + int(slot * n + (slot - wide) / 2)
            for row in [*range(lit)] + [top] * (top >= lit):
                parts[(row >= rows * .55) + (row >= rows * .8)].append(
                    (left, y + h - (row + 1) * step + step // 4, wide, step - step // 4))
        for places, color in zip(parts, (G.VISUAL, G.ACCENT, G.WARN)):
            self.g.boxes(places, G.like(color, G.VISUAL))

    def levels(self, x, y, w, h):
        """The left and right loudness as two rows of lamps, with a scale in decibels between them."""
        g, v, big = self.g, self.v, self.whole
        scale, size, margin = (44, 17, 40) if big else (20, 11, 26)
        left, width = x + margin, w - margin - 8 - 12 * big
        tall, slot = h // 4 if big else min((h - scale) // 2, 22), width / LAMPS
        soft, loud = G.like(G.SOFT, G.VISUAL), G.like(G.WARN, G.VISUAL)
        middle = y + h // 2
        quiet, lit, high = [], [], []
        for side in (0, 1):
            top_row = middle - scale // 2 - tall if side == 0 else middle + scale // 2
            top = int(v.tops[side] * LAMPS) - 1
            for n in range(LAMPS):
                on = n < v.levels[side] * LAMPS or n == top
                (quiet if not on else lit if n < LAMPS - 4 else high).append(
                    (left + int(slot * n), top_row, max(2, int(slot * .75)), tall))
        g.boxes(quiet, G.weaker(soft, 20))
        g.boxes(lit, G.VISUAL)
        g.boxes(high, loud)
        for n, text in enumerate(("L", "dB", "R")):
            g.text(text, x + (20 if big else 10), middle + (n - 1) * (scale + tall) // 2, size, soft, "centre")
        # A number every twelve decibels, and a mark in the middle between two of them.
        for dB in range(0, RANGE, 6):
            at, color = left + round(width * (RANGE - dB) / RANGE), loud if dB < 6 else soft
            if dB % 12 == 0:
                g.text(f"-{dB}" if dB else "0", at, middle, size, color, "centre")
            else:
                g.box(at, middle - 2 - 3 * big, 1 + big, 5 + 6 * big, color)

    def path(self, trace, room, points):
        """Where a line was drawn, or where it is to be. Older lines stay there while they fade away."""
        where = room, trace.size
        if not trace.path or trace.path[0] != where:
            trace.path = where, self.g.path(points(trace.values, trace.size))
        return trace.path[1]

    def wave(self, x, y, w, h):
        g, v, middle = self.g, self.v, y + h / 2
        if G.LOOK != "smooth":
            for trace, percent in [(t, 28) for t in v.trail[2:3]] + [(v.wave, 100)]:
                self.steps(trace.values, x, y, w, h, G.weaker(G.VISUAL, percent))
            return

        def points(values, _size):
            step = w / (len(values) - 1)
            return [(x + n * step, middle - p * h * .46) for n, p in enumerate(values)]
        for age in range(len(v.trail), 0, -1):          # the oldest first, the newest on top
            color = G.weaker(G.VISUAL, 62 * (GHOSTS + 1 - age) // (GHOSTS + 1))
            g.lines(self.path(v.trail[age - 1], (x, y, w, h), points), [(0, 0, color)])
        faint, path = G.weaker(G.VISUAL, 55), self.path(v.wave, (x, y, w, h), points)
        if self.whole:
            return self.light(path, G.VISUAL, 0, True)
        g.lines(path, [(0, -1, faint), (0, 1, faint), (0, 0, G.VISUAL)])

    def steps(self, wave, x, y, w, h, color):
        """The wave in large dots. Each column has all of those between the height before it and its own."""
        dot = max(2, round(w / 100))
        last, places, columns = h // 2 // dot, [], w // dot
        for n in range(columns):
            now = int(h * (.5 - .46 * wave[n * (len(wave) - 1) // (columns - 1)]) / dot)
            places.append((x + n * dot, y + min(last, now) * dot, dot, (abs(now - last) + 1) * dot))
            last = now
        self.g.boxes(places, color)

    def scope(self, x, y, w, h):
        """A line that is bent to a ring, which opens out of its middle as the sound gets louder. The left side lies
        over the right one, so that it can be seen where the two are different."""
        room = x, y, w, h
        if self.room != room:
            self.oval, self.room = Oval(*room), room
        if self.v.traces:
            self.glow(self.v.traces, room, self.oval.bend, self.v.traces[0][0].size)

    def scope_xy(self, x, y, w, h):
        """A light that the sound moves across, and what is different between its two sides up and down. The second line
        is the first one upside down."""
        shown = self.v.knots
        mx, my, wide, high = x + w / 2, y + h / 2, min(w * .47, h * 1.6), h * .45

        def points(values, size):
            values = values if G.LOOK == "smooth" else calm(values)
            return [(mx + a * wide * size, my - b * high * size) for a, b in values]
        if shown:
            first = shown[0][0]
            self.glow(shown, (x, y, w, h), points, max(abs(far) for pair in first.values for far in pair) * first.size,
                      True)

    def glow(self, shown, room, points, size, heavy=False):
        """The two lines of an oscilloscope, and the light of older ones that stays for a moment. Small ones are weaker,
        so that nothing is left in the middle when it is quiet."""
        seen = min(100, int((size - .05) * 600))
        if seen <= 0:
            return
        colors = [G.weaker(color, seen) for color in (G.VISUAL, G.like(G.WARN, G.VISUAL))]
        if G.LOOK != "smooth":
            lines = [(points(line.values, line.size), color) for line, color in zip(shown[0], colors)]
            return self.dots(lines[::-1], room)
        for age in range(len(shown) - 1, -1, -1):
            for line, color in reversed(list(zip(shown[age], colors))):
                self.light(self.path(line, room, points), color, age, heavy)

    def light(self, path, color, age, heavy):
        """A line that glows, or its light from a moment ago."""
        if age:
            return self.g.lines(path, [(0, 0, G.weaker(color, 40 // age))])
        glow, soft = G.weaker(color, 12), G.weaker(color, 60)
        if self.whole:
            return self.g.lines(path, [
                *((dx, dy, glow) for dx, dy in ((-3, -3), (3, 3), (-3, 3), (3, -3))),
                *((dx, dy, soft) for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2))),
                *((dx, dy, color) for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (0, 0)))])
        if heavy:
            return self.g.lines(path, [(-2, 0, glow), (3, 0, glow), (0, -2, glow), (0, 3, glow), (-1, 0, soft),
                                       (0, -1, soft), (1, 1, soft), (1, 0, color), (0, 1, color), (0, 0, color)])
        self.g.lines(path, [(-2, 0, glow), (2, 0, glow), (0, -2, glow), (0, 2, glow), (1, 0, soft), (0, 1, soft),
                            (0, 0, color)])

    def dots(self, lines, room):
        """Lines in large dots, each (points, color)."""
        x, y, w, h = (int(n) for n in room)
        dot = max(2, round(min(w / 100, h / 36)))
        if self.g.dotted([(self.g.path([((px - x) / dot, (py - y) / dot) for px, py in points]), color)
                          for points, color in lines], x, y, math.ceil(w / dot), math.ceil(h / dot), dot):
            return
        for points, color in lines:
            self.slow_dots(points, x, y, dot, color)

    def slow_dots(self, points, x, y, dot, color):
        """The same for one line, dot by dot."""
        lit = set()
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            # As many in between as there are dots on the way.
            steps = max(1, math.ceil(max(abs(bx - ax), abs(by - ay)) / dot))
            for step in range(steps):
                across, down = ax + (bx - ax) * step / steps - x, ay + (by - ay) * step / steps - y
                lit.add((int(across / dot), int(down / dot)))
        self.g.boxes([(x + column * dot, y + row * dot, dot, dot) for column, row in lit], color)
