"""What the lists on the screen are made of, and the menus that belong to them."""

from typing import Callable, NamedTuple, Optional


def many(n, what, more=""):
    return f"{n} {what if n == 1 else more or what + 's'}"


def following(options, value):
    """The option after this one, or the first one after the last."""
    return options[(options.index(value) + 1) % len(options)] if value in options else options[0]


class Item(NamedTuple):
    """Something to choose in a menu. value stands at its right."""
    name: str
    act: Callable
    value: str = ""


class Blank(NamedTuple):
    """What an empty list says, and what A does there."""
    title: str
    more: str = ""
    button: str = ""
    act: Optional[Callable] = None


class Line:
    """One line of a list. cover is a song whose picture stands for it, items() what its menu offers, and has(address)
    whether it is, or holds, what has this address."""

    __slots__ = "mark", "name", "note", "track", "cover", "has", "items", "open"

    def __init__(self, mark, name, note="", track=None, cover=None, has=None, items=None, open=None):
        self.mark, self.name, self.note, self.track, self.cover = mark, name, note, track, cover
        self.has = has or (lambda address: track is not None and track["url"] == address)
        self.items = items or (lambda: [])
        self.open = open


class Rows:
    """Things below each other, one of which is selected."""

    at = top = 0

    def move(self, by):
        """One step goes around the ends, a page stops at them."""
        last = len(self) - 1
        at = self.at + by
        if abs(by) == 1 and last >= 0:
            at = 0 if at > last else last if at < 0 else at
        self.at = max(0, min(last, at))

    def first(self, shown):
        """The first one on the screen, if that has room for so many."""
        self.top = max(self.at - shown + 1, min(self.at, self.top, max(0, len(self) - shown)))
        return self.top


class Level(Rows):
    """A list on the screen: a tab, or a step into one.

    things() gives what is in it. That can be Lines, or tracks, files and the like, of which line() makes one when it
    is needed, as there can be thousands. key tells whose list it is.
    """

    def __init__(self, title, things, line=None, items=None, blank=None, key=None):
        self.title = title if callable(title) else lambda: title
        self.things, self.line, self.key = things, line, key
        self.items = items or (lambda: [])
        self.blank = blank or (lambda: Blank("Nothing to play here"))
        self.inside = []
        self.refresh()

    def __len__(self):
        return len(self.inside)

    def __getitem__(self, n):
        thing = self.inside[n]
        return thing if isinstance(thing, Line) else self.line(thing)

    @property
    def chosen(self):
        """The selected line, or None if the list is empty."""
        return self[self.at] if self.inside else None

    @property
    def plays(self):
        """Whether it is a list of tracks. They come after the folders and groups, if there are any."""
        return bool(self.inside) and _track(self.inside[-1]) is not None

    def refresh(self):
        """Make the list again. What was selected stays selected if it is still there."""
        before = _same(self.inside[self.at]) if self.inside else None
        self.inside = self.things()
        if before is not None and not (self.at < len(self) and _same(self.inside[self.at]) == before):
            self.at = next((n for n, thing in enumerate(self.inside) if _same(thing) == before), self.at)
        self.move(0)
        # All lines leave room for a picture if any of them has one, so that they are in line.
        self.pictures = any(thing.cover for thing in self.inside if isinstance(thing, Line)) or \
            any(self[n].cover for n in self._some())

    def _some(self):
        """The places of a few things that are no Lines yet, from all parts of the list."""
        count = len(self)
        return (n for n in range(0, count, max(1, count // 20)) if not isinstance(self.inside[n], Line))

    def tracks(self):
        """All that can be played."""
        return [track for track in map(_track, self.inside) if track]

    def find(self, track):
        """Select a track."""
        self.at = next((n for n, thing in enumerate(self.inside) if _track(thing) is track), self.at)


def _track(thing):
    if isinstance(thing, Line):
        return thing.track
    if isinstance(thing, dict):
        return thing if "url" in thing else thing.get("track")
    return None


def _same(thing):
    """What stays the same about something when its list is made again."""
    if isinstance(thing, Line):
        return thing.mark, thing.name
    if isinstance(thing, dict):
        return next(thing[key] for key in ("url", "path", "id") if key in thing)
    return thing if isinstance(thing, str) else thing[0]


class Tab:
    """One of the tabs, with the lists that are open under it. The last one is on the screen."""

    def __init__(self, app):
        self.app, self.store = app, app.store
        self.stack = [self.top()]

    def top(self):
        """Its first list."""
        raise NotImplementedError

    @property
    def level(self):
        return self.stack[-1]

    def back(self):
        """Leave a list. Returns False if it is the first one."""
        if len(self.stack) < 2:
            return False
        self.stack.pop()
        return True

    def refresh(self):
        for level in self.stack:
            level.refresh()


class Ticks:
    """The items of a menu for choosing several tracks. chosen has the addresses of those with a tick, and note(track)
    is what the others have at their right."""

    def __init__(self, tracks, chosen, note=None):
        self.tracks, self.chosen, self.note = tracks, chosen, note

    def __len__(self):
        return len(self.tracks)

    def __getitem__(self, n):
        track = self.tracks[n]
        address = track["url"]
        return Item(track["name"], lambda: self.chosen.symmetric_difference_update([address]),
                    "✓" if address in self.chosen else self.note(track) if self.note else "")


class Menu(Rows):
    """parts has the places where a new part of a long menu begins. on_x is for the X button, which deletes the items at
    the places in deletes. on_done is for START in a menu where several things can be chosen."""

    def __init__(self, heading, items, at=0, hint="", parts=(), on_move=None, on_cancel=None, on_x=None, deletes=(),
                 on_done=None):
        self.heading, self.items, self.hint, self.parts = heading, items, hint, parts
        self.on_move, self.on_cancel, self.on_x, self.on_done = on_move, on_cancel, on_x, on_done
        self.deletes = deletes
        self.at = at
        self.move(0)

    def __len__(self):
        return len(self.items)

    @property
    def chosen(self):
        return self.items[self.at]
