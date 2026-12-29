"""Opens pictures and makes them ready: the right way up, cut to fit, out of focus, in large dots, or as files."""

import array
import ctypes as C
import math
import os
import tempfile
import zlib

RGBA, ARGB = 0x16762004, 0x16362004         # SDL's names for the two pixel layouts
MAX_PIXELS = 25_000_000
SIDE, LONG = 1280, 2560             # the most that the shorter and the longer side of a picture in a theme can have
ROOM = 2_600_000                    # bytes for that picture, as a theme file has at most 4 MB and is a third longer
FINE = 1_000_000                    # one below that is left as it is
SCREEN = 554                        # the side of a square with as many dots as a screen of 640 by 480
FAR, NEAR = 20, 1.6                 # how far out of focus a picture can be on it, and one that is made small for that
# How much brighter each dot of a square of 4 by 4 must be to be lit. Together they look like shades.
SHADES = (0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)
# What makes a photo upright, by the number that a camera gave it for how it was held: whether its columns become its
# rows, whether the last one of them comes first, and whether each of them is turned around.
TURNS = {2: (False, False, True), 3: (False, True, True), 4: (False, True, False), 5: (True, False, False),
         6: (True, False, True), 7: (True, True, True), 8: (True, True, False)}


class Rect(C.Structure):
    _fields_ = [(n, C.c_int) for n in "xywh"]


class Surface(C.Structure):
    _fields_ = [("flags", C.c_uint32), ("format", C.c_void_p), ("w", C.c_int), ("h", C.c_int),
                ("pitch", C.c_int), ("pixels", C.c_void_p)]


