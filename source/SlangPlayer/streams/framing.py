"""Which part of a theme's picture is seen, and where that lies on the screen. The Theme Maker and SlangPlayer for
Android work it out in the same way, so a theme looks alike everywhere."""

import math
from typing import NamedTuple

WHOLE, MOST = 0, 400                # the zoom that shows the whole picture on any screen, and the largest one


class Framing(NamedTuple):
    """At a zoom of 100 the picture just fills the screen. Below that more of it is seen, down to all of it with the
    background color around it. x and y say which place of the picture comes to the middle of the screen, as far as its
    edges allow, in percent from its left and upper edge. blur is in percent, too."""
    zoom: float = 100
    x: float = 50
    y: float = 50
    blur: int = 0


def limit(value, low, high):
    return max(low, min(high, value))


class Fit:
    """Where a picture lies on a screen. The sizes are (width, height), and so are place and size, in dots."""

    def __init__(self, framing, picture, screen):
        self.framing, self.screen = framing, screen
        sides = [room / side for room, side in zip(screen, picture)]
        self.least = min(sides) / max(sides) * 100          # the zoom that shows the whole picture
        self.range = math.log(MOST / self.least)
        self.zoom = limit(framing.zoom, self.least, MOST)
        self.size = [side * max(sides) * self.zoom / 100 for side in picture]
        self.place = []
        for middle, size, room in zip((framing.x, framing.y), self.size, screen):
            self.place.append(limit(room / 2 - size * middle / 100, min(0, room - size), max(0, room - size)))

    @property
    def loose(self):
        """Whether the picture has another shape than the screen, so that it can show more than what fills that."""
        return self.least < 99

    @property
    def whole(self):
        return self.loose and self.zoom <= self.least * 1.002

    @property
    def full(self):
        return abs(self.zoom - 100) < .05

    @property
    def amount(self):
        """The zoom as a part of its slider. Each step there makes the picture larger by the same part of itself."""
        return math.log(self.zoom / self.least) / self.range

    def way(self, side):
        """How far the picture is moved along the way it can go, from 0 to 1, or None if there is none. side is 0 for
        left and right, and 1 for up and down."""
        rest = self.screen[side] - self.size[side]
        return None if abs(rest) < 1 else self.place[side] / rest

    def zoomed(self, amount):
        """The framing with the slider for the zoom at another place. It holds on where the picture fills the screen,
        which no step of .05 can miss. A side that gets shorter than the screen lies in its middle, as nobody chose a
        place for it."""
        full = math.log(100 / self.least) / self.range
        zoom = 100 if abs(amount - full) < .0251 else self.least * math.exp(self.range * amount)
        x, y = (50 if size > room - 1 > size * zoom / self.zoom else middle
                for middle, size, room in zip(self.framing[1:3], self.size, self.screen))
        if not self.loose:
            zoom = max(zoom, 100)
        elif zoom <= self.least * 1.002:
            zoom = WHOLE
        return self.framing._replace(zoom=zoom, x=x, y=y)

    def moved(self, side, to):
        """The framing with the picture moved to another part of its way."""
        room, size = self.screen[side], self.size[side]
        return self.framing._replace(**{"xy"[side]: (room / 2 - (room - size) * to) / size * 100})
