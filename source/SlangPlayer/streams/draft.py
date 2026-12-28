"""A theme while it is being made: the pages and lines of the editor, and what each of them changes."""

import colorsys
import re
from typing import Callable, NamedTuple, Optional

from . import themes
from .framing import Fit, Framing, limit
from .lists import following

SCREEN = 640, 480
PARTS = {"background": "Background", "text": "Text", "soft": "Small text", "accent": "Accent", "visual": "Visual",
         "select": "Selection and buttons", "select_text": "Text on those", "panel": "Header", "line": "Lines",
         "warn": "Warnings", "art": "Album art", "picture": "Background picture", "menu": "Menus", "shadow": "Shadows"}
# What can be transparent, the most useful first.
CLEARS = ["visual", "art", "picture", "panel", "menu", "select", "select_text", "shadow", "text", "soft", "accent",
          "line", "warn"]
LOOKS = {"smooth": "Smooth", "arcade": "Arcade", "dots": "Dot matrix"}
# The colors of the editor itself, so that it can be read whatever is made in it.
EDITOR = themes.check({"name": "Editor", "corners": 8, "colors": {
    "background": "#14171c", "panel": "#20252d", "line": "#3a414d", "select": "#2f5d8a", "select_text": "#ffffff",
    "accent": "#6db8f2", "text": "#f2f4f7", "soft": "#aeb6c2", "warn": "#ffb35c"}})


def code(color):
    return "#%02x%02x%02x" % tuple(color[:3])


def color_of(typed):
    """A color from its code, or None if it is none."""
    found = re.fullmatch(r"#?([0-9a-fA-F]{6})", typed.strip())
    return tuple(bytes.fromhex(found[1])) if found else None


def mix(hue, saturation, brightness):
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(hue % 1, saturation, brightness))


class Field(NamedTuple):
    """A line of the editor. What can be slid has an amount from 0 to 1, and track the colors along its slider. part is
    what it changes, if that is one part of the theme."""
    name: str
    value: str = ""
    color: Optional[tuple] = None
    amount: Optional[float] = None
    step: float = .05
    track: Optional[list] = None
    part: str = ""
    slide: Optional[Callable] = None
    act: Optional[Callable] = None


