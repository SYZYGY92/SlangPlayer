"""Draws the SlangPlayer logo: the S is a snake whose tail ends in a headphone plug.

    python source/logo.py       needs fonttools, and Microsoft Edge to turn the drawings into PNG

Makes the files in the logo folder, the app icons, and the letter art for the About page.
"""

import math
import os
import subprocess
import tempfile
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
APP = HERE / "SlangPlayer"
OUT = HERE.parent / "logo"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

GREEN, DARK, LIGHT = "#2fc41a", "#14790c", "#a5f45a"
GOLD, GOLD_DARK = "#f2b632", "#9a6410"

# The middle of the snake, from the head to the tail.
BONES = [(92, 36), (80, 19), (56, 10), (32, 18), (24, 38), (37, 55), (56, 64), (76, 76),
         (83, 96), (71, 115), (49, 119), (30, 110)]


def curve(points, steps=24):
    points = [points[0]] + points + [points[-1]]
    out = []
    for i in range(1, len(points) - 2):
        a, b, c, d = points[i - 1:i + 3]
        for n in range(steps):
            t = n / steps
            out.append(tuple(.5 * (2 * b[k] + (c[k] - a[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t
                                   + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * t ** 3) for k in (0, 1)))
    return out + [points[-1]]


def even(points, count):
    far = [0]
    for a, b in zip(points, points[1:]):
        far.append(far[-1] + math.dist(a, b))
    out, i = [], 0
    for n in range(count):
        want = far[-1] * n / (count - 1)
        while i < len(far) - 2 and far[i + 1] < want:
            i += 1
        t = (want - far[i]) / ((far[i + 1] - far[i]) or 1)
        out.append(tuple(points[i][k] + (points[i + 1][k] - points[i][k]) * t for k in (0, 1)))
    return out


LINE = even(curve(BONES), 241)


def half_width(t):
    """Half the thickness of the body: 0 is the neck, 1 the tail."""
    stops = [(0, 8.6), (.08, 8.8), (.25, 10.8), (.62, 11), (.85, 8.4), (1, 6)]
    for (a, x), (b, y) in zip(stops, stops[1:]):
        if t <= b:
            f = (t - a) / (b - a)
            return x + (y - x) * f * f * (3 - 2 * f)
    return stops[-1][1]


def at(t, side):
    """A point on the body. side is -1 to 1, from edge to edge."""
    i = min(max(t, 0), 1) * (len(LINE) - 1)
    n = min(int(i), len(LINE) - 2)
    a, b, f = LINE[n], LINE[n + 1], i - n
    long = math.dist(a, b)
    dx, dy = (b[0] - a[0]) / long, (b[1] - a[1]) / long
    w = half_width(min(max(t, 0), 1)) * side
    return a[0] + (b[0] - a[0]) * f - dy * w, a[1] + (b[1] - a[1]) * f + dx * w


def shape(points):
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in points) + "Z"


def snake(simple=False):
    steps = [n / 160 for n in range(161)]
    body = shape([at(t, 1) for t in steps] + [at(t, -1) for t in reversed(steps)])
    parts = []

    # The plug, drawn pointing left from the end of the tail and then turned to fit it.
    (x0, y0), (x1, y1) = LINE[-8], LINE[-1]
    turn = math.degrees(math.atan2(y1 - y0, x1 - x0)) - 180
    plug = (f'<g transform="translate({x1:.2f} {y1:.2f}) rotate({turn:.1f})">'
            f'<path fill="{GOLD}" d="M2 -7.4H-10.5V7.4H2ZM-10.5 -3.9H-19V3.9H-10.5ZM-20.6 -3.9H-23.6V3.9H-20.6Z'
            f'M-25.2 -3.9H-27.4L-29 -2.9L-30.4 -3.6L-35 0L-30.4 3.6L-29 2.9L-27.4 3.9H-25.2Z"/>')
    if not simple:
        plug += (f'<path stroke="{GOLD_DARK}" stroke-width="1" fill="none" '
                 f'd="M-8.6 -7V7M-6.2 -7V7M-3.8 -7V7M-1.4 -7V7"/>'
                 f'<path fill="#fff" opacity=".45" d="M1 -5.6H-10V-3.8H1ZM-10.5 -2.6H-19V-1.5H-10.5Z"/>')
    parts.append(plug + "</g>")

    parts.append(f'<path fill="{GREEN}" d="{body}"/>')
    if not simple:
        # Scales: rows of diamonds that follow the body, darker towards the outside of it.
        rows = 58
        for r in range(1, rows - 1):
            for c in range(-2, 3):
                side = c * .4 + (.2 if r % 2 else 0)
                if abs(side) > .85:
                    continue
                t, long, wide = r / rows, .92 / rows, .185
                color = LIGHT if side < -.1 else DARK
                parts.append(f'<path fill="{color}" opacity="{.30 + .38 * abs(side):.2f}" d="'
                             + shape([at(t - long, side), at(t, side + wide), at(t + long, side), at(t, side - wide)]) + '"/>')

    # The head looks down and out to the right.
    (x0, y0), (x1, y1) = LINE[8], LINE[0]
    turn = math.degrees(math.atan2(y1 - y0, x1 - x0))
    eye = "M10 -8.6A3.1 3.1 0 1 0 10 -2.4A3.1 3.1 0 1 0 10 -8.6Z"
    if simple:
        eye = "M9.5 -9A3.9 3.9 0 1 0 9.5 -1.2A3.9 3.9 0 1 0 9.5 -9Z"
    head = "M-6 -8.7C1 -9.5 4 -13 11 -12.2C18 -11.4 25 -6 25.6 0C25 6 18 11.4 11 12.2C4 13 1 9.5 -6 8.7Z"
    tongue = ("M24 0H31L36 -4M31 0L36 4", 2.6 if simple else 1.7)
    parts.append(f'<g transform="translate({x1:.2f} {y1:.2f}) rotate({turn:.1f})">'
                 f'<path fill="none" stroke="#ff4d2e" stroke-width="{tongue[1]}" stroke-linecap="round" '
                 f'stroke-linejoin="round" d="{tongue[0]}"/>'
                 f'<path fill="{GREEN}" fill-rule="evenodd" d="{head}{eye}"/>')
    if not simple:
        parts.append('<circle cx="10" cy="-5.5" r="3.1" fill="#ffe45c"/>'
                     '<ellipse cx="10.4" cy="-5.5" rx="1" ry="2.7" fill="#101010"/>'
                     f'<path fill="none" stroke="{DARK}" stroke-width="1.1" stroke-linecap="round" d="M12 8.2C17 7 21 4 23.4 1.2"/>'
                     f'<circle cx="21.4" cy="-3.6" r=".8" fill="{DARK}"/>'
                     f'<path fill="{LIGHT}" opacity=".4" d="M0 -7.4C5 -9 7 -11 12 -10.4L10 -9.4C6 -9.4 4 -7 0 -6Z"/>')
    parts.append("</g>")
    return "".join(parts)


def word(text, x, base, size, color):
    """Text as outlines, thickened with a round edge."""
    font = TTFont(APP / "fonts" / "DejaVuSans.ttf")
    glyphs, names = font.getGlyphSet(), font.getBestCmap()
    scale, out = size / font["head"].unitsPerEm, []
    for letter in text:
        pen = SVGPathPen(glyphs)
        glyphs[names[ord(letter)]].draw(pen)
        out.append(f'<path transform="translate({x:.2f} {base}) scale({scale:.5f} {-scale:.5f})" d="{pen.getCommands()}"/>')
        x += glyphs[names[ord(letter)]].width * scale + size * .045
    return (f'<g fill="{color}" stroke="{color}" stroke-width="{size * .062 / scale:.0f}" stroke-linejoin="round">'
            + "".join(out) + "</g>"), x


def svg(inside, x, y, w, h, back=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}" role="img">'
            f"<title>SlangPlayer</title>{back}{inside}</svg>")


