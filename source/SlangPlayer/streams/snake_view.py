"""Draws the hidden game as on the display of an old phone, and its high scores.

These colors are never transparent, as the game is hard enough already.
"""

from . import gfx as G
from .signs import DOTS, in_dots
from .snake import HIGH, LIVES, WIDE, Initials

# Signs of 3 by 5 dots. Each digit stands for a row from the top, and its three bits for the dots in that.
FONT = dict(sign.split("=") for sign in (
    "0=75557 1=26227 2=71747 3=71717 4=55711 5=74717 6=74757 7=71111 8=75757 9=75717 :=02020 -=00700 <=12421 "
    "A=25755 B=65656 C=34443 D=65556 E=74647 F=74644 G=34553 H=55755 I=72227 J=11152 K=55655 L=44447 M=57755 N=65555 "
    "O=25552 P=65644 Q=25563 R=65655 S=34216 T=72222 U=55557 V=55552 W=55775 X=55255 Y=55222 Z=71247").split())
NOTE = "..oo. ..o.o ..o.. ooo.. ooo..".split()
ACROSS, DOWN = WIDE * 5 + 3, HIGH * 5 + 10      # the size of the display in dots
DOT = 4                                         # how many pixels wide a dot is
EDGE, BAR = 12, 40
ROW = 25                                        # the height of a line of the high scores


def played(seconds):
    return f"{seconds // 60}:{seconds % 60:02}"


def many(n, what, more=""):
    return f"{n} {what if n == 1 else more or what + 's'}"


def full(color):
    return (*color[:3], 255)