def bind(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = result, args
    return f


def _parts(raw):
    """The parts of a JPEG before its picture, as (kind, where it begins, how long it is)."""
    at = 2
    while raw[:2] == b"\xff\xd8" and at + 9 < len(raw) and raw[at] == 0xFF:
        kind, size = raw[at + 1], int.from_bytes(raw[at + 2:at + 4], "big")
        if kind == 0xFF:
            at += 1
            continue
        yield kind, at + 4, size - 2
        at += 2 + size


def picture_size(raw):
    """Width and height from the start of a JPEG or PNG, or None for other kinds."""
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")
    for kind, at, _size in _parts(raw):
        if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(raw[at + 3:at + 5], "big"), int.from_bytes(raw[at + 1:at + 3], "big")
    return None


def held(raw):
    """How the camera was held, as a number from 1 to 8. 1 is upright."""
    for kind, at, size in _parts(raw):
        if kind == 0xE1 and raw[at:at + 6] == b"Exif\0\0":
            notes = raw[at + 6:at + size]
            order = "little" if notes[:2] == b"II" else "big"

            def number(at, size):
                return int.from_bytes(notes[at:at + size], order)
            first = number(4, 4)
            for entry in range(first + 2, first + 2 + 12 * number(first, 2), 12):
                if number(entry, 2) == 0x112:
                    return number(entry + 8, 2)
    return 1


def _smeared(rows, parts):
    """Mixes each dot of a picture with those around it. parts tells how much there is of itself, of the ones beside it,
    and so on, together 256. Each row is made one long number, with room for sums between its bytes, as adding up such
    numbers takes much less time than going from dot to dot."""
    reach, long, last = len(parts) - 1, len(rows[0]), len(rows) - 1
    half, mask = (int.from_bytes(one * (long + reach * 8), "little") for one in (b"\x80\0", b"\xff\0"))
    mask >>= reach * 128
    numbers = []
    for row in rows:
        wide = bytearray((long + reach * 8) * 2)
        wide[::2] = row[:4] * reach + row + row[-4:] * reach        # the first and last dot go on beyond the edges
        number = int.from_bytes(wide, "little")
        total = number * parts[0] + half
        for n, part in enumerate(parts[1:], 1):
            total += ((number << n * 64) + (number >> n * 64)) * part
        numbers.append(total >> reach * 64 + 8 & mask)
    for y, number in enumerate(numbers):
        total = number * parts[0] + half
        for n, part in enumerate(parts[1:], 1):
            total += (numbers[max(0, y - n)] + numbers[min(last, y + n)]) * part
        yield (total >> 8 & mask).to_bytes(long * 2, "little")[::2]


def brightness(color):
    """From 0 to 255."""
    r, g, b = color
    return (r * 3 + g * 6 + b) // 10


class Pictures:
    """A picture here is a surface of SDL. It is gone once a texture was made of it, or with discard(). All of this is
    safe on any thread."""

    def __init__(self, sdl):
        P, I, S, U = C.c_void_p, C.c_int, C.c_char_p, C.c_uint32
        self.discard = bind(sdl, "SDL_FreeSurface", None, P)
        self._memory = bind(sdl, "SDL_RWFromConstMem", P, P, I)
        self._new = bind(sdl, "SDL_CreateRGBSurfaceWithFormat", P, U, I, I, I, U)
        self._convert = bind(sdl, "SDL_ConvertSurfaceFormat", P, P, U, U)
        self._fill = bind(sdl, "SDL_FillRect", I, P, P, U)
        self._lay = bind(sdl, "SDL_UpperBlit", I, P, P, P, C.POINTER(Rect))
        try:
            self._stretch = bind(sdl, "SDL_SoftStretchLinear", I, P, C.POINTER(Rect), P, C.POINTER(Rect))
        except AttributeError:      # older SDL2
            self._stretch = bind(sdl, "SDL_UpperBlitScaled", I, P, C.POINTER(Rect), P, C.POINTER(Rect))
        self.work, self._save = False, None
        try:
            image = C.CDLL("libSDL2_image-2.0.so.0")
            image.IMG_Init(1 | 2 | 8)       # JPEG, PNG, WebP
            self._load = bind(image, "IMG_Load_RW", P, P, I)
            self.work = True
            self._save = bind(image, "IMG_SaveJPG", I, P, S, I)
        except (OSError, AttributeError) as e:
            print(f"pictures: {e}", flush=True)

    # -- opening -----------------------------------------------------------

    def open(self, raw, least):
        """A picture file the right way up, or None. One that has to be turned may be made smaller before, but no side
        gets shorter than least."""
        size = picture_size(raw)
        if not self.work or size and size[0] * size[1] > MAX_PIXELS:
            return None
        loaded = self._load(self._memory(raw, len(raw)), 1)
        if not loaded:
            return None
        picture = self._convert(loaded, ARGB, 0)
        self.discard(loaded)
        turn = TURNS.get(held(raw))
        if picture and turn:
            w, h = self.size(picture)
            while picture and min(w, h) >= least * 2:
                w, h = w // 2, h // 2
                picture = self._resized(picture, None, w, h)
            picture = picture and self._turned(picture, *turn)
        return picture

    def decode(self, raw, w, h, blur=0, round=0, whole=True):
        """Open a picture file at this size, cut to fit.

        blur is how many times to halve the picture before it is stretched back out, and round how round its corners
        are. If it need not be whole, a larger picture is not made smaller, so only its middle is seen.
        """
        picture = self.open(raw, max(w, h))
        if not picture:
            return None
        wide, high = self.size(picture)
        cut_w, cut_h = min(wide, max(1, high * w // h)), min(high, max(1, wide * h // w))
        if not whole and wide >= w and high >= h:
            cut_w, cut_h = w, h
        if (wide, high) != (w, h):
            picture = self._resized(picture, Rect((wide - cut_w) // 2, (high - cut_h) // 2, cut_w, cut_h), w, h)
        picture = self.soft(picture, blur)
        if picture and round >= 2:
            self._round(picture, round)
        return picture

    @staticmethod
    def size(picture):
        seen = Surface.from_address(picture)
        return seen.w, seen.h

    @staticmethod
    def dots(picture):
        """Its bytes, which are blue, green, red and how solid it is for each dot, and how many there are in a row."""
        seen = Surface.from_address(picture)
        return (C.c_uint8 * (seen.pitch * seen.h)).from_address(seen.pixels), seen.pitch

    def blank(self, w, h):
        return self._new(0, w, h, 32, ARGB)

    # -- changing ----------------------------------------------------------

    def cut(self, picture, part, w, h):
        """A new picture of a part of another one, or of all of it, at this size."""
        made, part = None, part or Rect(0, 0, *self.size(picture))
        while True:
            # Halving first keeps every dot's share, so large covers do not look gritty.
            to = (max(w, part.w // 2), max(h, part.h // 2)) if part.w > w and part.h > h else (w, h)
            new = self.blank(*to)
            if new:
                self._stretch(made or picture, C.byref(part), new, None)
            self.discard(made)
            if not new or to == (w, h):
                return new
            made, part = new, Rect(0, 0, *to)

    def _resized(self, picture, part, w, h):
        """The same, but the old picture is gone."""
        new = self.cut(picture, part, w, h)
        self.discard(picture)
        return new

    def _turned(self, picture, columns, last_first, around):
        rows, every = [array.array("I", row) for row in self._rows(picture)], array.array("I")
        for row in rows:
            every += row
        lines = [every[x::len(rows[0])] for x in range(len(rows[0]))] if columns else rows
        new = self.blank(len(lines[0]), len(lines))
        if new:
            self._fill_in(new, ((line[::-1] if around else line).tobytes()
                                for line in (lines[::-1] if last_first else lines)))
        self.discard(picture)
        return new

    @staticmethod
    def _rows(picture):
        """The bytes of each row of dots."""
        seen = Surface.from_address(picture)
        return [C.string_at(seen.pixels + y * seen.pitch, seen.w * 4) for y in range(seen.h)]

    @staticmethod
    def _fill_in(picture, rows):
        """Give a picture other dots, as many as it has."""
        seen = Surface.from_address(picture)
        for y, row in enumerate(rows):
            C.memmove(seen.pixels + y * seen.pitch, row, seen.w * 4)

    def soft(self, picture, halvings):
        """The picture out of focus. Stretching it back in the same small steps is what makes it smooth."""
        if picture and halvings:
            w, h = self.size(picture)
            steps = [(max(2, w >> n), max(2, h >> n)) for n in range(halvings + 1)]
            for to in steps[1:] + steps[-2::-1]:
                picture = picture and self._resized(picture, None, *to)
        return picture

    def blurred(self, picture, percent):
        """A new picture that is out of focus, by a percentage of what still leaves some shapes in it. Nothing small is
        left in it, so a small one shows as much. The Theme Maker and SlangPlayer for Android make it look the same."""
        w, h = self.size(picture)
        far, side = FAR * (percent / 100) ** 2.5, math.sqrt(w * h)
        if far < .3:
            return self.cut(picture, None, w, h)
        small = min(side, SCREEN, SCREEN * NEAR / far)
        picture = self.cut(picture, None, max(1, round(w * small / side)), max(1, round(h * small / side)))
        if picture:
            spread = far * small / SCREEN
            bell = [math.exp(-n * n / (2 * spread * spread)) for n in range(math.ceil(spread * 3) + 1)]
            parts = [round(256 * part / (2 * sum(bell) - 1)) for part in bell]
            parts[0] = 256 - 2 * sum(parts[1:])
            self._fill_in(picture, _smeared(self._rows(picture), parts))
        return picture

    def framed(self, picture, place, size, w, h, color):
        """What is seen on a screen of w by h if the picture lies at that place of it and has that size there, with a
        color behind it."""
        ways = []
        for own, at, side, room in zip(self.size(picture), place, size, (w, h)):
            by = side / own
            first, last = max(0, int(-at / by)), min(own, math.ceil((room - at) / by))
            start = round(at + first * by)
            ways.append((first, last - first, start, max(1, round(at + last * by) - start)))
        (left, wide, x, to_w), (top, high, y, to_h) = ways
        return self._laid(self.cut(picture, Rect(left, top, wide, high), to_w, to_h), x, y, w, h, color)

    def _laid(self, picture, x, y, w, h, color):
        """A new picture of w by h, which is all in one color but for the old one on it."""
        new = picture and self.blank(w, h)
        if new:
            self._fill(new, None, 0xFF000000 | int.from_bytes(bytes(color[:3]), "big"))
            self._lay(picture, None, new, C.byref(Rect(x, y, 0, 0)))
        self.discard(picture)
        return new

    def _round(self, picture, r):
        (w, h), (dots, row) = self.size(picture), self.dots(picture)
        for y in range(r):
            for x in range(r):
                seen = r + .5 - math.hypot(r - x - .5, r - y - .5)
                if seen < 1:
                    for px, py in ((x, y), (w - 1 - x, y), (x, h - 1 - y), (w - 1 - x, h - 1 - y)):
                        dots[py * row + px * 4 + 3] = int(dots[py * row + px * 4 + 3] * max(0, seen))

    def in_dots(self, raw, side, look, color, behind=None):
        """A square picture of few large dots: in the colors of old machines, or only in that of the text. Then there is
        nothing between the dark dots, or the color behind."""
        picture = self.decode(raw, side, side)
        if picture:
            dots, row = self.dots(picture)
            if look == "dots":
                dark, light = bytes((*color[::-1], 255)), bytes((*(behind or color)[::-1], 255 if behind else 0))
                if behind and brightness(color) > brightness(behind):
                    dark, light = light, dark
            low, span = self._contrast(dots, row, side) if behind else (0, 255)
            for y in range(side):
                for x in range(side):
                    at, shade = y * row + x * 4, SHADES[y % 4 * 4 + x % 4]
                    b, g, r, solid = dots[at:at + 4]
                    if look == "dots":
                        seen = (brightness((r, g, b)) - low) * 255 // span
                        dots[at:at + 4] = dark if seen < shade * 14 + 24 else light
                    else:
                        dots[at:at + 4] = bytes((
                            (b * 3 + shade * 16) // 255 * 85, (g * 7 + shade * 16) // 255 * 255 // 7,
                            (r * 7 + shade * 16) // 255 * 255 // 7, solid))
        return picture

    @staticmethod
    def _contrast(dots, row, side):
        """The darkest shade of a picture and how many there are up to its brightest, but for a few dots. With only two
        colors, little would be seen of a dark cover. One that is nearly plain stays so."""
        shades = sorted(brightness(dots[y * row + x * 4:y * row + x * 4 + 3][::-1])
                        for y in range(side) for x in range(side))
        few = len(shades) // 33
        low, high = shades[few], shades[-1 - few]
        return (low, high - low) if high - low >= 60 else (0, 255)

    # -- files -------------------------------------------------------------

    def packed(self, raw, color):
        """A picture file that is small enough to be part of a theme, or None if it cannot be opened. What is
        transparent in it gets the color behind it, unless the file can stay as it is."""
        picture = self.open(raw, SIDE)
        if not picture:
            return None
        w, h = self.size(picture)
        by = min(1, SIDE / min(w, h), LONG / max(w, h))
        if by == 1 and len(raw) <= FINE and picture_size(raw) == (w, h) and held(raw) == 1:
            self.discard(picture)
            return raw
        to = max(1, round(w * by)), max(1, round(h * by))
        return self.file(self._laid(self._resized(picture, None, *to), 0, 0, *to, color), 85)

    def file(self, picture, quality):
        """The contents of a file with this picture, which is gone then. That is a JPEG, or a small PNG if this SDL
        cannot make one."""
        raw = None
        for less in (0, 20, 45):
            if picture and not raw:
                raw = self._jpeg(picture, quality - less)
                raw = raw if raw and len(raw) <= ROOM else None
        if picture and not raw:
            w, h = self.size(picture)
            by = min(1, 480 / min(w, h))
            picture = self._resized(picture, None, max(1, round(w * by)), max(1, round(h * by)))
            raw = picture and self._png(picture)
        self.discard(picture)
        return raw

    def _jpeg(self, picture, quality):
        if not self._save:
            return None
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "picture.jpg")
                if self._save(picture, path.encode(), quality) != 0:
                    return None
                with open(path, "rb") as f:
                    return f.read()
        except OSError as e:
            print(f"pictures: {e}", flush=True)
            return None

    def _png(self, picture):
        w, h = self.size(picture)
        raw, colors = b"".join(self._rows(picture)), bytearray(w * h * 3)
        for n in range(3):
            colors[n::3] = raw[2 - n::4]

        def part(kind, data):
            return len(data).to_bytes(4, "big") + kind + data + zlib.crc32(kind + data).to_bytes(4, "big")
        head = w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes((8, 2, 0, 0, 0))
        rows = b"".join(b"\0" + colors[y * w * 3:(y + 1) * w * 3] for y in range(h))
        return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", head) + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b"")