def png(drawing, w, h, target):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        page = Path(t) / "page.html"
        page.write_text(f"<style>*{{margin:0}}svg{{display:block;width:{w}px;height:{h}px}}</style>{drawing}", encoding="utf-8")
        # Edge does not make very small windows, so small pictures are cut from a larger one.
        subprocess.run([EDGE, "--headless", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={t}\\edge",
                        "--default-background-color=00000000", f"--window-size={max(w, 600)},{max(h, 600)}",
                        f"--screenshot={t}\\shot.png", page.as_uri()], check=True, capture_output=True, timeout=60)
        cut(Path(t) / "shot.png", w, h, target)


def cut(source, w, h, target):
    """Keep the top left corner of a PNG with 8-bit RGBA."""
    import struct
    import zlib
    raw = source.read_bytes()
    full, _tall, depth, kind = struct.unpack(">IIBB", raw[16:26])
    assert (depth, kind) == (8, 6), "expected see-through pixels"
    at_, data = 8, b""
    while at_ < len(raw):
        n = int.from_bytes(raw[at_:at_ + 4], "big")
        if raw[at_ + 4:at_ + 8] == b"IDAT":
            data += raw[at_ + 8:at_ + 8 + n]
        at_ += n + 12
    data, line, rows, last = zlib.decompress(data), full * 4, [], bytearray(full * 4)
    for y in range(h):
        how, row = data[y * (line + 1)], bytearray(data[y * (line + 1) + 1:(y + 1) * (line + 1)])
        for i in range(line):
            a = row[i - 4] if i >= 4 else 0
            b = last[i]
            c = last[i - 4] if i >= 4 else 0
            if how == 4:
                p = a + b - c
                near = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
            else:
                near = (0, a, b, (a + b) // 2)[how]
            row[i] = (row[i] + near) & 255
        rows.append(b"\0" + bytes(row[:w * 4]))
        last = row

    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                       + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


SNAKE = r'''
      .-""""-.
     /  .--.  \
    (  (    \ o\
     \  `-._ `--'~<
      `-._   `-.
          `-.   \
             )   )
<=|=|=[##---'   /
          `----'
'''

FIGURES = {
    "l": [" _ ", "| |", "| |", "| |", "|_|", "   "],
    "a": ["       ", "  __ _ ", " / _` |", "| (_| |", " \\__,_|", "       "],
    "n": ["       ", " _ __  ", "| '_ \\ ", "| | | |", "|_| |_|", "       "],
    "g": ["       ", "  __ _ ", " / _` |", "| (_| |", " \\__, |", " |___/ "],
    "P": [" ____  ", "|  _ \\ ", "| |_) |", "|  __/ ", "|_|    ", "       "],
    "y": ["       ", " _   _ ", "| | | |", "| |_| |", " \\__, |", " |___/ "],
    "e": ["      ", "  ___ ", " / _ \\", "|  __/", " \\___|", "      "],
    "r": ["      ", " _ __ ", "| '__|", "| |   ", "|_|   ", "      "],
}


def letters(text):
    """The snake with the rest of the name next to it, in plain characters."""
    rows = [""] * 6
    for letter in text:
        fig = FIGURES[letter]
        # Let neighbours share a column where nothing collides.
        share = rows[0] and all(a[-1] == " " or b[0] in (" ", a[-1]) or a[-1] + b[0] in ("\\|", "/|") for a, b in zip(rows, fig))
        rows = [a[:-1] + (b[0] if a[-1] == " " else a[-1]) + b[1:] if share else a + b for a, b in zip(rows, fig)]
    s = SNAKE.strip("\n").split("\n")
    return "\n".join((a.ljust(20) + (rows[n - 2] if 2 <= n < 8 else "")).rstrip() for n, a in enumerate(s)) + "\n"


def main():
    OUT.mkdir(exist_ok=True)
    s = snake()
    for name, color in (("dark", "#f3fff0"), ("light", "#12240e")):     # for that kind of background
        w, end = word("langPlayer", 116, 108, 92, color)
        wide = math.ceil(end + 6)
        drawing = svg(s + w, -12, -6, wide + 12, 142)
        (OUT / f"slangplayer_{name}.svg").write_text(drawing, encoding="utf-8", newline="\n")
        png(drawing, 1200, round(1200 * 142 / (wide + 12)), OUT / f"slangplayer_{name}.png")
    tile = '<rect x="-24" y="-12" width="152" height="152" rx="30" fill="#0b0f0a"/>'
    mark = svg(s, -24, -12, 152, 152, tile)
    (OUT / "slangplayer_icon.svg").write_text(mark, encoding="utf-8", newline="\n")
    png(mark, 512, 512, OUT / "slangplayer_icon.png")
    # In the list of apps it is tiny and themes may paint it in one color, so it is just the shape.
    small = svg(snake(simple=True), -14, -7, 142, 142)
    png(small, 32, 32, APP / "glyph" / "slangplayer.png")
    grid = svg(s, -14, -7, 142, 142)
    png(grid, 128, 128, APP / "grid" / "slangplayer.png")
    (APP / "grid" / "slangplayer_focused.png").write_bytes((APP / "grid" / "slangplayer.png").read_bytes())
    art = letters("langPlayer")
    (APP / "streams" / "logo.txt").write_text(art, encoding="utf-8", newline="\n")
    print(art)


if __name__ == "__main__":
    os.chdir(HERE)
    main()
