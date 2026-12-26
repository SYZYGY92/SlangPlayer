"""Draws boxes, text, glyphs and pictures with SDL2.

The colors are module variables that set_theme() replaces, so read them as gfx.TEXT and so on.
"""

import collections
import ctypes as C
import math

W, H = 640, 480

BG = PANEL = LINE = SELECT = SELECT_TEXT = ACCENT = TEXT = SOFT = WARN = (0, 0, 0)
CORNERS = 0
STYLE = "fill"
PANEL_ALPHA = 255

RGBA, ARGB = 0x16762004, 0x16362004         # SDL's names for the two pixel layouts
MAX_PIXELS = 25_000_000


class Color(C.Structure):
    _fields_ = [(n, C.c_uint8) for n in "rgba"]


class Rect(C.Structure):
    _fields_ = [(n, C.c_int) for n in "xywh"]


class Surface(C.Structure):
    _fields_ = [("flags", C.c_uint32), ("format", C.c_void_p), ("w", C.c_int), ("h", C.c_int)]


def _bind(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = result, args
    return f


def picture_size(raw):
    """Width and height from the start of a JPEG or PNG, or None for other kinds."""
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")
    if raw[:2] == b"\xff\xd8":
        at = 2
        while at + 9 < len(raw) and raw[at] == 0xFF:
            kind = raw[at + 1]
            if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
                return int.from_bytes(raw[at + 7:at + 9], "big"), int.from_bytes(raw[at + 5:at + 7], "big")
            at += 1 if kind == 0xFF else 2 + int.from_bytes(raw[at + 2:at + 4], "big")
    return None


class Gfx:
    def __init__(self, font_path):
        P, I, S, U8 = C.c_void_p, C.c_int, C.c_char_p, C.c_uint8
        sdl = self.sdl = C.CDLL("libSDL2-2.0.so.0")
        ttf = self.ttf = C.CDLL("libSDL2_ttf-2.0.so.0")
        error = self._error = _bind(sdl, "SDL_GetError", S)
        init = _bind(sdl, "SDL_Init", I, C.c_uint32)
        window = _bind(sdl, "SDL_CreateWindow", P, S, I, I, I, I, C.c_uint32)
        renderer = _bind(sdl, "SDL_CreateRenderer", P, P, I, C.c_uint32)
        blend = _bind(sdl, "SDL_SetRenderDrawBlendMode", I, P, I)
        self._color = _bind(sdl, "SDL_SetRenderDrawColor", I, P, U8, U8, U8, U8)
        self._fill = _bind(sdl, "SDL_RenderFillRect", I, P, C.POINTER(Rect))
        self._copy = _bind(sdl, "SDL_RenderCopy", I, P, P, C.POINTER(Rect), C.POINTER(Rect))
        self._lines = _bind(sdl, "SDL_RenderDrawLines", I, P, P, I)
        self._present = _bind(sdl, "SDL_RenderPresent", None, P)
        self._clear = _bind(sdl, "SDL_RenderClear", I, P)
        self._texture = _bind(sdl, "SDL_CreateTextureFromSurface", P, P, P)
        self._query = _bind(sdl, "SDL_QueryTexture", I, P, P, P, C.POINTER(I), C.POINTER(I))
        self._tint = _bind(sdl, "SDL_SetTextureColorMod", I, P, U8, U8, U8)
        self._fade = _bind(sdl, "SDL_SetTextureAlphaMod", I, P, U8)
        self._blend_texture = _bind(sdl, "SDL_SetTextureBlendMode", I, P, I)
        self._free = _bind(sdl, "SDL_FreeSurface", None, P)
        self._destroy = _bind(sdl, "SDL_DestroyTexture", None, P)
        self._event = _bind(sdl, "SDL_PollEvent", I, P)
        self._from_pixels = _bind(sdl, "SDL_CreateRGBSurfaceWithFormatFrom", P, P, I, I, I, I, C.c_uint32)
        self._new_surface = _bind(sdl, "SDL_CreateRGBSurfaceWithFormat", P, C.c_uint32, I, I, I, C.c_uint32)
        self._convert = _bind(sdl, "SDL_ConvertSurfaceFormat", P, P, C.c_uint32, C.c_uint32)
        self._memory = _bind(sdl, "SDL_RWFromConstMem", P, P, I)
        try:
            self._shrink = _bind(sdl, "SDL_SoftStretchLinear", I, P, C.POINTER(Rect), P, C.POINTER(Rect))
        except AttributeError:      # older SDL2
            self._shrink = _bind(sdl, "SDL_UpperBlitScaled", I, P, C.POINTER(Rect), P, C.POINTER(Rect))
        self._draw_text = _bind(ttf, "TTF_RenderUTF8_Blended", P, P, S, Color)
        self._size = _bind(ttf, "TTF_SizeUTF8", I, P, S, C.POINTER(I), C.POINTER(I))
        open_font = _bind(ttf, "TTF_OpenFont", P, S, I)

        if init(0x20) != 0 or ttf.TTF_Init() != 0:
            raise RuntimeError(f"SDL did not start: {error()}")
        try:
            image = C.CDLL("libSDL2_image-2.0.so.0")
            image.IMG_Init(1 | 2 | 8)       # JPEG, PNG, WebP
            self._load = _bind(image, "IMG_Load_RW", P, P, I)
            self.images = True
        except (OSError, AttributeError) as e:
            print(f"no pictures: {e}", flush=True)
            self.images = False
        centre = 0x2FFF0000
        self.window = window(b"SlangPlayer", centre, centre, W, H, 4)
        if not self.window:
            raise RuntimeError(f"no window: {error()}")
        self.r = renderer(self.window, -1, 2 | 4) or renderer(self.window, -1, 1)
        if not self.r:
            raise RuntimeError(f"no renderer: {error()}")
        blend(self.r, 1)
        sdl.SDL_ShowCursor(0)
        self.fonts = {s: open_font(font_path.encode(), s) for s in (13, 15, 17, 24)}
        if not all(self.fonts.values()):
            raise RuntimeError(f"no font: {error()}")
        self.cache = collections.OrderedDict()
        self.widths = {}
        self.masks = {}
        self.back, self.dim = None, 0
        self._buffer = C.create_string_buffer(128)

    def set_theme(self, theme, blur=0):
        """Use these colors, and the picture if there is one, blurred as in decode()."""
        c = theme["colors"]
        globals().update(
            BG=c["background"], PANEL=c["panel"], LINE=c["line"], SELECT=c["select"],
            SELECT_TEXT=c["select_text"], ACCENT=c["accent"], TEXT=c["text"], SOFT=c["soft"],
            WARN=c["warn"], CORNERS=theme["corners"], STYLE=theme["selection"],
            PANEL_ALPHA=theme["panel_opacity"] * 255 // 100)
        self.forget(self.back)
        picture = self.decode(theme["image"], W, H, blur) if theme["image"] else None
        self.back = self.adopt(picture) if picture else None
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
        self._color(self.r, *BG, 255)
        self._clear(self.r)
        if back:
            self._copy(self.r, back, None, None)
            self.box(0, 0, W, H, BG, dim)

    def end(self):
        self._present(self.r)

    # -- shapes ------------------------------------------------------------

    def box(self, x, y, w, h, color, alpha=255, round=0):
        x, y, w, h = int(x), int(y), int(w), int(h)
        if w <= 0 or h <= 0 or alpha <= 0:
            return
        r = min(round, w // 2, h // 2)
        self._color(self.r, *color, alpha)
        if r < 2:
            self._fill(self.r, C.byref(Rect(x, y, w, h)))
            return
        for part in ((x, y + r, w, h - 2 * r), (x + r, y, w - 2 * r, r),
                     (x + r, y + h - r, w - 2 * r, r)):
            if part[2] > 0 and part[3] > 0:
                self._fill(self.r, C.byref(Rect(*part)))
        disc = self._mask(("disc", r), 2 * r, 2 * r,
                          lambda px, py: (px - r) ** 2 + (py - r) ** 2 <= r * r)
        self._tint(disc, *color)
        self._fade(disc, alpha)
        for right in (0, 1):
            for low in (0, 1):
                self._copy(self.r, disc, C.byref(Rect(right * r, low * r, r, r)),
                           C.byref(Rect(x + right * (w - r), y + low * (h - r), r, r)))

    def line(self, points, color, alpha=255, thick=2):
        """A line through these (x, y) points."""
        self._color(self.r, *color, alpha)
        for lower in range(thick):
            flat = (C.c_int * (2 * len(points)))(*[
                int(v) for x, y in points for v in (x, y + lower)])
            self._lines(self.r, flat, len(points))

    def panel(self, x, y, w, h, round=0):
        self.box(x, y, w, h, PANEL, PANEL_ALPHA, round)

    def _mask(self, key, w, h, inside):
        """A white shape with soft edges, made once and then tinted. inside(x, y) is its outline."""
        if key not in self.masks:
            steps = [0.125, 0.375, 0.625, 0.875]
            pixels = bytearray()
            for y in range(h):
                for x in range(w):
                    hits = sum(inside(x + a, y + b) for a in steps for b in steps)
                    pixels += b"\xff\xff\xff" + bytes([hits * 255 // 16])
            raw = (C.c_char * len(pixels)).from_buffer(pixels)
            surface = self._from_pixels(raw, w, h, 32, w * 4, RGBA)
            self.masks[key] = self.adopt(surface)
        return self.masks[key]

    def glyph(self, key, x, y, w, h, color, inside, alpha=255):
        texture = self._mask((key, w, h), w, h, inside)
        self._tint(texture, *color)
        self._fade(texture, alpha)
        self._copy(self.r, texture, None, C.byref(Rect(int(x), int(y), w, h)))

    def battery(self, x, y, percent, charging):
        """A battery 30 wide and 14 high."""
        color = WARN if percent <= 15 and not charging else ACCENT if charging else TEXT
        for part in ((0, 0, 27, 2), (0, 12, 27, 2), (0, 2, 2, 10), (25, 2, 2, 10), (27, 4, 3, 6)):
            self.box(x + part[0], y + part[1], part[2], part[3], color)
        self.box(x + 4, y + 4, max(1, 19 * percent // 100), 6, color)
        if charging:
            bolt = [(6, 0), (1, 8), (5, 8), (3, 14), (10, 5), (6, 5), (8, 0)]
            wide = [(px + (1.6 if px > 5 else -1.6), py) for px, py in bolt]
            self.glyph("bolt edge", x + 6, y - 1, 14, 16, BG,
                       lambda px, py: _in_polygon(px - 2, py - 1, wide))
            self.glyph("bolt", x + 6, y - 1, 14, 16, color,
                       lambda px, py: _in_polygon(px - 2, py - 1, bolt))

    def wifi(self, x, y, percent):
        """A Wi-Fi fan 22 wide and 16 high. percent is 0 when not connected."""
        level = 0 if not percent else 1 if percent < 30 else 2 if percent < 50 else \
            3 if percent < 75 else 4
        for n, (near, far) in enumerate(((0, 2.4), (4.6, 6.8), (9, 11.2), (13.2, 15.4)), 1):
            def part(px, py, near=near, far=far):
                dx, dy = px - 11, 14.6 - py
                d = math.hypot(dx, dy)
                return near <= d <= far and (near == 0 or dy >= abs(dx) * 0.98)
            on = n <= level
            self.glyph(f"wifi {n}", x, y, 22, 17, TEXT if on else SOFT, part, 255 if on else 80)
        if not level:
            self.glyph("wifi off", x, y, 22, 17, WARN,
                       lambda px, py: abs((px - 3) - (py - 1)) < 1.6 and 1 <= py <= 16)

    # -- pictures ----------------------------------------------------------

    def decode(self, raw, w, h, blur=0):
        """Turn a picture file into a surface of this size, cut to fit. Safe on any thread.

        blur is how many times to halve the picture before it is stretched back out.
        """
        size = picture_size(raw)
        if not self.images or size and size[0] * size[1] > MAX_PIXELS:
            return None
        loaded = self._load(self._memory(raw, len(raw)), 1)
        if not loaded:
            return None
        picture = self._convert(loaded, ARGB, 0)
        self._free(loaded)
        if not picture:
            return None
        seen = Surface.from_address(picture)
        cut_w = min(seen.w, max(1, seen.h * w // h))
        cut_h = min(seen.h, max(1, seen.w * h // w))
        part = Rect((seen.w - cut_w) // 2, (seen.h - cut_h) // 2, cut_w, cut_h)
        while (part.w, part.h) != (w, h) or (part.x, part.y) != (0, 0):
            # Halving first keeps every pixel's share, so large covers do not look gritty.
            to = (max(w, part.w // 2), max(h, part.h // 2)) if part.w > w and part.h > h else (w, h)
            picture, part = self._resized(picture, part, *to), Rect(0, 0, *to)
            if not picture:
                return None
        # Stretching back in the same small steps is what makes the blur smooth.
        steps = [(max(2, w >> n), max(2, h >> n)) for n in range(blur + 1)]
        for to in steps[1:] + steps[-2::-1]:
            picture = picture and self._resized(picture, None, *to)
        return picture

    def _resized(self, picture, part, w, h):
        """A new surface with (part of) the picture at another size. Frees the old one."""
        new = self._new_surface(0, w, h, 32, ARGB)
        if new:
            self._shrink(picture, part and C.byref(part), new, None)
        self._free(picture)
        return new

    def adopt(self, surface):
        """Turn a surface into a texture. Main thread only."""
        texture = self._texture(self.r, surface)
        self._free(surface)
        if texture:
            self._blend_texture(texture, 1)
        return texture

    def discard(self, surface):
        if surface:
            self._free(surface)

    def forget(self, texture):
        if texture:
            self._destroy(texture)

    def picture(self, texture, x, y, w, h):
        self._copy(self.r, texture, None, C.byref(Rect(int(x), int(y), w, h)))

    # -- text --------------------------------------------------------------

    def width(self, text, size):
        key = (text, size)
        if key not in self.widths:
            if len(self.widths) > 2000:
                self.widths.clear()
            w = C.c_int()
            self._size(self.fonts[size], text.encode("utf-8", "replace"), C.byref(w), None)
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
        color = color or TEXT
        text = self.fit(text, size, room) if room else clean(text)
        if not text:
            return 0
        key = (text, size, color)
        if key in self.cache:
            self.cache.move_to_end(key)
        else:
            surface = self._draw_text(self.fonts[size], text.encode("utf-8", "replace"),
                                      Color(*color, 255))
            texture = self.adopt(surface) if surface else None
            if not texture:
                return 0
            w, h = C.c_int(), C.c_int()
            self._query(texture, None, None, C.byref(w), C.byref(h))
            self.cache[key] = (texture, w.value, h.value)
            if len(self.cache) > 250:
                self._destroy(self.cache.popitem(last=False)[1][0])
        texture, w, h = self.cache[key]
        x -= {"left": 0, "centre": w // 2, "right": w}[align]
        self._copy(self.r, texture, None, C.byref(Rect(int(x), int(y - h // 2), w, h)))
        return w

    def close(self):
        self.ttf.TTF_Quit()
        self.sdl.SDL_Quit()


def clean(text):
    return "".join(c if c.isprintable() else " " for c in text)


def _in_polygon(x, y, points):
    inside, (ax, ay) = False, points[-1]
    for bx, by in points:
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
        ax, ay = bx, by
    return inside
