"""Draws boxes, text, signs and pictures with SDL2.

The colors are module variables that set_theme() replaces, so read them as gfx.TEXT and so on. Each is (red, green,
blue, solid), all from 0 to 255. What is less solid lets more of what lies behind shine through.
"""

import collections
import ctypes as C
import math

from .pictures import ARGB, RGBA, Pictures, Rect, Surface, bind
from .signs import Signs
from .themes import contrast

W, H = 640, 480

BG = PANEL = LINE = SELECT = SELECT_TEXT = ACCENT = TEXT = SOFT = WARN = VISUAL = MENU = GROOVE = (0, 0, 0, 255)
BLACK, WHITE = (0, 0, 0, 255), (255, 255, 255, 255)
CORNERS = 0
STYLE = "fill"
LOOK = "smooth"
ART = 255                                   # how solid album art is
SHADOW = 0                                  # how dark shadows are

_ink = {}


class Color(C.Structure):
    _fields_ = [(n, C.c_uint8) for n in "rgba"]


# -- colors --------------------------------------------------------------------

def weaker(color, percent):
    """The same color with only so much of its strength."""
    return (*color[:3], color[3] * percent // 100)


def like(color, other):
    """The color, as solid as the other one."""
    return (*color[:3], other[3])


def over(color, under):
    """What is seen of a color that lies on another one."""
    return tuple((a * color[3] + b * (255 - color[3])) // 255 for a, b in zip(color[:3], under)) + (255,)


def ink(wanted, on):
    """The wanted color if text in it can be read on such a surface, or else another one of the theme that can.
    Some themes have lines in the color of their text, or an accent that is nearly that of the selection."""
    key = wanted, on, BG, TEXT, SELECT_TEXT
    if len(_ink) > 500:             # as the editor for themes has always other ones
        _ink.clear()
    if key not in _ink:
        under = over(on, BG)

        def clear(color):
            return contrast(over(color, under), under)
        _ink[key] = next((c for c in (wanted, TEXT, SELECT_TEXT, BG) if clear(c) >= 4.5), None) \
            or max((BLACK, WHITE), key=clear)
    return _ink[key]


def shadow(of):
    """How dark the shadow of something in this color is."""
    return SHADOW * of[3] // 255


def rounded(corner):
    """How round something is that has round corners in every theme, but among large dots."""
    return corner if LOOK == "smooth" else 0


class Gfx:
    def __init__(self, font_folder):
        P, I, S, U8 = C.c_void_p, C.c_int, C.c_char_p, C.c_uint8
        sdl = self.sdl = C.CDLL("libSDL2-2.0.so.0")
        self.pictures = Pictures(sdl)
        ttf = self.ttf = C.CDLL("libSDL2_ttf-2.0.so.0")
        error = self._error = bind(sdl, "SDL_GetError", S)
        init = bind(sdl, "SDL_Init", I, C.c_uint32)
        window = bind(sdl, "SDL_CreateWindow", P, S, I, I, I, I, C.c_uint32)
        renderer = bind(sdl, "SDL_CreateRenderer", P, P, I, C.c_uint32)
        blend = bind(sdl, "SDL_SetRenderDrawBlendMode", I, P, I)
        self._hint = bind(sdl, "SDL_SetHint", I, S, S)
        self._color = bind(sdl, "SDL_SetRenderDrawColor", I, P, U8, U8, U8, U8)
        self._fill = bind(sdl, "SDL_RenderFillRect", I, P, C.POINTER(Rect))
        self._fill_all = bind(sdl, "SDL_RenderFillRects", I, P, P, I)
        self._copy = bind(sdl, "SDL_RenderCopy", I, P, P, C.POINTER(Rect), C.POINTER(Rect))
        self._lines = bind(sdl, "SDL_RenderDrawLines", I, P, P, I)
        self._move = bind(sdl, "SDL_RenderSetViewport", I, P, C.POINTER(Rect))
        self._present = bind(sdl, "SDL_RenderPresent", None, P)
        self._clear = bind(sdl, "SDL_RenderClear", I, P)
        self._on_picture = bind(sdl, "SDL_CreateSoftwareRenderer", P, P)
        self._update = bind(sdl, "SDL_UpdateTexture", I, P, P, P, I)
        self._new_texture = bind(sdl, "SDL_CreateTexture", P, P, C.c_uint32, I, I, I)
        bind(sdl, "SDL_DestroyRenderer", None, P)
        self._read = bind(sdl, "SDL_RenderReadPixels", I, P, P, C.c_uint32, P, I)
        self._to_texture = bind(sdl, "SDL_CreateTextureFromSurface", P, P, P)
        self._query = bind(sdl, "SDL_QueryTexture", I, P, P, P, C.POINTER(I), C.POINTER(I))
        self._tint = bind(sdl, "SDL_SetTextureColorMod", I, P, U8, U8, U8)
        self._fade = bind(sdl, "SDL_SetTextureAlphaMod", I, P, U8)
        self._blend_texture = bind(sdl, "SDL_SetTextureBlendMode", I, P, I)
        self._destroy = bind(sdl, "SDL_DestroyTexture", None, P)
        self._event = bind(sdl, "SDL_PollEvent", I, P)
        self._from_pixels = bind(sdl, "SDL_CreateRGBSurfaceWithFormatFrom", P, P, I, I, I, I, C.c_uint32)
        self._draw_text = bind(ttf, "TTF_RenderUTF8_Blended", P, P, S, Color)
        self._size = bind(ttf, "TTF_SizeUTF8", I, P, S, C.POINTER(I), C.POINTER(I))
        self._has = bind(ttf, "TTF_GlyphIsProvided", I, P, C.c_uint16)
        open_font = bind(ttf, "TTF_OpenFont", P, S, I)

        if init(0x20) != 0 or ttf.TTF_Init() != 0:
            raise RuntimeError(f"SDL did not start: {error()}")
        centre = 0x2FFF0000
        self.window = window(b"SlangPlayer", centre, centre, W, H, 4)
        if not self.window:
            raise RuntimeError(f"no window: {error()}")
        self.r = renderer(self.window, -1, 2 | 4) or renderer(self.window, -1, 1)
        if not self.r:
            raise RuntimeError(f"no renderer: {error()}")
        blend(self.r, 1)
        sdl.SDL_ShowCursor(0)

        def opened(name, sizes):
            return {size: open_font(f"{font_folder}/{name}.ttf".encode(), high) for size, high in sizes.items()}
        self.smooth = opened("DejaVuSans", {s: s for s in (11, 13, 15, 17, 24)})
        if not all(self.smooth.values()):
            raise RuntimeError(f"no font: {error()}")
        # Letters in large dots are ten of those high, and only clear if a dot is a whole number of pixels wide.
        dots = {11: 10, 13: 20, 15: 20, 17: 20, 24: 20}
        self.looks = {"smooth": self.smooth, "arcade": opened("pixels", dots), "dots": opened("dots", dots)}
        self.fonts, self.look = self.smooth, "smooth"
        self.known = {}             # which letters a font in dots has
        self.cache = collections.OrderedDict()
        self.widths = {}
        self.masks = {}
        self.colored = {}           # the color that a mask was last drawn in
        self.back, self.dim = None, 0
        self.small = None           # what lines in large dots are drawn on, or False if there is no such thing
        self._buffer = C.create_string_buffer(128)
        self.signs = Signs(self)

    def set_colors(self, theme):
        """Use the colors, corners and letters of a theme. This is quick, so a part of the screen can have others."""
        c, solid = theme["colors"], theme["opacity"]

        def shade(part, as_solid_as=None):
            return (*c[part], solid.get(as_solid_as or part, 100) * 255 // 100)
        light = contrast(c["background"], (0, 0, 0)) > 9        # then a weaker shadow is enough
        # What a time line or scroll bar runs in. In some themes the color of lines is nearly that of the bar itself.
        apart = min(contrast(c["line"], c["accent"]), contrast(c["line"], c["soft"])) > 2
        globals().update(
            {part.upper(): shade(part) for part in c}, BG=(*c["background"], 255), MENU=shade("background", "menu"),
            GROOVE=shade("line") if apart else weaker(shade("soft"), 35), CORNERS=theme["corners"],
            STYLE=theme["selection"], LOOK=theme["look"],
            ART=solid.get("art", 100) * 255 // 100, SHADOW=(90 if light else 204) * solid.get("shadow", 100) // 100)
        self.look = theme["look"]
        fonts = self.looks[self.look]
        self.fonts = fonts if all(fonts.values()) else self.smooth

    def set_theme(self, theme, blur=0):
        """Use a theme for all, and its picture if there is one, blurred as in decode()."""
        self.set_colors(theme)
        _ink.clear()
        self.forget(self.back)
        # The large dots of the hidden looks must keep their size, or they would not all be alike.
        self.back = self.adopt(theme["image"] and self.pictures.decode(
            theme["image"], W, H, blur, whole=theme["look"] == "smooth"))
        self.dim = theme["dim"] * 255 // 100

    def quit_requested(self):
        """SDL needs its events read, even though the buttons come from elsewhere."""
        wanted = False
        while self._event(self._buffer):
            wanted |= int.from_bytes(self._buffer.raw[:4], "little") == 0x100
        return wanted

    def begin(self, back=None, fade=0):
        """Start a frame on this picture, faded by a percentage, or else on the theme's own."""
        back, dim = (back, fade * 255 // 100) if back else (self.back, self.dim)
        self._color(self.r, *BG)
        self._clear(self.r)
        if back:
            self._fade(back, 255)
            self._copy(self.r, back, None, None)
            self.box(0, 0, W, H, (*BG[:3], dim))

    def end(self):
        if self.look == "arcade":
            # The dark lines between the rows of an old screen.
            if "lines" not in self.masks:
                self.masks["lines"] = self.mask(1, H, b"\x42\0\0" * (H // 3))
            self.stamp(self.masks["lines"], 0, 0, W, H, BLACK)
        self._present(self.r)

    # -- shapes ------------------------------------------------------------

    def box(self, x, y, w, h, color, round=0):
        x, y, w, h = int(x), int(y), int(w), int(h)
        if w <= 0 or h <= 0 or color[3] <= 0:
            return
        r = min(round, w // 2, h // 2)
        self._color(self.r, *color)
        if r < 2:
            self._fill(self.r, C.byref(Rect(x, y, w, h)))
            return
        for part in ((x, y + r, w, h - 2 * r), (x + r, y, w - 2 * r, r), (x + r, y + h - r, w - 2 * r, r)):
            if part[2] > 0 and part[3] > 0:
                self._fill(self.r, C.byref(Rect(*part)))
        self._corners(x, y, w, h, r, r, color)

    def boxes(self, places, color):
        """Many boxes in one color, each as whole numbers (x, y, w, h)."""
        if places and color[3] > 0:
            self._color(self.r, *color)
            self._fill_all(self.r, (Rect * len(places))(*places), len(places))

    def frame(self, x, y, w, h, color, round=0, thick=2):
        """The outline of a box."""
        x, y, w, h = int(x), int(y), int(w), int(h)
        r = min(round, w // 2, h // 2)
        r = r if r >= 2 else 0
        self._color(self.r, *color)
        side, inner = (y + r, h - 2 * r) if r else (y + thick, h - 2 * thick), w - 2 * r
        for part in ((x + r, y, inner, thick), (x + r, y + h - thick, inner, thick),
                     (x, side[0], thick, side[1]), (x + w - thick, side[0], thick, side[1])):
            if part[2] > 0 and part[3] > 0:
                self._fill(self.r, C.byref(Rect(*part)))
        if r:
            self._corners(x, y, w, h, r, min(thick, r), color)

    def _corners(self, x, y, w, h, r, thick, color):
        """The four round corners of a box, or of a frame that is thinner than its corners are round."""
        if (r, thick) not in self.masks:
            dots = bytearray()
            for row in range(2 * r):
                for column in range(2 * r):
                    far = math.hypot(column + .5 - r, row + .5 - r)
                    seen = r + .5 - far
                    if thick < r:
                        seen = min(seen, far - (r - thick) + .5)
                    dots.append(int(255 * max(0, min(1, seen))))
            self.masks[r, thick] = self.mask(2 * r, 2 * r, bytes(dots))
        disc = self.masks[r, thick]
        self._paint(disc, color)
        for right in (0, 1):
            for low in (0, 1):
                self._copy(self.r, disc, C.byref(Rect(right * r, low * r, r, r)),
                           C.byref(Rect(x + right * (w - r), y + low * (h - r), r, r)))

    @staticmethod
    def path(points):
        """The way through these (x, y) points, for lines()."""
        return (C.c_int * (2 * len(points)))(*[int(v) for point in points for v in point])

    def lines(self, path, colors):
        """Draws a path once for each (dx, dy, color), moved by so much."""
        for dx, dy, color in colors:
            self._move(self.r, C.byref(Rect(dx, dy, W, H)))
            self._color(self.r, *color)
            self._lines(self.r, path, len(path) // 2)
        self._move(self.r, None)

    def dotted(self, lines, x, y, columns, rows, dot):
        """Draws lines, each (path, color), in large dots. They are drawn on a small picture, where a path counts in
        dots, and that is then shown larger. Returns False if this SDL cannot do it."""
        if self.small and self.small[0] != (columns, rows):
            _size, r, picture, texture = self.small
            self.sdl.SDL_DestroyRenderer(r)
            self.pictures.discard(picture)
            self.forget(texture)
            self.small = None
        if self.small is None:
            self.small = self._small(columns, rows)
        if not self.small:
            return False
        _size, r, picture, texture = self.small
        self._color(r, 0, 0, 0, 0)
        self._clear(r)
        for path, color in lines:
            self._color(r, *color)
            self._lines(r, path, len(path) // 2)
        self._present(r)
        seen = Surface.from_address(picture)
        self._update(texture, None, seen.pixels, seen.pitch)
        self._copy(self.r, texture, None, C.byref(Rect(x, y, columns * dot, rows * dot)))
        return True

    def _small(self, columns, rows):
        picture = self.pictures.blank(columns, rows)
        r = self._on_picture(picture) if picture else None
        self._hint(b"SDL_RENDER_SCALE_QUALITY", b"0")
        texture = self._new_texture(self.r, ARGB, 1, columns, rows) if r else None
        if texture:
            self._blend_texture(texture, 1)
            return (columns, rows), r, picture, texture
        print(f"no small picture for large dots: {self._error()}", flush=True)
        if r:
            self.sdl.SDL_DestroyRenderer(r)
        self.pictures.discard(picture)
        return False

    def panel(self, x, y, w, h, round=0):
        self.box(x, y, w, h, PANEL, round)

    def mask(self, w, h, dots, sharp=False):
        """A white texture that is as solid as these dots, a byte for each. It gets its color as it is drawn."""
        pixels = bytearray(b"\xff") * (w * h * 4)
        pixels[3::4] = dots
        raw = (C.c_char * len(pixels)).from_buffer(pixels)
        return self.adopt(self._from_pixels(raw, w, h, 32, w * 4, RGBA), sharp)

    def _paint(self, mask, color):
        """Give a mask its color, if it does not have that already from the frame before."""
        if self.colored.get(mask) != color:
            self.colored[mask] = color
            self._tint(mask, *color[:3])
            self._fade(mask, color[3])

    def stamp(self, mask, x, y, w, h, color):
        self._paint(mask, color)
        self._copy(self.r, mask, None, C.byref(Rect(int(x), int(y), int(w), int(h))))

    def shape(self, key, x, y, w, h, color, inside):
        """A shape with soft edges, worked out once. inside(x, y) is its outline."""
        if key not in self.masks:
            steps = [0.125, 0.375, 0.625, 0.875]
            self.masks[key] = self.mask(w, h, bytes(
                sum(inside(px + a, py + b) for a in steps for b in steps) * 255 // 16
                for py in range(h) for px in range(w)))
        self.stamp(self.masks[key], x, y, w, h, color)

    def battery(self, x, y, percent, charging):
        """A battery 30 wide and 14 high."""
        color = WARN if percent <= 15 and not charging else ACCENT if charging else TEXT
        for part in ((0, 0, 27, 2), (0, 12, 27, 2), (0, 2, 2, 10), (25, 2, 2, 10), (27, 4, 3, 6)):
            self.box(x + part[0], y + part[1], part[2], part[3], color)
        self.box(x + 4, y + 4, max(1, 19 * percent // 100), 6, color)
        if charging:
            bolt = [(6, 0), (1, 8), (5, 8), (3, 14), (10, 5), (6, 5), (8, 0)]
            wide = [(px + (1.6 if px > 5 else -1.6), py) for px, py in bolt]
            self.shape("bolt edge", x + 6, y - 1, 14, 16, BG, lambda px, py: _in_polygon(px - 2, py - 1, wide))
            self.shape("bolt", x + 6, y - 1, 14, 16, color, lambda px, py: _in_polygon(px - 2, py - 1, bolt))

    def wifi(self, x, y, percent):
        """A Wi-Fi fan 22 wide and 16 high. percent is 0 when not connected."""
        level = 0 if not percent else 1 if percent < 30 else 2 if percent < 50 else 3 if percent < 75 else 4
        faint = weaker(SOFT, 31)
        if self.look != "smooth":
            self.signs.wifi(x, y, level, TEXT, faint if level else WARN)
            return
        for n, (near, far) in enumerate(((0, 2.4), (4.6, 6.8), (9, 11.2), (13.2, 15.4)), 1):
            def part(px, py, near=near, far=far):
                dx, dy = px - 11, 14.6 - py
                d = math.hypot(dx, dy)
                return near <= d <= far and (near == 0 or dy >= abs(dx) * 0.98)
            self.shape(f"wifi {n}", x, y, 22, 17, TEXT if n <= level else faint, part)
        if not level:
            self.shape("wifi off", x, y, 22, 17, WARN, lambda px, py: abs((px - 3) - (py - 1)) < 1.6 and 1 <= py <= 16)

    def bluetooth(self, x, y):
        """The Bluetooth sign with a dot at each side, for connected, 16 wide and 20 high. muOS has the same one."""
        if self.look != "smooth":
            self.signs.bluetooth(x + 1, y - 1, TEXT)
            return
        points = [(1.7, 5.6), (14.3, 14.4), (8, 18.8), (8, 1.2), (14.3, 5.6), (1.7, 14.4)]

        def inside(px, py):
            if math.hypot(abs(px - 8) - 6.3, py - 10) <= 1.6:
                return True
            for (ax, ay), (bx, by) in zip(points, points[1:]):
                dx, dy = bx - ax, by - ay
                part = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
                if math.hypot(px - ax - part * dx, py - ay - part * dy) <= 1.13:
                    return True
            return False
        self.shape("bluetooth", x, y, 16, 20, TEXT, inside)

    # -- pictures ----------------------------------------------------------

    def snapshot(self, blur):
        """What was drawn since begin(), out of focus, as a texture. None if this screen cannot be read."""
        picture = self.pictures.blank(W, H)
        if not picture:
            return None
        seen = Surface.from_address(picture)
        if self._read(self.r, None, ARGB, seen.pixels, seen.pitch) != 0:
            print(f"no snapshot: {self._error()}", flush=True)
            self.pictures.discard(picture)
            return None
        texture = self.adopt(self.pictures.soft(picture, blur))
        if texture:
            self._blend_texture(texture, 0)
        return texture

    def texture(self, picture, sharp=False):
        """What a picture is drawn with. Main thread only. The dots of a sharp one stay squares when drawn larger."""
        self._hint(b"SDL_RENDER_SCALE_QUALITY", b"0" if sharp else b"1")
        texture = self._to_texture(self.r, picture) if picture else None
        if texture:
            self.colored.pop(texture, None)     # another one may have had this address before
            self._blend_texture(texture, 1)
        return texture

    def adopt(self, picture, sharp=False):
        """The same, but the picture itself is gone then."""
        texture = self.texture(picture, sharp)
        self.pictures.discard(picture)
        return texture

    def forget(self, texture):
        if texture:
            self._destroy(texture)

    def picture_in(self, texture, room, place, size):
        """Draw a picture at a place in a part of the screen, (x, y, w, h). What goes beyond that part is cut off."""
        self._fade(texture, 255)
        self._move(self.r, C.byref(Rect(*room)))
        self._copy(self.r, texture, None, C.byref(Rect(*(round(n) for n in (*place, *size)))))
        self._move(self.r, None)

    def picture(self, texture, x, y, w, h, solid=255):
        self._fade(texture, solid)
        self._copy(self.r, texture, None, C.byref(Rect(int(x), int(y), int(w), int(h))))

    # -- text --------------------------------------------------------------

    def _font(self, text, size):
        """The font of this look, or the smooth one if that is missing a letter."""
        font = self.fonts[size]
        if self.fonts is not self.smooth:
            for letter in text:
                if (self.look, letter) not in self.known:
                    self.known[self.look, letter] = ord(letter) < 0x10000 and self._has(font, ord(letter)) != 0
                if not self.known[self.look, letter]:
                    return self.smooth[max(15, min(17, size))]
        return font

    def width(self, text, size):
        key = (self.look, text, size)
        if key not in self.widths:
            if len(self.widths) > 2000:
                self.widths.clear()
            w = C.c_int()
            self._size(self._font(text, size), text.encode("utf-8", "replace"), C.byref(w), None)
            self.widths[key] = w.value
        return self.widths[key]

    def fit(self, text, size, room, keep_end=False):
        """Shorten text to a width, keeping its start or its end."""
        text = clean(text)
        if self.width(text, size) <= room:
            return text
        low, high = 0, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            part = "…" + text[-mid:] if keep_end else text[:mid] + "…"
            if self.width(part, size) <= room:
                low = mid
            else:
                high = mid - 1
        if keep_end:
            return "…" + (text[-low:] if low else "")
        return text[:low].rstrip() + "…"

    def wrap(self, text, size, room, lines):
        out, words = [], clean(text).split()
        while words and len(out) < lines - 1:
            n = 1
            while n < len(words) and self.width(" ".join(words[:n + 1]), size) <= room:
                n += 1
            if n == 1 and self.width(words[0], size) > room:
                break
            out.append(" ".join(words[:n]))
            words = words[n:]
        if words:
            out.append(self.fit(" ".join(words), size, room))
        return out

    def text(self, text, x, y, size=17, color=None, align="left", room=0):
        """Draw text with y at its vertical middle. Returns its width."""
        text = self.fit(text, size, room) if room else clean(text)
        if not text:
            return 0
        key = (self.look, text, size)
        if key in self.cache:
            self.cache.move_to_end(key)
        else:
            surface = self._draw_text(self._font(text, size), text.encode("utf-8", "replace"), Color(*WHITE))
            texture = self.adopt(surface)
            if not texture:
                return 0
            w, h = C.c_int(), C.c_int()
            self._query(texture, None, None, C.byref(w), C.byref(h))
            self.cache[key] = (texture, w.value, h.value)
            if len(self.cache) > 250:
                self._destroy(self.cache.popitem(last=False)[1][0])
        texture, w, h = self.cache[key]
        x -= {"left": 0, "centre": w // 2, "right": w}[align]
        self.stamp(texture, x, y - h // 2, w, h, color or TEXT)
        return w

    def close(self):
        self.ttf.TTF_Quit()
        self.sdl.SDL_Quit()


def clean(text):
    return text if text.isprintable() else "".join(c if c.isprintable() else " " for c in text)


def _in_polygon(x, y, points):
    inside, (ax, ay) = False, points[-1]
    for bx, by in points:
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
        ax, ay = bx, by
    return inside