class Draft:
    """theme is like one from themes.py, with its whole "picture" and the "framing" of that. ask() is called with
    "name", "code" or "picture" when that is to be typed or chosen, and measure() tells the size of a picture, or None
    if it cannot be opened."""

    def __init__(self, theme, dots, ask, measure):
        self.theme = self.before = self.old = theme
        self.dots, self.ask, self.measure = dots, ask, measure      # dots: the looks in large dots can be chosen, too
        self.page, self.part = "main", ""       # or "color" for one of the parts, "clear" or "picture"
        self.direct = False                     # the open page was the first one
        self.places = {}                        # the selected line of each page
        self.hsv = [0, 0, 0]                    # kept, as gray has no hue of its own
        self.start, self.made = theme["framing"], None      # what the slider for the zoom began with, and what it made

    # -- pages -------------------------------------------------------------

    @property
    def inside(self):
        """A page is open that can be left with or without its changes."""
        return self.page != "main"

    @property
    def title(self):
        return {"main": "Edit theme", "clear": "Transparency", "picture": "Picture"}.get(self.page) or PARTS[self.part]

    @property
    def at(self):
        return limit(self.places.get(self.page, 0), 0, len(self.fields()) - 1)

    @at.setter
    def at(self, to):
        self.places[self.page] = to

    def open(self, page, direct=False):
        if page == "picture" and not self.theme["picture"]:
            return self.ask("picture")
        self.old, self.page, self.direct = self.theme, page, direct
        if page != "clear":
            self.at = 0

    def open_color(self, part):
        self.part = part
        self.hsv = list(colorsys.rgb_to_hsv(*(c / 255 for c in self.color(part))))
        self.open("color")

    def keep(self):
        self.page, self.direct = "main", False

    def undo(self):
        """Leave a page without its changes. Returns True if that was the first one, so that the editor can close."""
        self.theme, direct = self.old, self.direct
        self.keep()
        return direct

    # -- changes -----------------------------------------------------------

    def set(self, **new):
        self.theme = {**self.theme, **new}

    def color(self, part):
        """The visual has the color of the accent as long as it has none of its own."""
        colors = self.theme["colors"]
        return colors.get(part, colors["accent"])

    def paint(self, color):
        """Give the open part this color."""
        self.set(colors={**self.theme["colors"], self.part: color})

    def type_code(self, color):
        self.hsv = list(colorsys.rgb_to_hsv(*(c / 255 for c in color)))
        self.paint(color)

    def clear(self, part):
        """How transparent a part is, in percent."""
        return self.theme["dim"] if part == "picture" else 100 - self.theme["opacity"].get(part, 100)

    def set_clear(self, part, percent):
        if part == "picture":
            self.set(dim=percent)
        else:
            self.set(opacity={**self.theme["opacity"], part: 100 - percent})

    @property
    def fit(self):
        """Where the picture lies on the screen, or None if there is none that can be shown."""
        size = self.theme["picture"] and self.measure(self.theme["picture"])
        return Fit(self.theme["framing"], size, SCREEN) if size else None

    def take(self, picture, dim=50, blur=None):
        """Use a picture that was chosen. It lies in the middle at first, and is as blurred as the one before it."""
        now = self.theme
        if self.page != "picture":
            self.old, self.page = now, "picture"
        self.at = 0
        self.set(picture=picture, dim=now["dim"] if now["picture"] else dim,        # or the text could be lost in it
                 framing=Framing(blur=now["framing"].blur if blur is None else blur))

    def remove_picture(self):
        self.set(picture=None, framing=Framing())
        self.keep()

    def zoom(self, amount):
        """Several steps always begin with the same framing, so that going back leads to where it was. That is another
        one once the picture was moved."""
        now, fit = self.theme["framing"], self.fit
        if not fit:
            return
        if now._replace(blur=0) != self.made:
            self.start = now
        new = Fit(self.start, self.measure(self.theme["picture"]), SCREEN).zoomed(limit(amount, 0, 1))
        self.made = new._replace(blur=0)
        self.set(framing=new._replace(blur=now.blur))

    def push(self, x, y):
        """Show what lies so many dots further to the right and below."""
        for side, by in enumerate((x, y)):
            fit = self.fit
            if by and fit and fit.way(side) is not None:
                far = fit.way(side) + by / abs(fit.size[side] - SCREEN[side])
                self.set(framing=fit.moved(side, limit(far, 0, 1)))

    # -- lines -------------------------------------------------------------

    @property
    def shown(self):
        """The part that is being changed, for the preview."""
        return self.part if self.page == "color" else self.fields()[self.at].part

    def fields(self):
        return {"color": self.color_fields, "clear": self.clear_fields, "picture": self.picture_fields}.get(
            self.page, self.main_fields)()

    @staticmethod
    def number(name, value, unit, high, step, change, **more):
        return Field(name, f"{value}{unit}", amount=value / high, step=step / high,
                     slide=lambda amount: change(round(amount * high)), **more)

    def clearness(self, part, name):
        """How transparent a part is. A picture that is not seen at all would be a riddle, so that ends before."""
        color = self.color(part) if part in themes.COLORS else None
        return self.number(name, self.clear(part), "%", 95 if part == "picture" else 100, 5,
                           lambda percent: self.set_clear(part, percent), part=part,
                           track=color and [(*color, 255), (*color, 0)])

    def main_fields(self):
        t = self.theme
        fields = [Field("Name", t["name"], act=lambda: self.ask("name")),
                  Field("Transparency", "Of every part", act=lambda: self.open("clear"))]
        for part, name in PARTS.items():
            if part in themes.COLORS:
                color = self.color(part)
                fields.append(Field(name, code(color), (*color, 255 - self.clear(part) * 255 // 100),
                                    act=lambda part=part: self.open_color(part)))
        fields += [Field("Selection style", "With a bar" if t["selection"] == "bar" else "Plain",
                         act=lambda: self.set(selection="fill" if t["selection"] == "bar" else "bar")),
                   self.number("Round corners", t["corners"], "", 16, 1, lambda corners: self.set(corners=corners))]
        if self.dots:
            fields.append(Field("Look", LOOKS[t["look"]], act=lambda: self.set(look=following(list(LOOKS), t["look"]))))
        return fields + [Field("Background picture", "Move, zoom, blur" if t["picture"] else "Choose one",
                               act=lambda: self.open("picture"))]

    def color_fields(self):
        hue, saturation, brightness = self.hsv

        def slide(n):
            def to(amount):
                self.hsv[n] = amount
                self.paint(mix(*self.hsv))
            return to
        fields = [
            Field("Hue", f"{round(hue * 360)}°", amount=hue, step=1 / 72, slide=slide(0),
                  track=[mix(n / 6, 1, 1) for n in range(7)]),
            Field("Saturation", f"{round(saturation * 100)}%", amount=saturation, slide=slide(1),
                  track=[mix(hue, 0, brightness), mix(hue, 1, brightness)]),
            Field("Brightness", f"{round(brightness * 100)}%", amount=brightness, slide=slide(2),
                  track=[(0, 0, 0), mix(hue, saturation, 1)])]
        if self.part != "background":
            fields.append(self.clearness(self.part, "Transparency"))
        color = self.color(self.part)
        return fields + [Field("Type the code", code(color), (*color, 255), act=lambda: self.ask("code"))]

    def clear_fields(self):
        return [self.clearness(part, PARTS[part]) for part in CLEARS if part != "picture" or self.theme["picture"]]

    def picture_fields(self):
        framing, fit, fields = self.theme["framing"], self.fit, []

        def way(side, name):
            at = fit.way(side)
            if at is None:              # a picture that just fits has no way to go before it is made larger or smaller
                return Field(name, "Zoom first", amount=.5)
            return Field(name, f"{round(at * 100)}%", amount=at, step=.025,
                         slide=lambda to: self.set(framing=fit.moved(side, to)))
        if fit:
            fields = [Field("Zoom", "Whole picture" if fit.whole else "Fills the screen" if fit.full else
                            f"{round(fit.zoom)}%", amount=fit.amount, slide=self.zoom),
                      way(0, "Left and right"), way(1, "Up and down"),
                      self.number("Blur", framing.blur, "%", 100, 5,
                                  lambda blur: self.set(framing=self.theme["framing"]._replace(blur=blur))),
                      self.clearness("picture", "Transparency")]
        return fields + [Field("Choose another picture", act=lambda: self.ask("picture")),
                         Field("Remove the picture", act=self.remove_picture)]
