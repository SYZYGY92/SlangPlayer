"""On-screen keyboard, with whole-word keys for typing web addresses."""

from . import gfx as G

ROWS = [
    ["https://", "http://", "www.", ".com", ".net", ".org"],
    list("1234567890"),
    list("qwertyuiop"),
    list("asdfghjkl-"),
    list("zxcvbnm._/"),
    list(":?=&%+~@#,"),
    [".mp3", ".aac", ".ogg", ".flac", ".m3u", ".m3u8", ".pls"],
]
SHIFTED = [ROWS[0], list("!\"$'()*[]|"), list("QWERTYUIOP"), list("ASDFGHJKL_"),
           list("ZXCVBNM;\\/"), ROWS[5], ["/live", "/stream", "/radio", ".wav", ".mp4", ".hls"]]
TOP = 106                           # where the keys begin


class Keyboard:
    """The rows with whole words are only there for an address. A name begins with a capital letter. on_change is told
    the text as it is typed."""

    def __init__(self, heading, text, on_done, on_cancel, address=False, on_change=None):
        self.heading, self.text, self.cursor = heading, text, len(text)
        self.on_done, self.on_cancel, self.on_change = on_done, on_cancel, on_change
        self.part = slice(0, 7) if address else slice(1, 6)
        self.high = 44 if address or on_change else 56      # of a key
        self.shift = self.first = not address and not on_change and not text
        self.row, self.col = 2 if address else 1, 0

    @property
    def rows(self):
        return (SHIFTED if self.shift else ROWS)[self.part]

    @property
    def bottom(self):
        return TOP + len(self.rows) * (self.high + 3)

    def dpad(self, x, y):
        old = len(self.rows[self.row])
        if x:
            self.col = (self.col + x) % old
        if y:
            self.row = (self.row + y) % len(self.rows)
            # Rows hold different numbers of keys: stay under the same spot.
            new = len(self.rows[self.row])
            if new != old:
                self.col = min(new - 1, int((self.col + 0.5) * new / old))

    def insert(self, piece):
        if len(self.text) + len(piece) <= 2000:
            self.text = self.text[:self.cursor] + piece + self.text[self.cursor:]
            self.cursor += len(piece)
        if self.first:
            self.shift = self.first = False

    def button(self, name):
        before = self.text
        if name == "A":
            self.insert(self.rows[self.row][self.col])
        elif name == "B" and self.cursor:
            self.text = self.text[:self.cursor - 1] + self.text[self.cursor:]
            self.cursor -= 1
        elif name == "X":
            self.insert(" ")
        elif name == "Y":
            self.shift = not self.shift
            self.col = min(self.col, len(self.rows[self.row]) - 1)
        elif name in ("L1", "R1"):
            step = 1 if name == "R1" else -1
            self.cursor = max(0, min(len(self.text), self.cursor + step))
        elif name in ("L2", "R2"):
            self.cursor = len(self.text) if name == "R2" else 0
        elif name == "START":
            self.on_done(self.text)
        elif name == "SELECT":
            self.on_cancel()
        if self.on_change and self.text != before:
            self.on_change(self.text)

    def draw(self, g):
        g.text(self.heading, 20, 28, 17, G.SOFT)
        g.panel(16, 48, 608, 44)
        g.box(16, 90, 608, 2, G.ACCENT)
        # Show the text around the cursor.
        before = g.fit(self.text[:self.cursor], 17, 430, keep_end=True)
        x = 26 + g.text(before, 26, 70)
        g.box(x + 1, 58, 2, 24, G.ACCENT)
        g.text(self.text[self.cursor:], x + 6, 70, room=max(20, 612 - x))
        for r, row in enumerate(self.rows):
            wide = 608 / len(row)
            for c, key in enumerate(row):
                on = (r, c) == (self.row, self.col)
                x0, y0 = 16 + c * wide, TOP + r * (self.high + 3)
                if on:
                    g.box(x0 + 1, y0, wide - 3, self.high, G.SELECT, round=G.CORNERS)
                else:
                    g.panel(x0 + 1, y0, wide - 3, self.high, G.CORNERS)
                g.text(key, x0 + wide / 2, y0 + self.high / 2 - 1, 15 if len(key) > 1 else 17,
                       G.SELECT_TEXT if on else G.TEXT, "centre")
