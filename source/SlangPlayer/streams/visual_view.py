"""Draws the picture of the sound, as bars, a level meter, a waveform or the ring of an oscilloscope."""

import math

from . import gfx as G
from .visual import GHOSTS, RANGE, RING

LAMPS = 32                          # of the level meter, each of 1.5 dB
SHAPE = 2.3                         # of the ring, between an ellipse and a box
FLATTEST = 4.2                      # how many times wider than high it can be before it no longer looks like one


class Oval:
    """A ring pressed flat, so that it fills most of a strip. Its points begin at the top and go around to the right,
    all as far from each other."""

    def __init__(self, x, y, w, h):
        # How far a line may go from the ring, out and in.
        self.swing = h * (.14 if w > h * 2.5 else .1)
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

    def bend(self, values):
        """The points of a closed line that goes out and in by values from -1 to 1."""
        out = [(px + ox * v, py + oy * v) for (px, py, ox, oy), v in zip(self.points, values)]
        return out + out[:1]


class VisualView:
    def __init__(self, gfx, visual):
        self.g, self.v = gfx, visual
        self.oval, self.room = None, None

    def draw(self, kind, x, y, w, h):
        {"wave": self.wave, "scope": self.scope, "level": self.levels}.get(kind, self.bars)(x, y, w, h)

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
        round_by, marks = min(G.CORNERS, wide // 2, 4), []
        for n, (band, cap) in enumerate(zip(v.bands, v.caps)):
            left = x + round(slot * n + (slot - wide) / 2)
            tall = max(2, round((h - 6) * band))
            g.box(left, y + h - tall, wide, tall, G.VISUAL, round_by)
            if cap > .02:
                marks.append((left, y + h - 4 - max(2, round((h - 6) * cap)), wide, 2))
        g.boxes(marks, G.like(G.WARN, G.VISUAL))

    def blocks(self, x, y, w, h):
        """The bars as stacks of blocks. The high ones have other colors."""
        v = self.v
        slot = w / len(v.bands)
        wide, step = int(slot * .8), max(4, min(8, int(slot * .3)))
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
        g, v, scale = self.g, self.v, 20
        left, width = x + 26, w - 34
        tall, slot = min((h - scale) // 2, 22), width / LAMPS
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
            g.text(text, x + 10, middle + (n - 1) * (scale + tall) // 2, 11, soft, "centre")
        # A number every twelve decibels, and a mark in the middle between two of them.
        for dB in range(0, RANGE, 6):
            at, color = left + round(width * (RANGE - dB) / RANGE), loud if dB < 6 else soft
            if dB % 12 == 0:
                g.text(f"-{dB}" if dB else "0", at, middle, 11, color, "centre")
            else:
                g.box(at, middle - 2, 1, 5, color)

    def path(self, trace, room, points):
        """Where a line was drawn, or where it is to be. Older lines stay there while they fade away."""
        if not trace.path or trace.path[0] != room:
            trace.path = room, self.g.path(points(trace.values))
        return trace.path[1]

    def wave(self, x, y, w, h):
        g, v, middle = self.g, self.v, y + h / 2
        if G.LOOK != "smooth":
            for trace, percent in [(t, 28) for t in v.trail[2:3]] + [(v.wave, 100)]:
                self.steps(trace.values, x, y, w, h, G.weaker(G.VISUAL, percent))
            return

        def points(values):
            step = w / (len(values) - 1)
            return [(x + n * step, middle - p * h * .46) for n, p in enumerate(values)]
        for age in range(len(v.trail), 0, -1):          # the oldest first, the newest on top
            color = G.weaker(G.VISUAL, 62 * (GHOSTS + 1 - age) // (GHOSTS + 1))
            g.lines(self.path(v.trail[age - 1], (x, y, w, h), points), [(0, 0, color)])
        faint = G.weaker(G.VISUAL, 55)
        g.lines(self.path(v.wave, (x, y, w, h), points), [(0, -1, faint), (0, 1, faint), (0, 0, G.VISUAL)])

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
        """A line that is bent to a ring. The left side of the sound lies over the right one, so that it can be seen
        where the two are different."""
        g, room = self.g, (x, y, w, h)
        if self.room != room:
            self.oval, self.room = Oval(*room), room
        colors = G.VISUAL, G.like(G.WARN, G.VISUAL)
        shown = self.v.traces or [None]
        if G.LOOK != "smooth":
            for side in (1, 0):
                self.dots(self.oval.bend(shown[0][side].values if shown[0] else [0.0] * RING), room, colors[side])
            return
        if not shown[0]:
            return g.lines(g.path(self.oval.bend([0.0] * RING)), [(0, 0, colors[0]), (0, 1, G.weaker(colors[0], 55))])
        for age in range(len(shown) - 1, -1, -1):
            for side in (1, 0):
                path, color = self.path(shown[age][side], room, self.oval.bend), colors[side]
                if age:                                 # the light that stays for a moment
                    g.lines(path, [(0, 0, G.weaker(color, 40 // age))])
                else:
                    glow, soft = G.weaker(color, 12), G.weaker(color, 60)
                    g.lines(path, [(-2, 0, glow), (2, 0, glow), (0, -2, glow), (0, 2, glow), (1, 0, soft),
                                   (0, 1, soft), (0, 0, color)])

    def dots(self, points, room, color):
        """A line in large dots."""
        x, y, w, h = room
        dot = max(2, round(min(w / 100, h / 36)))
        lit = set()
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            # As many in between as there are dots on the way.
            steps = max(1, math.ceil(max(abs(bx - ax), abs(by - ay)) / dot))
            for step in range(steps):
                across, down = ax + (bx - ax) * step / steps - x, ay + (by - ay) * step / steps - y
                lit.add((int(across / dot), int(down / dot)))
        self.g.boxes([(x + column * dot, y + row * dot, dot, dot) for column, row in lit], color)