class SnakeView:
    def __init__(self, gfx):
        self.g = gfx
        self.made = {}

    def sign(self, name, rows, wanted, x, y, dot, color):
        """What is drawn in some rows with the wanted letters, in dots of so many pixels."""
        if (name, wanted) not in self.made:
            self.made[name, wanted] = self.g.mask(len(rows[0]), len(rows), in_dots(rows, 1, 0, wanted), sharp=True)
        self.g.stamp(self.made[name, wanted], x, y, len(rows[0]) * dot, len(rows) * dot, color)

    def write(self, text, x, y, dot, color):
        """Signs like those on the display, each three dots wide with a free one behind it."""
        for n, sign in enumerate(text):
            if sign in FONT:
                self.sign(sign, [f"{int(row):03b}" for row in FONT[sign]], "1", x + n * 4 * dot, y, dot, color)

    def box(self, x, y, w, h):
        self.g.box(x, y, w, h, G.LINE, G.CORNERS)
        self.g.box(x + 2, y + 2, w - 4, h - 4, G.BG, max(0, G.CORNERS - 2))

    # -- the game ----------------------------------------------------------

    def draw(self, game, scores, said="", first=False, new=None):
        """The game in a box in the middle of the screen. said is what the app has to say, first that the game was found
        just now, and new the place of its result among the high scores."""
        g, wide, high = self.g, ACROSS * DOT, DOWN * DOT
        x, y = (G.W - wide) // 2, (G.H - high - BAR - EDGE) // 2 + BAR
        self.box(x - EDGE, y - BAR, wide + 2 * EDGE, high + BAR + EDGE)
        best = "" if said or not scores else f"Best {scores[0][1]}"
        used = g.text(best, x + wide, y - 20, 15, full(G.SOFT), "right")
        g.text(said or "Snake", x, y - 20, 15 if said else 17, full(G.TEXT), room=wide - used - 10)
        self.display(game, x, y)
        lines = self.notice(game, scores, first)
        if lines:
            self.put_notice(lines, scores, new, x + wide // 2, y + high // 2)

    def notice(self, game, scores, first):
        """What to do now, as (size, color, text), or (0, None, n) for a line of the high scores."""
        def words(size, color, *texts):
            return [(size, color, text) for text in texts]
        if game.state == "ready":
            if first and not game.steps:
                return words(24, G.ACCENT, "You found it!") + words(
                    15, G.TEXT, "And two new themes:", "Arcade and Dot Matrix", "", "Press a direction.",
                    "START pauses, B leaves.")
            return words(24, G.ACCENT, "Go on" if game.lives < LIVES else "Ready?") + words(
                15, G.TEXT, "Press a direction.", "START pauses, B leaves.")
        if game.state == "paused":
            return words(24, G.ACCENT, "Paused") + words(15, G.TEXT, "A to go on, B to leave")
        if game.state == "over":
            return words(24, G.ACCENT, "Game over" if game.food is not None else "You did it!") + [
                (0, None, n) for n in range(len(scores))] + words(15, G.SOFT, "A to play again, B to leave")
        return []

    def put_notice(self, lines, scores, new, middle, y):
        g = self.g
        high = {24: 34, 15: 22, 0: ROW}
        tall = sum(high[size] if text != "" else 8 for size, _color, text in lines)
        wide = max(g.width(text, size) if size else self.row_wide() for size, _color, text in lines) + 32
        y -= tall // 2
        self.box(middle - wide // 2, y - 10, wide, tall + 20)
        for size, color, text in lines:
            step = high[size] if text != "" else 8
            if size:
                g.text(text, middle, y + step // 2, size, full(color), "centre")
            else:
                self.score_row(text, scores[text], middle - self.row_wide() // 2, y + step // 2, text == new)
            y += step

    @staticmethod
    def row_wide(dot=3):
        return (1 + 3 + 4 + 5) * 4 * dot - 4 * dot + 3 * 14 + 16

    def score_row(self, n, score, x, y, new=False, dot=3):
        """A line of the high scores with its middle at y. The new one stands out."""
        who, points, seconds = score
        if new:
            self.g.box(x, y - ROW // 2, self.row_wide(dot), ROW, G.SELECT, min(6, G.CORNERS))
        x += 8
        for text, color in ((str(n + 1), G.SOFT), ((who or "---").ljust(3), G.ACCENT), (f"{points:04}", G.TEXT),
                            (played(seconds).rjust(5), G.SOFT)):
            self.write(text, x, y - 5 * dot // 2, dot, G.SELECT_TEXT if new else color)
            x += (len(text) * 4 - 1) * dot + 14

    def display(self, game, x0, y0):
        """Points, time and lives, and the field below in its frame, all of it in large dots. Each place on the field
        has five by five of them, but its last row and column stay free, which keeps the snake's coils apart."""
        g = self.g
        snake, other, text = full(G.ACCENT), full(G.WARN), full(G.TEXT)

        def fill(x, y, wide, high, color):
            g.box(x0 + x * DOT, y0 + y * DOT, wide * DOT, high * DOT, color)
        self.write(f"{game.score:04}", x0, y0, DOT, text)
        time = played(game.seconds)
        self.write(time, x0 + (ACROSS - len(time) * 4 + 1) // 2 * DOT, y0, DOT, text)
        small = DOT // 2
        for n in range(1, LIVES + 1):
            left = LIVES - n < game.lives
            for wanted, color in (("#", snake), ("o", other)):
                self.sign("heart", DOTS["heart"], wanted, x0 + ACROSS * DOT - (15 * n - 2) * small, y0, small,
                          color if left else (*G.SOFT[:3], 64))
        top = 7
        for y in (top, DOWN - 1):
            fill(0, y, ACROSS, 1, text)
        for x in (0, ACROSS - 1):
            fill(x, top, 1, DOWN - top, text)

        def corner(place):
            return 2 + place % WIDE * 5, top + 2 + place // WIDE * 5
        if game.food is not None:
            x, y = corner(game.food)
            self.sign("note", NOTE, "o", x0 + x * DOT, y0 + y * DOT - DOT // 2, DOT, other)
        if game.visible:
            for n in range(len(game.body) - 1, 0, -1):
                x, y = corner(game.body[n])
                # To the part before this one, over the free dots between them.
                before = corner(game.body[n - 1])
                dx, dy = (before[0] - x) // 5, (before[1] - y) // 5
                if n < len(game.body) - 1:
                    fill(x, y, 4, 4, snake)
                elif dx:                            # the plug at the end of the cable
                    fill(x if dx > 0 else x + 1, y + 1, 3, 2, other)
                    fill(x + 3 if dx > 0 else x, y, 1, 4, other)
                else:
                    fill(x + 1, y if dy > 0 else y + 1, 2, 3, other)
                    fill(x, y + 3 if dy > 0 else y, 4, 1, other)
                if dx:
                    fill(x + 4 if dx > 0 else x - 1, y, 1, 4, snake)
                else:
                    fill(x, y + 4 if dy > 0 else y - 1, 4, 1, snake)
            x, y = corner(game.body[0])
            dx, dy = game.way
            fill(x, y, 4, 4, snake)
            fill(x + 2 if dx > 0 else x + 1, y + 2 if dy > 0 else y + 1, 1, 1, G.BG)
            ahead = game.ahead(game.body[0], game.way)
            if game.steps % 4 < 2 and ahead is not None and ahead not in game.body:        # its tongue
                fill(x + 1.5 + dx * 3, y + 1.5 + dy * 3, 2 if dx else 1, 2 if dy else 1, other)
        if G.LOOK == "dots":
            # On the display of a phone the dots do not touch each other.
            if "gaps" not in self.made:
                row = (b"\0" * (DOT - 1) + b"\xff") * ACROSS
                self.made["gaps"] = g.mask(len(row), DOWN * DOT, (row * (DOT - 1) + b"\xff" * len(row)) * DOWN)
            g.stamp(self.made["gaps"], x0, y0, ACROSS * DOT, DOWN * DOT, G.BG)

    # -- the initials ------------------------------------------------------

    def draw_initials(self, initials, game):
        """Asks for the letters of a new high score. This takes the place of the game."""
        g, key_wide, key_high, dot = self.g, 40, 36, 6
        wide, high = Initials.WIDE * key_wide + 28, 316
        x, y, middle = (G.W - wide) // 2, (G.H - high) // 2, G.W // 2
        self.box(x, y, wide, high)
        g.text("High score!", middle, y + 28, 24, full(G.ACCENT), "centre")
        g.text(f"{many(game.score, 'point')} in {played(game.seconds)}", middle, y + 58, 15, full(G.TEXT), "centre")
        left = middle - (initials.MOST * 5 - 2) * dot // 2
        for n in range(initials.MOST):
            at = left + n * 5 * dot
            self.write(initials.text[n:n + 1], at, y + 84, dot, full(G.TEXT))
            g.box(at, y + 84 + 6 * dot, 3 * dot, 3, full(G.ACCENT if n == len(initials.text) else G.SOFT))
        for n, key in enumerate(initials.KEYS):
            row, column = divmod(n, initials.WIDE)
            at, top, on = x + 14 + column * key_wide, y + 156 + row * key_high, n == initials.at
            if on:
                g.box(at, top, key_wide, key_high, full(G.SELECT), min(8, G.CORNERS))
            color = G.SELECT_TEXT if on else G.TEXT if n < 26 else G.ACCENT
            self.write(key, at + (key_wide - (len(key) * 4 - 1) * 3) // 2, top + (key_high - 15) // 2, 3, full(color))
